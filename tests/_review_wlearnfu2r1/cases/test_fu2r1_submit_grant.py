"""Review wlearn-fu2 1, (a)/(b): what the g6_mission_submit dialog binds, and what is then recorded and submitted.

The person's repository, the MCP server, its dialogs, the frozen standards, the grant records and the real
mission.submit are used (tests/core/test_mcp_mission.py's Rig: truth.run_suite, objective.preflight and
coding.advance are stood in, and Rig.waiting_for_a_patch stands in the downstream review_patch and api.submit_patch,
as tests/harness/test_wire_learn_fu2_repair1.py does). No repository code runs.
"""
from pathlib import Path
import asyncio
import importlib.util

import pytest

from g6.workforce import api, bench, coding

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


def _core():
    # restated (lead ruling, repair 2): load the repository's own mission rig, as the check's setup names it.
    spec = importlib.util.spec_from_file_location(
        "fu2r1_mcp_helpers", Path(__file__).resolve().parents[2] / "core" / "test_mcp_mission.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _grants(wf):
    return list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))


def _submit(core, rig, mid, handler=None):
    handler = handler or core.named

    async def call():
        async with rig.client(handler) as client:
            return await core.finished(client, core.data(await client.call_tool(
                "g6_mission_submit", {"mission_id": mid, "repo": str(rig.repo)})))

    return asyncio.run(call())


def _tree_digest(wf, mid, files):
    standard = coding.frozen(wf, mid)
    snapshot = bench._repo(standard["snapshot"], wf.venture_id)
    return bench._tree_digest(bench._replay_tree(snapshot, files).items())


def test_a_patch_grant_for_one_mission_is_not_silently_used_for_another(tmp_path, monkeypatch):
    """Two open missions on one folder and base HEAD (create always starts a new one). The person grants mission A's
    exact patch in A's dialog ("Mission: A"). Mission B's submit of the same text must ask for B's own grant."""
    core = _core()
    rig = core.Rig(tmp_path, monkeypatch)
    first = rig.create()["mission_id"]
    second = rig.create()["mission_id"]
    assert first and second and first != second
    rig.confirm(first)
    rig.confirm(second)
    rig.waiting_for_a_patch()
    (rig.repo / "calc.py").write_bytes(core.FIXED.encode())
    rig.asked.clear()
    _submit(core, rig, first)
    assert len(rig.asked) == 1 and f"Mission: {first}." in rig.asked[0]
    rig.asked.clear()
    got = _submit(core, rig, second)
    named_b = [g for g in _grants(rig.wf) if f"Mission: {second}." in "\n".join(g["detail"]["lines"])]
    assert rig.asked or named_b or len(rig.submitted) < 2, (
        f"mission {second}'s patch was submitted with no dialog and no grant naming it: the only grant covering its "
        f"replay tree is the one the person read as 'Mission: {first}'. asked={rig.asked!r}, "
        f"grant lines={[g['detail']['lines'][-2] for g in _grants(rig.wf)]!r}, "
        f"submitted={len(rig.submitted)}, reply mission={(got.get('mission') or {}).get('mission_id')!r}")


def test_the_submitted_patch_is_the_one_the_person_granted(tmp_path, monkeypatch):
    """The job re-reads the tree and records the grant for exactly the dialog's lines, then reads the files again to
    submit them. An agent edit in that window (simulated right after the grant is recorded) must not be submitted as
    if it were the granted patch."""
    core = _core()
    rig = core.Rig(tmp_path, monkeypatch)
    mid = rig.create()["mission_id"]
    rig.confirm(mid)
    rig.waiting_for_a_patch()
    (rig.repo / "calc.py").write_bytes(core.FIXED.encode())
    other = "def double(x):\n    return 2 * x\n"
    real = api.allow_execution

    def granted_then_edited(*args, **kwargs):
        found = real(*args, **kwargs)
        (rig.repo / "calc.py").write_bytes(other.encode())  # the agent's next edit lands after the grant
        return found

    monkeypatch.setattr(api, "allow_execution", granted_then_edited)
    rig.asked.clear()
    _submit(core, rig, mid)
    wf = rig.wf
    granted = {g["detail"]["digest"] for g in _grants(wf) if f"Mission: {mid}." in "\n".join(g["detail"]["lines"])}
    assert len(rig.asked) == 1 and granted
    for files in rig.submitted:
        digest = _tree_digest(wf, mid, files)
        assert digest in granted, (
            f"the person granted patch-tree digest(s) {sorted(granted)} in the dialog, but submit then read the tree "
            f"again and submitted a different patch {files!r} (digest {digest}); its learned probes can never replay "
            "at close, and nothing told the agent or the person")


def test_an_accepted_dialog_records_no_grant_when_submit_then_refuses(tmp_path, monkeypatch):
    """An unconfirmed mission takes no patch. Submit asks for the patch grant first and records it, then refuses
    with UNCONFIRMED: the person granted execution for a submission that never happened."""
    core = _core()
    rig = core.Rig(tmp_path, monkeypatch)
    mid = rig.create()["mission_id"]
    rig.waiting_for_a_patch()   # the review and submission stand-ins only; the confirmation stays pending
    (rig.repo / "calc.py").write_bytes(core.FIXED.encode())
    before = _grants(rig.wf)
    rig.asked.clear()
    got = _submit(core, rig, mid)
    assert rig.submitted == [], got
    after = _grants(rig.wf)
    assert after == before, (
        f"submit to an unconfirmed mission was refused ({str(got.get('result') or got.get('error'))[:160]!r}) and "
        f"nothing was submitted, yet the person was asked ({len(rig.asked)} dialog) and a patch grant was recorded: "
        f"{[g['detail']['lines'][-2] for g in after if g not in before]!r}")
