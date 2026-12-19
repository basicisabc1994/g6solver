"""Outside-run candidates, NOT reproduced findings.

The first prescribed pytest run was denied access to its basetemp. These
tests have not been executed or used to claim a defect. Runner/review seams
are recorded stand-ins, as in the committed lane; they prove no OS boundary.
All temporary writes belong under the caller's .review basetemp.
"""
from __future__ import annotations

import ast
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from g6.harness import environment_failure, patch_report, patch_review
from g6.workforce import repo_tests
from tests.harness.test_patch_review import result
from tests.harness.test_w1_preserve import FILE, NODE, preservation, recorded as recorded, review


def _producer():
    """Use G6's actual producer class without executing its bootstrap."""
    source = ast.parse(repo_tests._BOOT)
    definition = next(n for n in source.body if isinstance(n, ast.ClassDef) and n.name == "_Counted")
    namespace = {"__name__": __name__}
    exec(compile(ast.Module(body=[definition], type_ignores=[]), "<G6 _Counted>", "exec"), namespace)
    producer = namespace["_Counted"]()
    producer.write = lambda: None
    return producer


def _longrepr(error):
    with pytest.raises(type(error)) as caught:
        raise error
    return caught.getrepr()


def _event(producer, when, error=None):
    producer.pytest_runtest_logreport(SimpleNamespace(
        nodeid=NODE, when=when, outcome="failed" if error else "passed",
        failed=error is not None, longrepr=_longrepr(error) if error else None))


def _collection_message(error):
    producer = _producer()
    producer.pytest_collectreport(SimpleNamespace(
        nodeid=FILE, failed=True, skipped=False, longrepr=_longrepr(error)))
    return producer.messages[FILE]


def _missing_data_error(tmp_path):
    folder = tmp_path / "repository-data"
    folder.mkdir()
    try:
        (folder / "git").read_text(encoding="utf-8")
    except FileNotFoundError as error:
        return error
    pytest.fail("candidate needs a genuinely absent repository data file")


def _missing_control(tmp_path, hints):
    """Execute only the G6-owned no-git control; confinement is a stand-in."""
    calls = []

    def execute(argv, **kwargs):
        assert argv[-1] == ""  # PATH below has no executable, including no git.
        calls.append(argv)
        return subprocess.run(argv, cwd=kwargs["cwd"], env=kwargs["env"],
                              timeout=kwargs["timeout_s"], capture_output=True).returncode

    nodes, control = environment_failure.probe(
        hints, repository=tmp_path / "repository", python=sys.executable,
        work=tmp_path, confined=SimpleNamespace(backend="recorded-confinement"),
        env={"PATH": ""}, deadline=time.monotonic() + 10, execute=execute)
    assert len(calls) == 1
    assert control == {"phase": "git_control", "result": "missing"}
    return nodes, control


def _stated(recorded):
    recorded[1]["selected"] = []
    return review(recorded, [{"id": "R1", "text": "Keep addition", "checks": [NODE]}])


def test_runtime_git_error_reaches_control():
    """C1: actual reprcrash.message lacks the classifier's required E prefix."""
    producer = _producer()
    _event(producer, "setup")
    _event(producer, "call", FileNotFoundError(2, "No such file or directory", "git"))
    _event(producer, "teardown")
    message = producer.messages[NODE]
    assert message.startswith("FileNotFoundError:"), message
    assert environment_failure.candidates({NODE: message}) == {NODE: "missing"}, message


def test_collection_git_error_control():
    message = _collection_message(FileNotFoundError(2, "No such file or directory", "git"))
    assert environment_failure.candidates({FILE: message}) == {FILE: "missing"}, message


def test_missing_repository_data_is_not_excused_by_missing_git(recorded, tmp_path):
    """C2: an absent repository data file named git is not a git executable error."""
    message = _collection_message(_missing_data_error(tmp_path))
    hints = environment_failure.candidates({FILE: message})
    assert hints == {FILE: "missing"}
    nodes, control = _missing_control(tmp_path, hints)
    ran = result(verdict="failed", messages={FILE: message})
    ran.update(environment_checks=nodes, environment_control=control)
    assert repo_tests.read_report(ran).valid
    recorded[1]["patch"] = ran
    assessment = _stated(recorded)
    assert assessment["outcome"] == patch_review.DEFECT, assessment["reasons"]


def test_same_repository_data_error_without_control_is_defect(recorded, tmp_path):
    message = _collection_message(_missing_data_error(tmp_path))
    recorded[1]["patch"] = result(verdict="failed", messages={FILE: message})
    assert _stated(recorded)["outcome"] == patch_review.DEFECT


def _phase_report(tmp_path, *, teardown_assertion):
    producer = _producer()
    _event(producer, "setup")
    # Repository-controlled exception text may contain newlines. A git error
    # with a printed E line is accepted at HEAD, independently of candidate C1.
    _event(producer, "call", FileNotFoundError("git unavailable\nE FileNotFoundError: git"))
    _event(producer, "teardown", AssertionError("patch teardown defect") if teardown_assertion else None)
    assert "AssertionError" not in producer.messages[NODE]  # setdefault preserves first failure.
    hints = environment_failure.candidates(producer.messages)
    assert hints == {NODE: "missing"}, producer.messages
    nodes, control = _missing_control(tmp_path, hints)
    ran = result(failed=[NODE], messages=producer.messages)
    ran["test_outcomes"] = producer.test_outcomes
    ran.update(environment_checks=nodes, environment_control=control)
    assert repo_tests.read_report(ran).valid
    return ran


def test_teardown_assertion_survives_environment_call_failure(recorded, tmp_path):
    """C3: node-level environment marking must not erase another failing phase."""
    recorded[1]["patch"] = _phase_report(tmp_path, teardown_assertion=True)
    assessment = _stated(recorded)
    assert assessment["outcome"] == patch_review.DEFECT, assessment["reasons"]


def test_single_environment_phase_control(recorded, tmp_path):
    # LEAD NOTE 2026-12-03 (ruling EF2-1): this control's call-phase error is a bare FileNotFoundError with no
    # errno, whose only claim to be the computer's failure is its text; G6's own telemetry saw no program start.
    # Under EF2-1 exception text alone never attributes a failure to the environment, so this is the patch's
    # failure. The positive single-phase property (a real failed program start, G6-observed, ends
    # insufficient_evidence) is held by review 2's test_one_actual_git_environment_phase_control.
    recorded[1]["patch"] = _phase_report(tmp_path, teardown_assertion=False)
    assert _stated(recorded)["outcome"] == patch_review.DEFECT


def test_base_environment_failure_gives_recovery(recorded):
    """C4: G6 observed the failure in its own base control, not the patch run."""
    blocked = result(failed=[NODE], messages={NODE: "E FileNotFoundError: git"})
    blocked.update(environment_checks=[NODE],
                   environment_control={"phase": "git_control", "result": "missing"})
    recorded[1]["base"] = blocked
    assessment = review(recorded)
    assert preservation(assessment)["status"] == patch_review.NOT_ESTABLISHED
    assert any(r["code"] == "environment" for r in assessment["reasons"]), assessment["reasons"]
    assert environment_failure.DETAIL in assessment["report"]
    assert "g6 doctor" in "\n".join(patch_report.card_lines(assessment["card"]))


def test_passing_base_control_keeps_default_preservation(recorded):
    assessment = review(recorded)
    assert assessment["outcome"] == patch_review.SUPPORTED
    assert preservation(assessment)["status"] == patch_review.PASSED_ON_CHECKS
    assert "environment" not in assessment["card"]["needs_you"]
