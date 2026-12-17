"""Review wlearn-fu3 2, (b): refusals after the review, at the grant, keep the review and the mission reply.

Lead ruling 12-11 (FU3R1-2 must-close): the cap and the re-read run inside the guard, so a refusal keeps the review's
assessment and the mission reply. fu3 repair 2 moved the whole api.allow_execution call into the inner _guarded
(mission.py:450-470), so the dialog binding (NotConfirmed) and before_record's freshness check refuse there too. These
pin each such refusal: no grant, no submission, the review's assessment and mission kept, mission blocked-escalated
with the refusal's words, and no captured_patch (nothing was granted).

The last test asks what review 1 left as a suspicion: a captured file that is only unreadable when before_record
re-reads the tree is refused with PATCH_CHANGED, "The working tree changed after its patch was captured", although
its bytes are the captured ones (repo_tests._digest reads it as "unreadable"; mission.py:455-456 compares digests).

Real mission.submit, MCP server, dialog and grant records; the Rig stands in for the review and the submission.
"""
import os
from pathlib import Path

import pytest

from g6.workforce import coding, repo_tests

import fu3r2_helpers as h

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


def _kept_refusal(helpers, rig, got, before, mid, words):
    assert rig.asked and rig.reviewed, f"no submission reached the dialog and review: {h.said(got)!r}"
    assert rig.submitted == [], h.said(got)
    assert h.new_grants(rig.wf, before, mid) == [], "a grant was recorded for a refused submission"
    assert got.get("ok") is False and got.get("completion_state") == "blocked-escalated", h.said(got)
    assert "assessment" in got and "mission" in got, (
        f"the review ran and the grant step refused, but the reply lacks the review's assessment or mission: "
        f"{sorted(got)} {h.said(got)!r}")
    assert (got["assessment"] or {}).get("report") == "# the report", got["assessment"]
    mission = got["mission"] or {}
    assert mission.get("completion_state") == "blocked-escalated", h.said(mission)
    assert words in str(mission), h.said(mission)
    assert "captured_patch" not in mission, mission.get("captured_patch")


def test_a_dialog_binding_that_no_longer_matches_keeps_the_review_and_mission(tmp_path, monkeypatch):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    armed = []
    real_terms = coding.execution_terms

    def terms(*args, **kwargs):
        got = real_terms(*args, **kwargs)
        return {**got, "lines": [*got["lines"], "a line the person never read"]} if armed else got

    monkeypatch.setattr(coding, "execution_terms", terms)
    h.before_grant(monkeypatch, lambda: armed.append(True))
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    assert armed, h.said(got)
    _kept_refusal(helpers, rig, got, before, mid, "G6_E_MISSION_REFUSED")


def test_a_tree_edited_before_the_record_keeps_the_review_and_mission(tmp_path, monkeypatch):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    edited = []

    def edit():
        (rig.repo / "calc.py").write_bytes(helpers.FIXED.encode() + b"# edited\n")
        edited.append(True)

    h.before_grant(monkeypatch, edit)
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    assert edited, h.said(got)
    _kept_refusal(helpers, rig, got, before, mid, "changed after its patch was captured")


@pytest.mark.xfail(strict=True, reason="limit-wlearn-fu3r2-unreadable-called-changed: unreadable is refused as tree changed")
def test_a_captured_file_unreadable_before_the_record_is_not_called_a_change(tmp_path, monkeypatch):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    armed = []
    real_open = open

    def guarded(file, *args, **kwargs):
        path = Path(os.fspath(file)) if isinstance(file, (str, os.PathLike)) else None
        if armed and path is not None and path.name == "calc.py" and path.parent.name == rig.repo.name:
            raise PermissionError(13, "Permission denied", str(file))
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(repo_tests, "open", guarded, raising=False)
    h.before_grant(monkeypatch, lambda: armed.append(True))
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    assert armed and rig.reviewed, h.said(got)
    assert rig.submitted == [] and h.new_grants(rig.wf, before, mid) == [], h.said(got)
    assert (rig.repo / "calc.py").read_bytes() == helpers.FIXED.encode()
    text = str(got.get("mission") or got)
    assert "changed after its patch was captured" not in text, (
        f"the captured file was only unreadable when the grant re-read the tree (its bytes are the captured ones), "
        f"yet the refusal says the tree changed: {h.said(got.get('mission') or got)!r}")
