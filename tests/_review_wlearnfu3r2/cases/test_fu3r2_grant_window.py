"""Review wlearn-fu3 2, (c): a refusal after the record that is not a cancel, on a mission that stays open.

limit-wlearn-fu3r1-grant-state-atomicity names one trigger, a cancel between submit's awaiting re-read and the record,
and describes its leftover grant for a cancelled mission ("cannot reopen or submit the cancelled mission").
limit-wlearn-fu3r1-grant-withdrawal names a runtime failure (its evidence: the store raising past _guarded).

The same window (mission.py:454-461 reads; api.py:94 records, unconditionally) also admits a concurrent submission
taking the patch unit: the runtime then refuses this submission as "not waiting" (runtime.py:497-499), a refusal, not a
failure, and the mission stays open. Its leftover grant is for a patch the mission never received, and a later retry
of that patch skips the person's dialog (submission_execution finds it allowed, mission.py:303-304).

Real mission.submit, MCP server, dialog, grant records and submission_execution; the Rig stands in for the review and
the submission, here with runtime._written's unit check in front of it.
"""
from types import SimpleNamespace

import pytest

from g6.mcp import mission as mission_mod
from g6.workforce import api, coding
from g6.workforce.runtime import Runtime

import fu3r2_helpers as h

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


@pytest.mark.parametrize("taken", [False, pytest.param(True, marks=pytest.mark.xfail(
    strict=True, reason="limit-wlearn-fu3r1-grant-state-atomicity: mission or unit state can change before the record"))],
    ids=["control", "taken"])
def test_a_unit_taken_between_the_reread_and_the_record_leaves_no_grant(tmp_path, monkeypatch, taken):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    state = {"taken": False}
    monkeypatch.setattr(Runtime, "awaiting",
                        lambda runtime, m: [] if state["taken"] else [SimpleNamespace(key="patch")])
    stood_in = api.submit_patch

    def submit(wf, mission_id, files, *, review=None):
        if state["taken"]:
            raise ValueError("unit 'patch' is not waiting for the chat (it is code's to run, not ready, taken, or out "
                             "of attempts)")
        return stood_in(wf, mission_id, files, review=review)

    monkeypatch.setattr(api, "submit_patch", submit)
    real_record = coding.allow_execution
    landed = []

    def record(wf, terms, **kwargs):
        # another submission of this mission takes the patch unit after before_record's re-read passed
        if taken and terms.get("mission_id") == mid and not landed:
            landed.append(True)
            state["taken"] = True
        return real_record(wf, terms, **kwargs)

    monkeypatch.setattr(coding, "allow_execution", record)
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    assert rig.asked and rig.reviewed, h.said(got)
    new = h.new_grants(rig.wf, before, mid)
    if not taken:
        assert rig.submitted == [{"calc.py": helpers.FIXED}] and len(new) == 1, h.said(got)
        return
    assert landed and rig.submitted == [], h.said(got)
    status = rig.wf.missions.get(mid)["status"]
    assert status != "cancelled", status
    assert (got.get("mission") or got).get("completion_state") == "blocked-escalated", h.said(got)
    state["taken"] = False   # the other attempt ends; the unit waits again
    retry = mission_mod.submission_execution(mid, str(rig.repo))
    assert not new, (
        f"a concurrent submission took the unit after the re-read; this submission was refused "
        f"({h.said(got.get('mission') or got)!r}) and the mission stays open ({status!r}), yet the grant was recorded "
        f"({[g['digest'][:12] for g in new]}); a retry of the same patch now asks the person "
        f"{'nothing' if 'lines' not in retry else 'again'} ({sorted(retry)})")
