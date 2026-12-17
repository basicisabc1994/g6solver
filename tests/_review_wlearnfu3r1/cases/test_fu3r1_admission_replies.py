"""Review wlearn-fu3 1, (b): g6_mission_submit's admission and replies, field by field, against c45e4f3b.

The entry checks (submission_execution's preflight, confirmation_pending, awaiting) are unchanged in the range; the
controls below pin their replies so both revisions can be compared. The last test pins the reply of a submission the
mission refuses after its review ran (size cap; cancel during the review): at c45e4f3b that reply is the review's reply
with ``mission`` (as g6_mission_submit documents: "Its reply is the review's compact reply, with assessment.report ...
and mission, the mission's state"); fu3 repair 1 moved the refusal into api.allow_execution, ahead of the grant, and it
now leaves mission.submit through the outer _guarded as a bare refusal.

Real mission.submit, MCP server, dialog and grant records; the Rig stands in for the review, as the lane does.
"""
import pytest

from g6.harness import patch_review
from g6.workforce import api
from g6.workforce.runs import MAX_ARTIFACT_BYTES
from g6.workforce.runtime import Runtime

import fu3r1_helpers as h

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")

REAL_AWAITING = Runtime.awaiting


def _fields(got):
    text = str(got.get("error") or got.get("result") or "")
    return {"ok": got.get("ok"), "completion_state": got.get("completion_state"),
            "code": got.get("code"), "said": text[:90], "has_mission": "mission" in got,
            "has_assessment": "assessment" in got}


def test_control_awaiting_plan_with_the_real_awaiting_is_refused_after_the_dialog(tmp_path, monkeypatch):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    monkeypatch.setattr(Runtime, "awaiting", REAL_AWAITING)
    assert rig.wf.missions.get(mid)["status"] == "awaiting_plan"
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    assert len(rig.asked) == 1 and rig.reviewed == [] and rig.submitted == []
    assert h.grants(rig.wf) == before
    assert _fields(got) == {"ok": False, "completion_state": "blocked-escalated", "code": "G6_E_MISSION_REFUSED",
                            "said": "[G6_E_MISSION_REFUSED] This mission is not waiting for a patch: read g6_mission_status.",
                            "has_mission": False, "has_assessment": False}, _fields(got)


def test_control_cancelled_before_submit_is_refused_before_the_dialog(tmp_path, monkeypatch):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    rig.wf.missions.cancel(mid, reason="stopped", actor="human")
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    assert rig.asked == [] and rig.reviewed == [] and rig.submitted == []
    assert h.grants(rig.wf) == before
    fields = _fields(got)
    assert fields["ok"] is False and fields["completion_state"] == "blocked-escalated", fields
    assert "not waiting for a patch" in fields["said"], fields


def test_control_unconfirmed_is_refused_after_the_dialog(tmp_path, monkeypatch):
    helpers = h.core()
    rig = helpers.Rig(tmp_path, monkeypatch)
    mid = rig.create()["mission_id"]
    rig.waiting_for_a_patch()
    (rig.repo / "calc.py").write_bytes(helpers.FIXED.encode())
    rig.asked.clear()
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    assert rig.reviewed == [] and rig.submitted == []
    assert h.grants(rig.wf) == before
    fields = _fields(got)
    assert fields["ok"] is False and fields["completion_state"] == "blocked-escalated", fields
    assert "G6_E_HUMAN_APPROVAL_REQUIRED" in str(got), fields
    assert len(rig.asked) == 1, rig.asked


@pytest.mark.parametrize("refusal", ["too-large", "cancelled-during-review"])
def test_a_refusal_after_the_review_keeps_the_review_and_mission_reply(tmp_path, monkeypatch, refusal):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    monkeypatch.setattr(api, "submit_patch", h.REAL_SUBMIT)
    if refusal == "too-large":
        (rig.repo / "calc.py").write_bytes((helpers.FIXED + "# " + "x" * (MAX_ARTIFACT_BYTES + 1024) + "\n").encode())
    else:
        stood_in = patch_review.review_patch

        def review_then_cancel(repo, **kwargs):
            found = stood_in(repo, **kwargs)
            rig.wf.missions.cancel(mid, reason="the person stopped it", actor="human")
            return found

        monkeypatch.setattr(patch_review, "review_patch", review_then_cancel)
    got = h.submit(helpers, rig, mid)
    assert rig.asked and rig.reviewed, f"no submission reached the dialog and review: {h.said(got)!r}"
    fields = _fields(got)
    assert fields["completion_state"] == "blocked-escalated", fields
    assert fields["has_assessment"] and fields["has_mission"], (
        f"the review ran and the mission refused the submission, but the reply carries neither the review's "
        f"assessment nor mission (c45e4f3b keeps both): {fields}")
    assert (got["mission"] or {}).get("completion_state") == "blocked-escalated", got["mission"]
