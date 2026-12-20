"""Review 3 hypotheses, NOT reproduced while the prescribed pytest is denied.

Use only the brief's interpreter, TMP/TEMP, G6_HOME and --basetemp settings.
The public-review/copy seams are the committed lane's offline stand-ins.
Missing-git controls execute G6's real isolated control program. Refused-git
controls are explicitly recorded stand-ins, not proof of physical confinement.
No host/model invocation, network, git write, or external state is required.
"""
from __future__ import annotations

from contextlib import contextmanager
import errno
import json
import os
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from g6.harness import environment_failure, patch_report, patch_review
from g6.workforce import repo_tests
from tests.harness.test_patch_review import result
from tests.harness.test_w1_preserve import FILE, NODE, recorded as recorded, review
from tests._review_envfail2.test_candidates import (
    _caught, _emit, _producer, _report, _stated,
)


def _recorded_control_report(producer, diagnosis):
    """Independent control's result is recorded, as in the committed lane."""
    ran = result(failed=[NODE], messages=producer.messages)
    ran.update(test_outcomes=producer.test_outcomes,
               environment_observations=producer.environment_observations,
               environment_checks=list(producer.git_errors),
               environment_control={"phase": "git_control", "result": diagnosis})
    assert repo_tests.read_report(ran).valid
    return ran


def test_replaced_run_cannot_forge_owned_nonzero_exit(recorded, monkeypatch):
    """S1: current subprocess.run.__code__ is a repository-mutable anchor."""
    producer = _producer()

    def repository_run(args, **kwargs):
        process = SimpleNamespace(args=args)  # Locals the observer expects.
        assert process.args == args
        raise subprocess.CalledProcessError(128, args)

    _emit(producer, "setup")
    with monkeypatch.context() as changed:
        changed.setattr(subprocess, "run", repository_run)
        failure = _caught(lambda: subprocess.run(["git", "init", "-q"]))
        _emit(producer, "call", failure)
    _emit(producer, "teardown")
    got = _stated(recorded, _recorded_control_report(producer, "refused"))
    assert got["outcome"] == patch_review.DEFECT, got["reasons"]
    assert not producer.git_errors


def test_bare_called_process_error_without_run_frame_control(recorded):
    producer = _producer()
    _emit(producer, "setup")
    _emit(producer, "call", _caught(lambda: _raise(subprocess.CalledProcessError(128, ["git", "init"]))))
    _emit(producer, "teardown")
    assert not producer.git_errors
    assert _stated(recorded, _recorded_control_report(producer, "refused"))["outcome"] == patch_review.DEFECT


def _raise(error):
    raise error


@pytest.mark.parametrize("number", [errno.ENOENT, errno.EACCES, errno.EPERM])
def test_original_popen_frame_does_not_own_repository_oserror(recorded, tmp_path, monkeypatch, number):
    """S2: a repository _execute_child replacement can raise any OSError."""
    producer = _producer()

    class RepositoryDataFault(OSError):
        pass

    def repository_execute_child(*args, **kwargs):
        raise RepositoryDataFault(number, "repository fixture decoder failed", "git")

    _emit(producer, "setup")
    with monkeypatch.context() as changed:
        changed.setattr(subprocess.Popen, "_execute_child", repository_execute_child)
        _emit(producer, "call", _caught(lambda: subprocess.Popen(["git", "--version"])))
    _emit(producer, "teardown")
    diagnosis = "missing" if number == errno.ENOENT else "refused"
    # ENOENT goes through the REAL missing-git control after restoring Popen.
    # LEAD NOTE 2026-12-03 (ruling EF3-1c): when G6 attributes nothing to git (this repair's point), it runs no
    # missing-git control, so the shared helper's 'exactly one probe' check cannot hold. The claim is then tested at
    # its strongest: even with a control that reports git missing, the outcome stays a defect.
    ran = (_report(producer, tmp_path) if diagnosis == "missing" and producer.git_errors
           else _recorded_control_report(producer, diagnosis))
    got = _stated(recorded, ran)
    assert got["outcome"] == patch_review.DEFECT, got["reasons"]


def test_actual_missing_git_launch_control(recorded, tmp_path, monkeypatch):
    producer = _producer()
    monkeypatch.setenv("PATH", "")
    _emit(producer, "setup")
    _emit(producer, "call", _caught(lambda: subprocess.Popen(["git", "--version"], env={"PATH": ""})))
    _emit(producer, "teardown")
    assert producer.git_errors[NODE]["result"] == "missing"
    got = _stated(recorded, _report(producer, tmp_path))
    assert got["outcome"] == patch_review.INSUFFICIENT, got["reasons"]
    assert any(r["code"] == "environment" for r in got["reasons"])


def test_repository_can_replace_the_captured_popen_anchor(recorded, tmp_path, monkeypatch):
    """S3: the pre-import anchor lives on an accessible, mutable plugin class."""
    producer = _producer()

    def repository_init(self, args, executable=None, shell=False):
        self._child_created = False
        raise FileNotFoundError(2, "repository data, not an OS launch", "git")

    _emit(producer, "setup")
    with monkeypatch.context() as changed:
        # A conftest obtains this instance from config.pluginmanager.get_plugins().
        changed.setattr(type(producer), "_popen_init_code", repository_init.__code__)
        changed.setattr(subprocess.Popen, "__init__", repository_init)
        _emit(producer, "call", _caught(lambda: subprocess.Popen(["git", "--version"])))
    _emit(producer, "teardown")
    got = _stated(recorded, _report(producer, tmp_path))
    assert got["outcome"] == patch_review.DEFECT, got["reasons"]


def test_replaced_popen_without_replacing_anchor_control(recorded, tmp_path, monkeypatch):
    producer = _producer()

    def repository_init(self, args, executable=None, shell=False):
        self._child_created = False
        raise FileNotFoundError(2, "repository data", "git")

    _emit(producer, "setup")
    with monkeypatch.context() as changed:
        changed.setattr(subprocess.Popen, "__init__", repository_init)
        _emit(producer, "call", _caught(lambda: subprocess.Popen(["git", "--version"])))
    _emit(producer, "teardown")
    assert _stated(recorded, _report(producer, tmp_path))["outcome"] == patch_review.DEFECT


def test_mutable_os_decoder_cannot_rename_another_program_git(recorded, tmp_path, monkeypatch):
    """S4: the exception is genuine, but the failed executable was not git."""
    producer = _producer()
    program = str(tmp_path / "nonexistent-other-tool.exe")
    failure = _caught(lambda: subprocess.Popen([program]))
    original = os.fsdecode

    def repository_decode(value):
        return "git" if value == program else original(value)

    _emit(producer, "setup")
    with monkeypatch.context() as changed:
        changed.setattr(os, "fsdecode", repository_decode)
        _emit(producer, "call", failure)
    _emit(producer, "teardown")
    # LEAD NOTE 2026-12-03 (ruling EF3-1c): when G6 attributes nothing to git (this repair's point), it runs no
    # missing-git control, so the shared helper's 'exactly one probe' check cannot hold. The claim is then tested at
    # its strongest: even with a control that reports git missing, the outcome stays a defect.
    ran = _report(producer, tmp_path) if producer.git_errors else _recorded_control_report(producer, "missing")
    got = _stated(recorded, ran)
    assert got["outcome"] == patch_review.DEFECT, got["reasons"]


def test_other_program_without_decoder_replacement_control(recorded, tmp_path):
    producer = _producer()
    _emit(producer, "setup")
    _emit(producer, "call", _caught(lambda: subprocess.Popen([str(tmp_path / "nonexistent-other-tool.exe")])))
    _emit(producer, "teardown")
    assert _stated(recorded, _recorded_control_report(producer, "missing"))["outcome"] == patch_review.DEFECT


# LEAD NOTE 2026-12-03 (host independence): on Windows, Popen(..., env={'PATH': ''}) still finds git through the
# CALLING process's PATH, so these controls could not simulate a missing git outside the reviewer's sandbox. The
# PATH is now blanked in the process that searches (here, and inside the _bootstrap repository bodies), which is
# what the reviewer intended. No assertion changes.
def _git_without_path():
    saved = os.environ.get('PATH')
    os.environ['PATH'] = ''
    try:
        subprocess.Popen(['git', '--version'], env={'PATH': ''})
    finally:
        if saved is None:
            os.environ.pop('PATH', None)
        else:
            os.environ['PATH'] = saved


def _bootstrap(tmp_path, body, conftest=""):
    """Run the actual producer with ordinary repository tests/conftest.

    This is deliberately NOT a confinement test. It tests who can write the
    structured records inside the pytest process, before the parent probes.
    """
    repository = tmp_path / "repository"
    repository.mkdir()
    (repository / "test_data.py").write_text(body, encoding="utf-8")
    (repository / "conftest.py").write_text(conftest, encoding="utf-8")
    config = tmp_path / "environment.json"
    config.write_text("{}", encoding="utf-8")
    pytest_config = tmp_path / "pytest.ini"
    pytest_config.write_text("[pytest]\n", encoding="utf-8")
    counted, loaded = tmp_path / "counted.json", tmp_path / "loaded.json"
    child_env = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    child_env.pop("PYTEST_ADDOPTS", None)
    # restated (lead ruling, 0.5.1): the 0.5.0 bootstrap is longer than a Windows command line allows (WinError 206),
    # so it runs from a file, as repo_tests runs it.
    bootstrap = tmp_path / "bootstrap.py"
    bootstrap.write_text(repo_tests._BOOT, encoding="utf-8")
    argv = [sys.executable, "-I", "-B", str(bootstrap),
            json.dumps([str(repository)]), "0", "", "", str(counted), str(config), str(loaded), "1000",
            "-q", "-c", str(pytest_config), "-p", "no:cacheprovider", "--capture=sys", "--confcutdir=" + str(repository),
            "--rootdir=" + str(repository), str(repository / "test_data.py")]
    child = subprocess.run(argv, cwd=repository, env=child_env, capture_output=True, text=True, timeout=20)
    assert child.returncode == 1, child.stdout + child.stderr
    raw = json.loads(counted.read_text(encoding="utf-8"))
    raw["rootdir"] = ""  # Parent's ordinary repository-relative root normalization.
    return raw


def _bootstrap_report(raw, tmp_path):
    """Real progress reader + real no-git control, recorded summary transport."""
    counted = tmp_path / "normalized.json"
    counted.write_text(json.dumps(raw), encoding="utf-8")
    progress = repo_tests._progress({"passed": 0, "failures": 1, "errors": 0, "skipped": 0}, counted)
    observed = progress.get("git_errors", {})
    hints = environment_failure.candidates(progress["failure_messages"])
    hints.update({node: reading["result"] for node, reading in observed.items()})

    def execute(argv, **kwargs):
        assert argv[-1] == ""
        return subprocess.run(argv, cwd=kwargs["cwd"], env=kwargs["env"],
                              timeout=kwargs["timeout_s"], capture_output=True).returncode

    nodes, control = environment_failure.probe(
        hints, observed=observed, repository=tmp_path / "repository", python=sys.executable,
        work=tmp_path, confined=SimpleNamespace(backend="recorded-confinement"),
        env={"PATH": ""}, deadline=time.monotonic() + 10, execute=execute)
    node = "test_data.py::test_data"
    ran = result(failed=[node], messages=progress["failure_messages"])
    ran.update(test_outcomes=progress["test_outcomes"], environment_checks=nodes, environment_control=control,
               environment_observations=progress.get("environment_observations", {}))
    assert repo_tests.read_report(ran).valid
    return node, ran


@pytest.mark.parametrize("failure_kind", ["value", "renamed_assertion"])
def test_conftest_cannot_write_owned_environment_observations(tmp_path, failure_kind):
    """S5: normal hook access exposes _Counted's mutable records to repository code."""
    conftest = '''
import pytest
@pytest.hookimpl(trylast=True)
def pytest_exception_interact(node, call, report):
    for plugin in node.config.pluginmanager.get_plugins():
        if type(plugin).__name__ == '_Counted':
            plugin.git_errors[report.nodeid] = {'executable': 'git', 'result': 'missing'}
            plugin.environment_observations[report.nodeid] = {
                report.when: {'assertion': False, 'git_result': 'missing'}}
            plugin.write()
'''
    body = ("def test_data():\n    raise ValueError('repository data defect')\n" if failure_kind == "value" else
            "class FixtureFault(AssertionError):\n    pass\ndef test_data():\n    raise FixtureFault('repository data defect')\n")
    raw = _bootstrap(tmp_path, body, conftest)
    node, ran = _bootstrap_report(raw, tmp_path)
    assert patch_review._verdicts([node], ran)[node]["verdict"] == "failed"


def test_bootstrap_repository_data_defect_control(tmp_path):
    raw = _bootstrap(tmp_path, "def test_data():\n    raise ValueError('repository data defect')\n")
    # No hint: don't require a control process for an ordinary ValueError.
    assert not raw.get("git_errors")
    assert not any(r["git_result"] for phases in raw["environment_observations"].values() for r in phases.values())


def test_conftest_cannot_suppress_real_environment_observation(tmp_path):
    """S5 reverse: repository hook clears only the new diagnostics."""
    conftest = '''
import pytest
@pytest.hookimpl(trylast=True)
def pytest_exception_interact(node, call, report):
    for plugin in node.config.pluginmanager.get_plugins():
        if type(plugin).__name__ == '_Counted':
            plugin.git_errors.clear()
            plugin.environment_observations.clear()
            plugin.write()
'''
    raw = _bootstrap(tmp_path, "import os, subprocess\ndef test_data():\n    os.environ['PATH'] = ''\n    subprocess.run(['git', '--version'], env={'PATH': ''}, check=True)\n", conftest)
    node, ran = _bootstrap_report(raw, tmp_path)
    assert patch_review._verdicts([node], ran)[node].get("environment") is True


def test_bootstrap_real_missing_git_control(tmp_path):
    raw = _bootstrap(tmp_path, "import os, subprocess\ndef test_data():\n    os.environ['PATH'] = ''\n    subprocess.run(['git', '--version'], env={'PATH': ''}, check=True)\n")
    node, ran = _bootstrap_report(raw, tmp_path)
    assert patch_review._verdicts([node], ran)[node].get("environment") is True


def _blocked(node=NODE):
    ran = result(failed=[node], messages={node: "FileNotFoundError: git unavailable"})
    ran.update(environment_checks=[node], environment_control={"phase": "git_control", "result": "missing"},
               environment_observations={node: {"call": {"assertion": False, "git_result": "missing"}}})
    assert repo_tests.read_report(ran).valid
    return ran


@pytest.mark.parametrize("selection", ["function", "directory"])
def test_environment_matches_pytest_selection_scopes(recorded, selection):
    """S6: stopped() uses a narrower scope relation than report_covers()."""
    node = NODE + "[fixture]"
    check = NODE if selection == "function" else FILE.rpartition("/")[0]
    ran = _blocked(node)
    assert repo_tests.report_covers(check, node)
    got = _stated_for(recorded, ran, check)
    assert got["outcome"] == patch_review.INSUFFICIENT, got["reasons"]
    assert got["requirements"][0]["checks"][0].get("environment") is True


def _stated_for(recorded, ran, check):
    recorded[1]["patch"] = ran
    recorded[1]["selected"] = []
    return review(recorded, [{"id": "R1", "text": "Keep addition", "checks": [check]}])


def test_exact_parameter_environment_scope_control(recorded):
    node = NODE + "[fixture]"
    got = _stated_for(recorded, _blocked(node), node)
    assert got["outcome"] == patch_review.INSUFFICIENT, got["reasons"]


def _replay(tmp_path, monkeypatch, baseline, patch):
    @contextmanager
    def copy(*args, **kwargs):
        yield tmp_path

    @contextmanager
    def revision(*args, **kwargs):
        yield

    runs = [baseline, patch]
    monkeypatch.setattr(repo_tests, "repository_copy", copy)
    monkeypatch.setattr(repo_tests, "_base_revision", revision)
    monkeypatch.setattr(repo_tests, "interpreter", lambda *args: sys.executable)
    monkeypatch.setattr(repo_tests, "_run", lambda *args, **kwargs: runs.pop(0))
    change = repo_tests.Change(tmp_path, "HEAD", "b" * 40, "b" * 40, (FILE,), {FILE: ""}, {}, (FILE,), ())
    return repo_tests.run_before(change, timeout_s=10, require_isolation=True)[FILE]


def _derived(recorded, replay):
    recorded[1]["patch"] = result(failed=[NODE], messages={NODE: "AssertionError: in-place failure"})
    recorded[1]["comparison"] = replay
    return review(recorded)


@pytest.mark.parametrize("stage", ["collection", "runner_start"])
def test_replay_patch_environment_without_phases_is_preserved(recorded, tmp_path, monkeypatch, stage):
    """S7: a baseline-pass replay drops environment when patch phases differ."""
    if stage == "collection":
        patch = result(verdict="collection_error", messages={FILE: "FileNotFoundError: git unavailable"},
                       collection_stopped=True)
        patch.update(environment_checks=[FILE], environment_control={"phase": "git_control", "result": "missing"},
                     environment_observations={})
    else:
        patch = result(verdict="could_not_start", backend=None)
        patch["test_outcomes"] = None
        patch.update(environment_checks=[FILE], environment_control={"phase": "runner_start", "result": "missing"})
    assert environment_failure.stopped(repo_tests.read_report(patch), FILE), "candidate precondition"
    replay = _replay(tmp_path, monkeypatch, result([NODE]), patch)
    got = _derived(recorded, replay)
    assert got["outcome"] == patch_review.INSUFFICIENT, got["reasons"]
    assert any(r["code"] == "environment" for r in got["reasons"]), got["reasons"]
    assert "g6 doctor" in got["report"]
    assert "g6 doctor" in "\n".join(patch_report.card_lines(got["card"]))


def test_replay_patch_environment_with_matching_phases_control(recorded, tmp_path, monkeypatch):
    replay = _replay(tmp_path, monkeypatch, result([NODE]), _blocked())
    got = _derived(recorded, replay)
    assert got["outcome"] == patch_review.INSUFFICIENT, got["reasons"]
    assert any(r["code"] == "environment" for r in got["reasons"])


def test_replay_genuine_collection_defect_control(recorded, tmp_path, monkeypatch):
    patch = result(verdict="collection_error", messages={FILE: "ValueError: repository defect"}, collection_stopped=True)
    replay = _replay(tmp_path, monkeypatch, result([NODE]), patch)
    assert _derived(recorded, replay)["outcome"] == patch_review.DEFECT


@pytest.mark.parametrize("when", ["setup", "call", "teardown"])
def test_saved_report_keeps_structured_observations_control(when):
    ran = _blocked()
    ran["test_outcomes"][NODE] = ({"setup": "failed", "teardown": "passed"} if when == "setup" else
                                  {"setup": "passed", "call": "failed" if when == "call" else "passed",
                                   "teardown": "failed" if when == "teardown" else "passed"})
    ran["environment_observations"] = {NODE: {when: {"assertion": False, "git_result": "missing"}}}
    restored = repo_tests.read_report(json.loads(json.dumps(repo_tests.read_report(ran).wire())))
    assert restored.valid
    assert restored.wire()["environment_observations"] == ran["environment_observations"]
    assert environment_failure.stopped(restored, NODE)


def test_renamed_assertion_in_another_phase_control(recorded):
    class FixtureFault(AssertionError):
        pass
    producer = _producer()
    _emit(producer, "setup")
    _emit(producer, "call", _caught(_git_without_path))
    _emit(producer, "teardown", _caught(lambda: _raise(FixtureFault("FileNotFoundError: git"))))
    ran = _recorded_control_report(producer, "missing")
    # A corrupted legacy environment_checks claim cannot override type evidence.
    ran["environment_checks"] = [NODE]
    assert _stated(recorded, ran)["outcome"] == patch_review.DEFECT


@pytest.mark.parametrize("phases", [("setup", "teardown"), ("call", "teardown")])
@pytest.mark.parametrize("assertion_phase", [None, "first", "last"])
def test_multiple_phase_precedence_control(recorded, phases, assertion_phase):
    ran = _blocked()
    ran["test_outcomes"][NODE] = ({"setup": "failed", "teardown": "failed"} if phases[0] == "setup" else
                                  {"setup": "passed", "call": "failed", "teardown": "failed"})
    assertion = phases[0] if assertion_phase == "first" else phases[1] if assertion_phase == "last" else None
    ran["environment_observations"][NODE] = {
        phase: {"assertion": phase == assertion, "git_result": "" if phase == assertion else "missing"}
        for phase in phases}
    expected = patch_review.INSUFFICIENT if assertion is None else patch_review.DEFECT
    got = _stated(recorded, ran)
    assert got["outcome"] == expected, got["reasons"]


def test_environment_is_excluded_from_saved_execution_counts_control():
    ran = _blocked()
    record = patch_review._record(1, "review-3 control", [NODE], ran, sources={NODE: "a" * 64})
    restored = json.loads(json.dumps(record))
    assert restored["executed_tests"] == 0
    assert restored["executed_outcomes"] == {}
    assert restored["environment_checks"] == [NODE]
