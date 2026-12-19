# SPDX-License-Identifier: Apache-2.0
"""FU3 repair 2: MCP disclosure and the review retained on admission refusals."""
import os
from pathlib import Path

import pytest

from g6.harness import patch_review
from g6.workforce import api, repo_tests
from g6.workforce.runs import MAX_ARTIFACT_BYTES

from . import test_wire_learn_fu2_repair2 as prior

project = prior.project
REAL_SUBMIT = api.submit_patch


@pytest.mark.parametrize("error", [PermissionError("read denied"), OSError("open failed")],
                         ids=["permission-error", "open-failure"])
def test_unreadable_closing_file_preserves_granted_capture(project, monkeypatch, error):
    core, rig, mid, _ = project
    before = prior._grants(rig.wf)
    original_allow = api.allow_execution
    real_open = open
    granted = False

    def allow(*args, **kwargs):
        nonlocal granted
        found = original_allow(*args, **kwargs)
        granted = True
        return found

    def guarded(file, *args, **kwargs):
        if granted and isinstance(file, (str, os.PathLike)) and Path(file) == rig.repo / "calc.py":
            raise error
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(api, "allow_execution", allow)
    monkeypatch.setattr(repo_tests, "open", guarded, raising=False)
    got = prior._submit(core, rig, mid)

    assert granted and rig.reviewed and rig.asked, got
    assert rig.submitted == [{"calc.py": core.FIXED}]
    [grant] = [row["detail"] for row in prior._grants(rig.wf) if row not in before]
    assert got["completion_state"] == "qualified-draft", got
    assert got["mission"]["completion_state"] == "qualified-draft", got
    captured = got["mission"]["captured_patch"]
    assert captured["digest"] == grant["digest"]
    assert "live tree could not be read" in captured["note"], captured
    assert "differs" not in str(got)
    assert "ABSENT" not in str(got)


@pytest.mark.parametrize("edited", [False, True], ids=["matching", "different"])
def test_readable_closing_tree_disclosure_follows_actual_difference(project, monkeypatch, edited):
    core, rig, mid, _ = project
    original_allow = api.allow_execution

    def allow(*args, **kwargs):
        found = original_allow(*args, **kwargs)
        if edited:
            (rig.repo / "calc.py").write_bytes(b"def double(x):\n    return 2 * x\n")
        return found

    monkeypatch.setattr(api, "allow_execution", allow)
    got = prior._submit(core, rig, mid)

    assert got["completion_state"] == "qualified-draft", got
    assert rig.submitted == [{"calc.py": core.FIXED}]
    note = got["mission"]["captured_patch"]["note"]
    assert ("differs from the live tree" in note) is edited
    assert "could not be read" not in note


@pytest.mark.parametrize("refusal", ["too-large", "cancelled-during-review"])
def test_post_review_refusal_retains_assessment_and_mission_without_grant(project, monkeypatch, refusal):
    core, rig, mid, _ = project
    before = prior._grants(rig.wf)
    attempts = rig.wf.ledger.attempts(mid, "patch")
    monkeypatch.setattr(api, "submit_patch", REAL_SUBMIT)
    if refusal == "too-large":
        (rig.repo / "calc.py").write_bytes(
            (core.FIXED + "# " + "x" * (MAX_ARTIFACT_BYTES + 1024) + "\n").encode())
    else:
        original_review = patch_review.review_patch

        def review_then_cancel(repo, **kwargs):
            found = original_review(repo, **kwargs)
            rig.wf.missions.cancel(mid, reason="stopped during review", actor="human")
            return found

        monkeypatch.setattr(patch_review, "review_patch", review_then_cancel)
    got = prior._submit(core, rig, mid)

    assert rig.asked and rig.reviewed, got
    assert got["completion_state"] == "blocked-escalated", got
    assert got["assessment"]["report"] == "# the report", got
    assert got["merge"]["status"] == "requires_separate_approval", got
    assert got["mission"]["completion_state"] == "blocked-escalated", got
    assert "captured_patch" not in got["mission"], got
    assert rig.submitted == []
    assert rig.wf.ledger.attempts(mid, "patch") == attempts
    assert prior._grants(rig.wf) == before
