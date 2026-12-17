"""Review wlearn-fu3 1, (a): is the awaiting re-read in the same transaction as the grant record?

fu3 repair 1 re-reads the mission inside ``before_record`` (mission.py:449-457), then checks the size cap
(api.py:92-93), then records (api.py:94 -> coding.allow_execution -> record_evidence, coding.py:914-916). Nothing holds
the mission between the read and the record, and the record is not conditional on the mission's state. A cancel that
commits in that window, or a failure of the runtime after the record, leaves a grant for a submission that never
happened: the FU2R3-3 shape, through a narrower window.

Real mission.submit, MCP server, dialog and grant records. The Rig stands in for the review and the submission (its
mission stays awaiting_plan, which the real runtime would refuse whatever happens), so the submission here is the Rig's
stand-in with the runtime's own status refusal (runtime.py:489-491) in front of it: without the cancel it is accepted.
"""
import sqlite3

import pytest

from g6.workforce import api, coding

import fu3r1_helpers as h

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


def _runtime_status_check(monkeypatch, rig):
    """The Rig's stand-in submission, refused as runtime._written refuses a mission that is no longer running."""
    stood_in = api.submit_patch

    def submit(wf, mission_id, files, *, review=None):
        status = wf.missions.get(mission_id)["status"]
        if status in ("cancelled", "done", "closing"):
            raise ValueError(f"mission {mission_id} is {status}, not active: nothing is waiting")
        return stood_in(wf, mission_id, files, review=review)

    monkeypatch.setattr(api, "submit_patch", submit)


def _cancel_in_the_window(monkeypatch, rig, mid, landed):
    real_record = coding.allow_execution

    def record(wf, terms, **kwargs):
        # the person's cancel commits after the precondition passed and before the grant row is written
        if terms.get("mission_id") == mid and not landed:
            landed.append(rig.wf.missions.get(mid)["status"])
            rig.wf.missions.cancel(mid, reason="the person stopped it", actor="human")
        return real_record(wf, terms, **kwargs)

    monkeypatch.setattr(coding, "allow_execution", record)


@pytest.mark.parametrize(
    "cancel",
    [
        pytest.param(False, id="control"),
        pytest.param(
            True,
            id="cancel",
            marks=pytest.mark.xfail(
                strict=True,
                reason=(
                    "limit-wlearn-fu3r1-grant-state-atomicity: "
                    "cancelling between the awaiting re-read and evidence record can leave a grant "
                    "though the subsequent submission is refused"
                ),
            ),
        ),
    ],
)
def test_a_cancel_between_the_awaiting_reread_and_the_record_leaves_no_grant(tmp_path, monkeypatch, cancel):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    _runtime_status_check(monkeypatch, rig)
    landed = []
    if cancel:
        _cancel_in_the_window(monkeypatch, rig, mid, landed)
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    assert rig.asked and rig.reviewed, f"no submission reached the dialog and review: {h.said(got)!r}"
    new = h.new_grants(rig.wf, before, mid)
    if not cancel:
        assert rig.submitted == [{"calc.py": helpers.FIXED}] and len(new) == 1, h.said(got)
        return
    assert landed and landed[0] != "cancelled", f"the cancel did not land in the window: {landed} {h.said(got)!r}"
    assert rig.wf.missions.get(mid)["status"] == "cancelled"
    assert rig.submitted == []
    assert (got.get("mission") or got).get("completion_state") == "blocked-escalated", h.said(got)
    assert not new, (f"the mission was cancelled between the awaiting re-read and the record and refused the "
                     f"submission ({h.said(got.get('mission') or got)!r}), yet the grant was recorded: "
                     f"{[g['digest'][:12] for g in new]}")


@pytest.mark.xfail(
    strict=True,
    reason=(
        "limit-wlearn-fu3r1-grant-withdrawal: "
        "a runtime failure after the evidence record and before an attempt opens can leave a grant "
        "for a submission that never happened"
    ),
)
def test_a_runtime_failure_after_the_record_leaves_no_grant(tmp_path, monkeypatch):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    tried = []

    def locked(wf, mission_id, files, *, review=None):   # the runtime's store fails before any attempt opens
        tried.append(True)
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(api, "submit_patch", locked)
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    assert rig.asked and rig.reviewed, f"no submission reached the dialog and review: {h.said(got)!r}"
    assert tried, f"the submission was never tried: {h.said(got)!r}"
    new = h.new_grants(rig.wf, before, mid)
    assert not new, (f"the submission failed before any attempt opened ({h.said(got)!r}); nothing was submitted, yet "
                     f"the grant recorded before it stays: {[g['digest'][:12] for g in new]}")
