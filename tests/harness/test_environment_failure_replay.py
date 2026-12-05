"""Repair 3: phase-less environmental patch replay retains its diagnosis."""
from contextlib import contextmanager
from pathlib import Path
import sys

import pytest

from g6.harness import environment_failure, patch_review
from g6.workforce import repo_tests
from tests.harness.test_patch_review import result
from tests.harness.test_w1_preserve import FILE, NODE


@pytest.mark.parametrize("stage", ["collection", "runner_start"])
def test_phase_less_patch_replay_keeps_environment(monkeypatch, stage):
    @contextmanager
    def copy(*args, **kwargs):
        yield Path.cwd()

    @contextmanager
    def revision(*args, **kwargs):
        yield

    patch = result(verdict="collection_error", messages={FILE: "FileNotFoundError: git unavailable api_key=sk-" + "x" * 360},
                   collection_stopped=True)
    patch.update(environment_checks=[FILE], environment_control={"phase": "git_control", "result": "missing"},
                 environment_observations={})
    if stage == "runner_start":
        patch = result(verdict="could_not_start", backend=None)
        patch.update(test_outcomes=None, environment_checks=[FILE],
                     environment_control={"phase": "runner_start", "result": "missing"})
    runs = [result([NODE]), patch]
    monkeypatch.setattr(repo_tests, "repository_copy", copy)
    monkeypatch.setattr(repo_tests, "_base_revision", revision)
    monkeypatch.setattr(repo_tests, "interpreter", lambda *args: sys.executable)
    monkeypatch.setattr(repo_tests, "_run", lambda *args, **kwargs: runs.pop(0))
    change = repo_tests.Change(Path.cwd(), "HEAD", "b" * 40, "b" * 40, (FILE,), {FILE: ""}, {}, (FILE,), ())
    replay = repo_tests.run_before(change, timeout_s=10, require_isolation=True)[FILE]
    assert environment_failure.stopped(repo_tests.read_report(replay), FILE)
    assert replay["baseline"] == "passed"
    assert replay["patched"] == ("collection_error" if stage == "collection" else "could_not_start")
    quote = patch_review._failure_excerpt(replay, FILE)
    if stage == "collection":
        assert "git unavailable" in quote
        assert "sk-" + "x" * 30 not in quote
        assert len(quote) <= 300


@pytest.mark.parametrize("baseline,patched,phase", [
    ("failed", "collection_error", "git_control"),
    ("passed", "passed", "git_control"),
    ("passed", "collection_error", "repository"),
])
def test_compact_patch_annotation_needs_control_and_passing_baseline(baseline, patched, phase):
    ran = repo_tests._not_run_report("replay unavailable", baseline=baseline, patched=patched)
    ran.update(environment_checks=[FILE], environment_control={"scope": "patch", "phase": phase, "result": "missing"})
    assert not environment_failure.checks(repo_tests.read_report(ran))
