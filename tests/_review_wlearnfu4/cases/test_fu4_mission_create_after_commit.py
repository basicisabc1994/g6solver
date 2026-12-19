"""Review wlearn-fu 4, (d): g6_mission_create for a folder after a commit, while an older mission is still open.

g6.mcp.mission.execution sends a create to _patch_execution whenever any open mission of the folder has a baseline
other than HEAD (mission.py:257-259), and create() then treats the folder path as the old mission's patch grant
(mission.py:321-327). A person who commits and then asks for a NEW mission, with a new objective, never gets one while
the old mission is open.

The person's repository, the MCP server, its dialogs and the frozen standards are real (tests/core/test_mcp_mission.py's
Rig: only truth.run_suite, objective.preflight and coding.advance are stood in, as that file does). No repository
code runs.
"""
from pathlib import Path
import asyncio
import importlib.util

import pytest

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


def _core():
    # restated (lead ruling, repair 2): load the repository's own mission rig, as the check's setup names it.
    spec = importlib.util.spec_from_file_location(
        "fu4_mcp_helpers", Path(__file__).resolve().parents[2] / "core" / "test_mcp_mission.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


NEW = "Make double reject negative input."


@pytest.mark.parametrize("committed", [
    pytest.param({"README.md": "# notes\n"}, id="commit-outside-scope"),
    pytest.param({"calc.py": "def double(x):\n    return x + x\n"}, id="commit-inside-scope"),
])
def test_a_new_mission_can_be_created_after_a_commit_while_an_older_one_is_open(tmp_path, monkeypatch, committed):
    core = _core()
    rig = core.Rig(tmp_path, monkeypatch)
    first = rig.create()
    old = first.get("mission_id")
    assert old and first.get("status") not in ("done", "cancelled"), first
    core._commit(rig.repo, committed)
    rig.asked.clear()

    async def flow():
        async with rig.client() as client:
            return await core.finished(client, core.data(await client.call_tool(
                "g6_mission_create", {**rig.arguments(), "objective": NEW})))

    second = asyncio.run(flow())
    made = second.get("mission_id")
    assert made and made != old, (
        f"after a commit, g6_mission_create with a new objective did not create a mission while {old} is open: "
        f"mission_id={made!r}, code={second.get('code')!r}, said={str(second.get('error') or second.get('result'))[:300]!r}, "
        f"person asked={[str(a)[:160] for a in rig.asked]!r}")
