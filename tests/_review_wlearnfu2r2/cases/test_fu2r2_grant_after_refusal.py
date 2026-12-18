"""Review wlearn-fu2 2, (b)/(c): a submission refused after its patch grant was recorded keeps the grant.

Repair 2 moved the confirmation and awaiting checks before the grant (FU2R1-4). mission.submit still records the
grant (api.allow_execution) and only then checks that the working tree did not move (PATCH_CHANGED), runs the review
(which may refuse: no isolation backend, a refused request) and checks freshness again. Each of those refusals ends
the submission with nothing submitted, but the person's patch grant for the mission stays, so the next submit of the
same bytes is never asked about again.

The person's repository, the MCP server, its dialogs, the frozen standards, the grant records and the real
mission.submit are used (tests/core/test_mcp_mission.py's Rig: truth.run_suite, objective.preflight, coding.advance,
the downstream review_patch and api.submit_patch are stood in, as the lane's own tests do). No repository code runs.
"""
from pathlib import Path
import asyncio
import importlib.util

import pytest

from g6.workforce import api, coding
from g6.harness import patch_review

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


def _core():
    # restated (lead ruling, repair 2): load the repository's own mission rig, as the check's setup names it.
    spec = importlib.util.spec_from_file_location(
        "fu2r2_mcp_helpers", Path(__file__).resolve().parents[2] / "core" / "test_mcp_mission.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _grants(wf):
    return list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))


def _submit(core, rig, mid):
    async def call():
        async with rig.client(core.named) as client:
            return await core.finished(client, core.data(await client.call_tool(
                "g6_mission_submit", {"mission_id": mid, "repo": str(rig.repo)})))

    return asyncio.run(call())


def _ready(tmp_path, monkeypatch):
    core = _core()
    rig = core.Rig(tmp_path, monkeypatch)
    mid = rig.create()["mission_id"]
    rig.confirm(mid)
    rig.waiting_for_a_patch()
    (rig.repo / "calc.py").write_bytes(core.FIXED.encode())
    return core, rig, mid


def _said(got):
    return str(got.get("error") or (got.get("warning_card") or {}).get("message") or got.get("result") or got)[:200]


def test_a_tree_moved_after_the_grant_refuses_and_leaves_no_grant(tmp_path, monkeypatch):
    core, rig, mid = _ready(tmp_path, monkeypatch)
    real = api.allow_execution

    def granted_then_edited(*args, **kwargs):
        found = real(*args, **kwargs)
        (rig.repo / "calc.py").write_bytes(b"def double(x):\n    return 2 * x\n")  # the agent's next edit
        return found

    monkeypatch.setattr(api, "allow_execution", granted_then_edited)
    before = _grants(rig.wf)
    rig.asked.clear()
    got = _submit(core, rig, mid)
    if rig.submitted:
        return  # a revision that submits whatever it read: FU2R1-3's finding, not this one
    new = [g["detail"]["lines"][-2] for g in _grants(rig.wf) if g not in before]
    assert not new, (f"submit refused ({_said(got)!r}) and submitted nothing, yet the patch grant it recorded first "
                     f"stays: {new!r}; the next submit of those bytes asks no one")


def test_a_review_that_refuses_leaves_no_patch_grant(tmp_path, monkeypatch):
    from g6.core.door import blocked_reply

    core, rig, mid = _ready(tmp_path, monkeypatch)
    monkeypatch.setattr(patch_review, "review_patch", lambda repo, **k: blocked_reply(
        "[G6_E_ISOLATION_UNAVAILABLE] no boundary here"))
    before = _grants(rig.wf)
    rig.asked.clear()
    got = _submit(core, rig, mid)
    assert rig.submitted == [] and len(rig.asked) == 1, (got, rig.asked)
    new = [g["detail"]["lines"][-2] for g in _grants(rig.wf) if g not in before]
    assert not new, (f"the review refused ({_said(got)!r}) and nothing was submitted, yet the patch grant stays: "
                     f"{new!r}")
