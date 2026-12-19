"""Group 2 through the MCP tools a person's client calls: a stop always stands, and a start running at the same moment
never absorbs it (g6_improve_start, g6_improve_stop, g6_improve_status over ``fastmcp.Client(build_server())``)."""
from __future__ import annotations

import asyncio
import threading
import time

import pytest

pytest.importorskip("fastmcp")
from fastmcp import Client  # noqa: E402

from g6.mcp import improve  # noqa: E402
from g6.metaharness import runner  # noqa: E402
from g6.self_maintenance import envelope  # noqa: E402
from g6.self_maintenance.envelope import CycleLog  # noqa: E402
from g6.self_maintenance.pacing import read_settings  # noqa: E402
from tests.core.test_mcp_improve import Rig, data  # noqa: E402

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


@pytest.fixture
def rig(tmp_path, monkeypatch) -> Rig:
    made = Rig(tmp_path, monkeypatch)
    made.enrol()
    return made


def _code(reply: dict) -> str:
    return reply["warning_card"]["code"]


def _stopped(rig: Rig) -> None:
    """The stop stands by every reader: the runner's gate, the status tool, and the canonical stop."""
    assert runner._gate(rig.root, read_settings(rig.root))[0], "a runner would start on a start the stop came after"
    status = rig.call("g6_improve_status", folder=str(rig.root))
    assert status["stop"] and status["stop_code"], status
    assert envelope.stop_standing(rig.root)


def test_control_a_start_then_a_stop_both_through_mcp(rig):
    started = rig.start()        # the stand-in runner ends at once, so the watch may say so; what matters is the spawn
    assert rig.spawned == [rig.root] and started["started_by"] == "Ada", started
    assert not runner._gate(rig.root, read_settings(rig.root))[0], "no stop stands before the stop"
    stopped = rig.call("g6_improve_stop", folder=str(rig.root), reason="owner's review")
    assert _code(stopped) == improve.STOP_ASKED and stopped["recorded"]["the stop"] is True
    _stopped(rig)


def test_a_stop_while_the_start_dialog_is_open_is_not_absorbed(rig):
    """The person agrees in the dialog after another client stopped the loop: the start lifts only what they read."""
    stops = []

    async def agree_after_a_stop(message, response_type, params, context):
        async with Client(rig.server) as other:
            stops.append(data(await other.call_tool("g6_improve_stop", {"folder": str(rig.root), "reason": "mid-dialog"})))
        return response_type(value="Ada")

    got = rig.start(agree_after_a_stop)
    assert [_code(s) for s in stops] == [improve.STOP_ASKED]
    assert got["completion_state"] == "blocked-escalated" and rig.spawned == []
    _stopped(rig)


def test_a_stop_while_the_start_holds_its_locks_is_not_absorbed(rig, monkeypatch):
    """A stop that arrives while the start has written its row under its locks: the start refuses on that reading and
    spawns nothing, the stop's own receipt says it stands, and status shows it."""
    written, real_start = threading.Event(), CycleLog.start
    before = set(envelope._STOP_PENDING)

    def row_then_wait(self, *args, **kwargs):
        recorded = real_start(self, *args, **kwargs)
        written.set()
        deadline = time.monotonic() + 10
        while not set(envelope._STOP_PENDING) - before and time.monotonic() < deadline:   # the stop has begun
            time.sleep(0.01)
        return recorded

    monkeypatch.setattr(CycleLog, "start", row_then_wait)

    async def flow():
        async with rig.client() as client, Client(rig.server) as other:
            start = asyncio.create_task(client.call_tool("g6_improve_start", {"folder": str(rig.root)}))
            while not written.is_set():
                assert not start.done(), data(start.result())
                await asyncio.sleep(0.01)
            stop = data(await other.call_tool("g6_improve_stop", {"folder": str(rig.root), "reason": "concurrent"}))
            return data(await start), stop

    got, stopped = asyncio.run(flow())
    monkeypatch.setattr(CycleLog, "start", real_start)
    assert _code(stopped) == improve.STOP_ASKED and stopped["recorded"]["the stop"] is True
    assert got["completion_state"] == "blocked-escalated" and rig.spawned == [], got
    _stopped(rig)
