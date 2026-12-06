"""Environment failures, the 0.5.0 follow-up of review 4: its finding F4 and the six mutants it left alive.

Each test names the review-4 node it closes. No host, model or network; the only programs started are
`git --version` lookups with an empty search path, which start nothing.
"""
from __future__ import annotations

import functools
import json
import os
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from g6.harness import environment_failure, patch_review
from g6.workforce import repo_tests
from tests.harness.test_environment_failure import runtime_producer
from tests.harness.test_patch_review import result
from tests.harness.test_w1_preserve import NODE, recorded as recorded, review  # noqa: F401  (fixture)

CONTROL = {"phase": "git_control", "result": "missing"}


def interact(producer, error, when="call"):
    producer.pytest_exception_interact(None, SimpleNamespace(excinfo=SimpleNamespace(value=error)),
                                       SimpleNamespace(nodeid=NODE, when=when))


def missing_git_launch(monkeypatch):
    """A real launch of git with an empty search path: the operating system finds no program."""
    monkeypatch.setenv("PATH", "")
    with pytest.raises(FileNotFoundError) as caught:
        subprocess.run(["git", "--version"], env={"PATH": ""})
    return caught.value


# --- F4: a run G6 does not trust gives no environment reason or advice --------------------------------------------

def blocked(verdict=None):
    ran = result(failed=[NODE], messages={NODE: "FileNotFoundError: git unavailable"}, verdict=verdict)
    ran.update(environment_checks=[NODE], environment_control=dict(CONTROL),
               environment_observations={NODE: {"call": {"assertion": False, "git_result": "missing"}}})
    if verdict == repo_tests.CHANGED:
        ran["changed"] = ["src/moved.py"]
    return ran


def stated(recorded, ran):  # noqa: F811
    recorded[1]["patch"] = ran
    recorded[1]["selected"] = []
    return review(recorded, [{"id": "R1", "text": "Keep addition", "checks": [NODE]}])


def test_untrusted_run_gives_no_environment_reason(recorded):  # noqa: F811
    ran = blocked(repo_tests.CHANGED)
    assert repo_tests.read_report(ran).valid
    got = stated(recorded, ran)
    codes = [r["code"] for r in got["reasons"]]
    assert "run_not_trusted" in codes, got["reasons"]
    assert "environment" not in codes, got["reasons"]
    assert "g6 doctor" not in " ".join(str(a) for a in got["next_actions"])


def test_trusted_environment_run_control(recorded):  # noqa: F811
    got = stated(recorded, blocked())
    assert got["outcome"] == patch_review.INSUFFICIENT
    assert "environment" in [r["code"] for r in got["reasons"]]


# --- M07: a second __init__ (a plugin calling it) cannot reset what G6 already observed ----------------------------

def test_a_second_init_cannot_reset_captured_observations(monkeypatch):
    producer = runtime_producer()
    interact(producer, missing_git_launch(monkeypatch))
    seen = (dict(producer.git_errors), dict(producer.environment_observations))
    assert seen[0] == {NODE: {"executable": "git", "result": "missing"}}
    type(producer).__init__(producer)
    assert (producer.git_errors, producer.environment_observations) == seen


# --- M08: a replaced Popen class is not a git that ran -------------------------------------------------------------

class Forged:
    """Repository code standing in for subprocess.Popen: it starts nothing and says git exited 128."""

    def __init__(self, args, **kwargs):
        self.args, self.returncode = args, 128

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def communicate(self, input=None, timeout=None):
        return None, None

    def poll(self):
        return 128

    def kill(self):
        pass

    def wait(self, timeout=None):
        return 128


def test_a_replaced_popen_class_cannot_forge_a_refused_git_init(monkeypatch, tmp_path):
    producer = runtime_producer()
    monkeypatch.setattr(subprocess, "Popen", Forged)
    with pytest.raises(subprocess.CalledProcessError) as caught:
        subprocess.run(["git", "init", "-q", str(tmp_path / "repo")], check=True)
    interact(producer, caught.value)
    assert producer.git_errors == {}


# --- M09: the file an OS error names is read with G6's own decoder, never the repository's ---------------------------

@pytest.mark.skipif(sys.platform != "win32", reason="Windows _execute_child builds STARTUPINFO() before it starts a program")
def test_a_replaced_fsdecode_cannot_bind_another_file_to_git(monkeypatch, tmp_path):
    producer = runtime_producer()
    monkeypatch.chdir(tmp_path)
    with monkeypatch.context() as changed:
        # Inside the real _execute_child frame, before any program starts, an OS error names data.txt, not git.
        changed.setattr(subprocess, "STARTUPINFO", functools.partial(os.stat, "data.txt"))
        try:
            changed.setattr(os, "fsdecode", lambda value: "git")
            subprocess.Popen(["git", "--version"])
        except FileNotFoundError as error:
            assert error.filename == "data.txt"
            interact(producer, error)   # the repository's decoder is still in place when G6 reads the error
        else:
            pytest.fail("the planted STARTUPINFO did not raise")
    assert producer.git_errors == {}


# --- M13: an absolute git that G6 observed must be the git G6's control looks for -----------------------------------

@pytest.mark.parametrize("same,expected", [(True, [NODE]), (False, [])])
def test_an_observed_absolute_git_must_be_the_found_git(tmp_path, monkeypatch, same, expected):
    work, found, other = tmp_path / "work", tmp_path / "tools" / "git.exe", tmp_path / "elsewhere" / "git.exe"
    work.mkdir()
    monkeypatch.setattr(environment_failure, "find_program", lambda *args, **kwargs: str(found))
    observed = {NODE: {"executable": str(found if same else other), "result": "missing"}}
    nodes, control = environment_failure.probe(
        {NODE: "missing"}, observed=observed, repository=tmp_path / "repository", python="python", work=work,
        confined=SimpleNamespace(backend="recorded-confinement"), env={"PATH": ""},
        deadline=time.monotonic() + 5, execute=lambda argv, **kwargs: environment_failure.MISSING)
    assert control == CONTROL
    assert nodes == expected


# --- M14: a node the control names that did not fail is never stopped ------------------------------------------------

def test_a_passing_node_named_by_the_control_is_not_stopped():
    ran = result(passed=[NODE])
    ran.update(environment_checks=[NODE], environment_control=dict(CONTROL))
    report = repo_tests.read_report(ran)
    assert report.valid
    assert environment_failure.checks(report) == frozenset()
    assert patch_review._verdicts([NODE], ran)[NODE]["verdict"] == "passed"


def test_a_failed_node_named_by_the_control_is_stopped_control():
    ran = result(failed=[NODE], messages={NODE: "FileNotFoundError: git"})
    ran.update(environment_checks=[NODE], environment_control=dict(CONTROL))
    assert environment_failure.checks(repo_tests.read_report(ran)) == {NODE}


# --- M15: progress drops invocation records of the wrong shape --------------------------------------------------------

@pytest.mark.parametrize("git_errors,kept", [
    ({NODE: {"executable": "git", "result": "missing"}}, True),
    ({NODE: {"executable": ["git"], "result": "missing"}}, False),
    ({NODE: "missing"}, False),
    ([NODE], False),
])
def test_progress_keeps_only_well_formed_git_errors(tmp_path, git_errors, kept):
    outcomes = result(failed=[NODE])["test_outcomes"]
    counted = tmp_path / "counted.json"
    counted.write_text(json.dumps({
        "collected": 1, "deselected": 0, "started": 1, "finished": 1, "failed_ids": [NODE], "setup_errors": {},
        "test_outcomes": outcomes, "collected_ids": [NODE], "omitted_ids": [], "rootdir": "",
        "messages": {NODE: "FileNotFoundError: git"}, "git_errors": git_errors,
    }), encoding="utf-8")
    progress = repo_tests._progress({"passed": 0, "failures": 1, "errors": 0, "skipped": 0}, counted)
    assert progress["test_outcomes"] == outcomes
    assert progress.get("git_errors") == (git_errors if kept else None)
