"""Probe string boundaries through the in-memory MCP client; no runner exists."""
import asyncio
# ADAPTED: removed the unused pathlib.Path import from the original fixture plumbing.

import pytest
from fastmcp import Client

from g6.mcp import build_server, improve
from g6.self_maintenance.envelope import CYCLE_LOG, CycleLog, stop_standing


@pytest.mark.parametrize("reason", ["", "   \n\t", "stop\u2028please", "\N{ROCKET}", "\x00"])
def test_stop_text_cannot_prevent_a_schema_accepted_stop(tmp_path, monkeypatch, reason):
    (tmp_path / "settings.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    log = CycleLog(tmp_path / CYCLE_LOG)
    log.start("Ada", stops=0)
    entered = []
    real_stop = improve.stop

    def observed(folder, reason=""):
        entered.append(reason)
        return real_stop(folder, reason)

    monkeypatch.setattr(improve, "stop", observed)

    async def call():
        async with Client(build_server()) as client:
            return await client.call_tool("g6_improve_stop", {"folder": str(tmp_path), "reason": reason})

    error = None
    try:
        asyncio.run(call())
    except Exception as exc:
        error = type(exc).__name__
    if not entered:
        assert error is not None, "a request never reaching the tool must have been rejected"
        return
    assert stop_standing(tmp_path), (  # ADAPTED: stop_standing now reads the start itself.
        f"schema-accepted stop reason {reason!r} left the start admitted; client error={error}"
    )
