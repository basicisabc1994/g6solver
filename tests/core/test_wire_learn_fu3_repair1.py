# SPDX-License-Identifier: Apache-2.0
"""FU3 repair 1: completed captures survive unreadable trees; refused patches get no grant."""
import subprocess

import pytest

from g6.harness import patch_review
from g6.workforce import api, repo_tests
from g6.workforce.runs import MAX_ARTIFACT_BYTES

from . import test_wire_learn_fu2_repair2 as prior

project = prior.project
REAL_SUBMIT = api.submit_patch


@pytest.mark.parametrize("error", [
    repo_tests.RepoRefused("G6_E_GIT_SUBMODULE_REFUSED", "embedded repository"),
    OSError("snapshot read failed"),
    ValueError("snapshot invalid"),
    subprocess.SubprocessError("snapshot command failed"),
    RuntimeError("snapshot unavailable"),
], ids=["embedded-repository", "read", "invalid", "command", "unexpected"])
def test_post_grant_snapshot_error_preserves_completed_capture(project, monkeypatch, error):
    core, rig, mid, _ = project
    rig.asked.clear()
    before = prior._grants(rig.wf)
    original_allow, original_snapshot = api.allow_execution, repo_tests.snapshot
    granted = False

    def allow(*args, **kwargs):
        nonlocal granted
        found = original_allow(*args, **kwargs)
        granted = True
        return found

    def snapshot(repo, *args, **kwargs):
        if granted and repo == rig.repo:
            raise error
        return original_snapshot(repo, *args, **kwargs)

    monkeypatch.setattr(api, "allow_execution", allow)
    monkeypatch.setattr(repo_tests, "snapshot", snapshot)
    got = prior._submit(core, rig, mid)

    assert rig.asked, got
    assert rig.submitted == [{"calc.py": core.FIXED}]
    [grant] = [row["detail"] for row in prior._grants(rig.wf) if row not in before]
    assert got["completion_state"] == "qualified-draft", got
    assert got["mission"]["completion_state"] == "qualified-draft", got
    captured = got["mission"]["captured_patch"]
    assert captured["digest"] == grant["digest"]
    assert "live tree could not be read" in captured["note"]
    assert "differs from the live tree" not in str(got)
    assert "ABSENT" not in str(got)


def test_size_refused_submit_leaves_no_grant(project, monkeypatch):
    core, rig, mid, _ = project
    rig.asked.clear()
    (rig.repo / "calc.py").write_bytes((core.FIXED + "# " + "x" * (MAX_ARTIFACT_BYTES + 1024) + "\n").encode())
    monkeypatch.setattr(api, "submit_patch", REAL_SUBMIT)
    before = prior._grants(rig.wf)
    attempts = rig.wf.ledger.attempts(mid, "patch")

    got = prior._submit(core, rig, mid)

    assert rig.asked, got
    assert "too large" in str(got), got
    assert got["completion_state"] == "blocked-escalated"
    assert rig.wf.ledger.attempts(mid, "patch") == attempts
    assert prior._grants(rig.wf) == before


def test_cancel_during_review_records_no_grant(project, monkeypatch):
    core, rig, mid, _ = project
    rig.asked.clear()
    original_review = patch_review.review_patch

    def review_then_cancel(repo, **kwargs):
        found = original_review(repo, **kwargs)
        rig.wf.missions.cancel(mid, reason="the person stopped it", actor="human")
        return found

    monkeypatch.setattr(patch_review, "review_patch", review_then_cancel)
    monkeypatch.setattr(api, "submit_patch", REAL_SUBMIT)
    before = prior._grants(rig.wf)
    attempts = rig.wf.ledger.attempts(mid, "patch")

    got = prior._submit(core, rig, mid)

    assert rig.reviewed, got
    assert rig.wf.missions.get(mid)["status"] == "cancelled"
    assert got["completion_state"] == "blocked-escalated", got
    assert rig.wf.ledger.attempts(mid, "patch") == attempts
    assert prior._grants(rig.wf) == before


def test_awaiting_plan_submit_preserves_base_admission(project):
    core, rig, mid, _ = project
    rig.asked.clear()
    assert rig.wf.missions.get(mid)["status"] == "awaiting_plan"
    before = prior._grants(rig.wf)

    got = prior._submit(core, rig, mid)

    assert rig.asked and rig.reviewed, got
    assert rig.submitted == [{"calc.py": core.FIXED}], got
    assert got["completion_state"] == "qualified-draft", got
    assert got["mission"]["completion_state"] == "qualified-draft", got
    [grant] = [row["detail"] for row in prior._grants(rig.wf) if row not in before]
    assert got["mission"]["captured_patch"]["digest"] == grant["digest"]


def test_patch_taken_during_review_records_no_grant(project, monkeypatch):
    core, rig, mid, _ = project
    rig.asked.clear()
    original_review = patch_review.review_patch

    def review_then_take(repo, **kwargs):
        found = original_review(repo, **kwargs)
        monkeypatch.setattr(type(rig.wf.runtime), "awaiting", lambda *args: [])
        return found

    monkeypatch.setattr(patch_review, "review_patch", review_then_take)
    before = prior._grants(rig.wf)

    got = prior._submit(core, rig, mid)

    assert rig.asked and rig.reviewed, got
    assert got["completion_state"] == "blocked-escalated", got
    assert rig.submitted == []
    assert prior._grants(rig.wf) == before


def test_patch_taken_inside_allow_execution_records_no_grant(project, monkeypatch):
    core, rig, mid, _ = project
    rig.asked.clear()
    before = prior._grants(rig.wf)
    original_allow = api.allow_execution

    def take_before_grant(*args, **kwargs):
        monkeypatch.setattr(type(rig.wf.runtime), "awaiting", lambda *args: [])
        return original_allow(*args, **kwargs)

    monkeypatch.setattr(api, "allow_execution", take_before_grant)
    got = prior._submit(core, rig, mid)

    assert rig.asked and rig.reviewed, got
    assert got["completion_state"] == "blocked-escalated", got
    assert rig.submitted == []
    assert prior._grants(rig.wf) == before
