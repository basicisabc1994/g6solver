"""Review-2 candidates and controls; UNEXECUTED after basetemp denial.

These are hypotheses, not reproduced findings. The public-review transport and
copy contexts are recorded seams, just as in the committed lane. The missing-git
control executes G6's real control program, with an empty PATH; its confinement
plan is explicitly a stand-in. No test here certifies a real OS boundary.
Run only with the review brief's interpreter/environment and .review basetemp.
"""
from __future__ import annotations

import ast
from contextlib import contextmanager
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from g6.harness import environment_failure, patch_report, patch_review
from g6.workforce import repo_tests
from tests.harness.test_patch_review import result
from tests.harness.test_w1_preserve import FILE, NODE, recorded as recorded, review


def _producer():
    tree = ast.parse(repo_tests._BOOT)
    definition = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "_Counted")
    namespace = {}
    exec(compile(ast.Module(body=[definition], type_ignores=[]), "<G6 producer>", "exec"), namespace)
    producer = namespace["_Counted"]()
    producer.write = lambda: None
    return producer


def _caught(operation):
    with pytest.raises(Exception) as caught:
        operation()
    return caught


def _emit(producer, when, failure=None):
    if failure is not None:
        producer.pytest_exception_interact(
            None, SimpleNamespace(excinfo=failure), SimpleNamespace(nodeid=NODE))
    producer.pytest_runtest_logreport(SimpleNamespace(
        nodeid=NODE, when=when, outcome="failed" if failure is not None else "passed",
        failed=failure is not None, longrepr=failure.getrepr() if failure is not None else None))


def _missing_control(tmp_path, messages, observed):
    """Run the real no-git control once; only the confinement is a stand-in."""
    calls = []

    def execute(argv, **kwargs):
        calls.append(argv)
        assert argv[-1] == ""
        return subprocess.run(argv, cwd=kwargs["cwd"], env=kwargs["env"],
                              timeout=kwargs["timeout_s"], capture_output=True).returncode

    hints = environment_failure.candidates(messages)
    hints.update({node: reading["result"] for node, reading in observed.items()})
    nodes, control = environment_failure.probe(
        hints, observed=observed, repository=tmp_path / "repository", python=sys.executable,
        work=tmp_path, confined=SimpleNamespace(backend="recorded-confinement"),
        env={"PATH": ""}, deadline=time.monotonic() + 10, execute=execute)
    assert len(calls) == 1
    assert control == {"phase": "git_control", "result": "missing"}
    return nodes, control


def _report(producer, tmp_path, *, controlled=True):
    ran = result(failed=[NODE], messages=producer.messages)
    ran["test_outcomes"] = producer.test_outcomes
    # LEAD NOTE 2026-12-03 (ruling EF2-6): G6's own observations no longer travel inside message text, which
    # repository output also writes; the real producer reports them in the structured environment_observations
    # field (repo_tests.py, its tally). This hand-built report forwards that field as it already forwards
    # test_outcomes. No assertion changes.
    ran["environment_observations"] = producer.environment_observations
    if controlled:
        nodes, control = _missing_control(tmp_path, producer.messages, producer.git_errors)
        ran.update(environment_checks=nodes, environment_control=control)
    assert repo_tests.read_report(ran).valid
    return ran


def _stated(recorded, ran):
    recorded[1]["patch"] = ran
    recorded[1]["selected"] = []
    return review(recorded, [{"id": "R1", "text": "Keep addition", "checks": [NODE]}])


def _data_failure(tmp_path):
    # A genuine repository-data defect, reworded by ordinary application code.
    # It starts no subprocess, and neither exception is an executable failure.
    def read():
        try:
            (tmp_path / "missing-git-fixture.json").read_text(encoding="utf-8")
        except FileNotFoundError:
            raise FileNotFoundError("git fixture data is missing") from None

    return _caught(read)


@pytest.mark.parametrize("when", ["setup", "call", "teardown"])
def test_reworded_repository_data_failure_stays_defect(recorded, tmp_path, when):
    """S1: checks() must not attribute a bare exception string to git."""
    producer = _producer()
    failure = _data_failure(tmp_path)
    phases = ("setup", "teardown") if when == "setup" else ("setup", "call", "teardown")
    for phase in phases:
        _emit(producer, phase, failure if phase == when else None)
    assert not producer.git_errors  # G6's actual invocation observer found none.
    ran = _report(producer, tmp_path)
    assert ran["environment_checks"] == []  # probe() correctly refuses attribution.
    got = _stated(recorded, ran)
    assert got["outcome"] == patch_review.DEFECT, got["reasons"]


def test_reworded_data_failure_without_control_is_defect_control(recorded, tmp_path):
    producer = _producer()
    _emit(producer, "setup")
    _emit(producer, "call", _data_failure(tmp_path))
    _emit(producer, "teardown")
    assert _stated(recorded, _report(producer, tmp_path, controlled=False))["outcome"] == patch_review.DEFECT


def test_replaced_popen_is_not_an_owned_os_observation(recorded, tmp_path, monkeypatch):
    """S2: comparing against the repository's current Popen code is mutable."""
    producer = _producer()

    def repository_init(self, args, executable=None, shell=False):
        self._child_created = False
        raise FileNotFoundError(2, "repository fabricated an executable error", "git")

    _emit(producer, "setup")
    with monkeypatch.context() as changed:
        changed.setattr(subprocess.Popen, "__init__", repository_init)
        failure = _caught(lambda: subprocess.Popen(["git", "--version"]))
        _emit(producer, "call", failure)
    _emit(producer, "teardown")
    # The independent control runs after restoring subprocess and really exits 71.
    got = _stated(recorded, _report(producer, tmp_path))
    assert got["outcome"] == patch_review.DEFECT, got["reasons"]


def _git_phase_report(tmp_path, monkeypatch, *, two=False, assertion=False):
    # This changes only this test process's PATH; it never starts a host/model.
    # An actual OS launch of an absent git supplies the traceback to G6 telemetry.
    monkeypatch.setenv("PATH", "")
    producer = _producer()

    def invoke():
        subprocess.run(["git", "--version"], cwd=tmp_path, env={"PATH": ""}, check=True)

    _emit(producer, "setup")
    _emit(producer, "call", _caught(invoke))
    if two:
        _emit(producer, "teardown", _caught(invoke))
    elif assertion:
        def fail():
            assert False, "independent teardown defect"
        _emit(producer, "teardown", _caught(fail))
    else:
        _emit(producer, "teardown")
    assert producer.git_errors[NODE] == {"executable": "git", "result": "missing"}
    ran = _report(producer, tmp_path)
    assert ran["environment_checks"] == [NODE]
    return ran


def test_two_observed_git_environment_phases_are_insufficient(recorded, tmp_path, monkeypatch):
    """S3: a second independently bound environmental failure is not a defect."""
    got = _stated(recorded, _git_phase_report(tmp_path, monkeypatch, two=True))
    assert got["outcome"] == patch_review.INSUFFICIENT, got["reasons"]
    assert any(r["code"] == "environment" for r in got["reasons"])


def test_one_actual_git_environment_phase_control(recorded, tmp_path, monkeypatch):
    got = _stated(recorded, _git_phase_report(tmp_path, monkeypatch))
    assert got["outcome"] == patch_review.INSUFFICIENT, got["reasons"]
    assert any(r["code"] == "environment" for r in got["reasons"])


def test_actual_git_failure_with_teardown_assertion_control(recorded, tmp_path, monkeypatch):
    got = _stated(recorded, _git_phase_report(tmp_path, monkeypatch, assertion=True))
    assert got["outcome"] == patch_review.DEFECT, got["reasons"]


def _blocked():
    ran = result(failed=[NODE], messages={NODE: "FileNotFoundError: [Errno 2] git fixture api_key=sk-" + "x" * 360})
    ran.update(environment_checks=[NODE], environment_control={"phase": "git_control", "result": "missing"})
    return ran


def _replay(tmp_path, monkeypatch, *, base_blocked):
    """Exercise real run_before; replace only copying and its _run transport."""
    @contextmanager
    def copy(*args, **kwargs):
        yield tmp_path

    @contextmanager
    def revision(*args, **kwargs):
        yield

    runs = [_blocked()] if base_blocked else [result([NODE]), _blocked()]
    calls = []

    def execute(*args, **kwargs):
        calls.append(args)
        return runs.pop(0)

    monkeypatch.setattr(repo_tests, "repository_copy", copy)
    monkeypatch.setattr(repo_tests, "_base_revision", revision)
    monkeypatch.setattr(repo_tests, "interpreter", lambda *args: sys.executable)
    monkeypatch.setattr(repo_tests, "_run", execute)
    change = repo_tests.Change(tmp_path, "HEAD", "b" * 40, "b" * 40, (FILE,), {FILE: ""}, {}, (FILE,), ())
    got = repo_tests.run_before(change, timeout_s=10, require_isolation=True)
    assert len(calls) == (1 if base_blocked else 2)
    return got[FILE]


def _derived_review(recorded, comparison):
    recorded[1]["patch"] = result(failed=[NODE], messages={NODE: "AssertionError: patch failure"})
    recorded[1]["comparison"] = comparison
    return review(recorded)


def test_replay_base_environment_keeps_recovery(recorded, tmp_path, monkeypatch):
    """S4: run_before must carry a base-side independent environment record."""
    got = _derived_review(recorded, _replay(tmp_path, monkeypatch, base_blocked=True))
    assert got["outcome"] == patch_review.INSUFFICIENT
    assert any(r["code"] == "environment" for r in got["reasons"]), got["reasons"]
    assert environment_failure.DETAIL in got["report"]
    assert "g6 doctor" in "\n".join(patch_report.card_lines(got["card"]))


def test_replay_patch_environment_recovery_control(recorded, tmp_path, monkeypatch):
    got = _derived_review(recorded, _replay(tmp_path, monkeypatch, base_blocked=False))
    assert got["outcome"] == patch_review.INSUFFICIENT
    assert any(r["code"] == "environment" for r in got["reasons"]), got["reasons"]
    assert environment_failure.DETAIL in got["report"]


def test_replay_environment_keeps_masked_bounded_failure_quote(recorded, tmp_path, monkeypatch):
    """S5: _on_base's environment branch must keep the same failure quote."""
    got = _derived_review(recorded, _replay(tmp_path, monkeypatch, base_blocked=False))
    detail = next(r["detail"] for r in got["reasons"] if r["code"] == "environment")
    assert "; it raised: " in detail, detail
    quote = detail.split("; it raised: ", 1)[1]
    assert 0 < len(quote) <= 300
    assert "sk-" + "x" * 30 not in quote


def test_stated_environment_quote_control(recorded):
    got = _stated(recorded, _blocked())
    detail = next(r["detail"] for r in got["reasons"] if r["code"] == "environment")
    quote = detail.split("; it raised: ", 1)[1]
    assert 0 < len(quote) <= 300
    assert "sk-" + "x" * 30 not in quote
