"""Review wlearn-fu3 1: the person's repository, the MCP server and its dialog (tests/core/test_mcp_mission.py's Rig,
which stands in for the review, the suite run, the preflight and coding.advance, as the lane's own tests do)."""
from pathlib import Path
import asyncio
import importlib.util
import subprocess

from g6.workforce import api, coding

#: Captured at import, before any Rig stands in for it.
REAL_SUBMIT = api.submit_patch


def core():
    spec = importlib.util.spec_from_file_location(
        "fu3r1_mcp_helpers", Path(__file__).resolve().parents[1] / "core" / "test_mcp_mission.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def grants(wf):
    return list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))


def new_grants(wf, before, mid):
    return [g["detail"] for g in grants(wf) if g not in before and g["detail"].get("mission_id") == mid]


def submit(helpers, rig, mid):
    async def call():
        async with rig.client(helpers.named) as client:
            return await helpers.finished(client, helpers.data(await client.call_tool(
                "g6_mission_submit", {"mission_id": mid, "repo": str(rig.repo)})))

    return asyncio.run(call())


def ready(tmp_path, monkeypatch):
    helpers = core()
    rig = helpers.Rig(tmp_path, monkeypatch)
    mid = rig.create()["mission_id"]
    rig.confirm(mid)
    rig.waiting_for_a_patch()
    (rig.repo / "calc.py").write_bytes(helpers.FIXED.encode())
    rig.asked.clear()
    return helpers, rig, mid


def after_grant(monkeypatch, act):
    """Run ``act`` right after api.allow_execution has recorded the grant (before the submission)."""
    real = api.allow_execution

    def allow(*args, **kwargs):
        got = real(*args, **kwargs)
        act()
        return got

    monkeypatch.setattr(api, "allow_execution", allow)


def said(got):
    if not isinstance(got, dict):
        return str(got)[:240]
    card = got.get("warning_card") or {}
    return str(got.get("error") or card.get("message") or got.get("result") or got)[:240]


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=Review", "-c", "user.email=review@example.invalid",
                    *args], check=True, capture_output=True)
