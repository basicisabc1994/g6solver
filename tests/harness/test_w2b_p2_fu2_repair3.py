# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Ambiguous decisions and stopped reply ownership through Python and MCP."""
import asyncio
import importlib
from dataclasses import replace

import pytest

from g6.harness import control, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests._review_w2bp2fu4.test_adversarial import REAL_APPEND, disk  # noqa: F401
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401


@pytest.fixture(autouse=True)
def _isolated_homes(tmp_path, monkeypatch):
    for name in ("G6_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        home = tmp_path / name.lower()
        home.mkdir()
        monkeypatch.setenv(name, str(home))


def assert_unknown(reply, disk):
    scope = disk.host.observations[-1]
    assert scope.mode_result is None and scope.invoked is None
    assert not [event for event in disk.events() if event.kind == "review_invoked"]
    assert scope.mode == "slow" and scope.budget.ceilings == SLOW_REVIEW
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert "unproven mode acknowledgement was ignored" in str(reply.get("warning_card"))
    compact = review_reply.compact(reply, "repair3", None)
    assert route(compact) == route(reply)
    assert "unproven mode acknowledgement was ignored" in str(compact.get("warning_card"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("unavailable", [False, True], ids=["cell", "no-cell"])
@pytest.mark.parametrize("link", ["different", "missing"])
def test_second_fresh_decision_is_ambiguous(disk, monkeypatch, door, unavailable, link):
    disk.host.path.write_bytes(b"null")
    if unavailable:
        monkeypatch.setattr(control, "cell_inputs", lambda *args: None)

    def append(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == "mode_selected":
            data = dict(kwargs["data"], mode="slow" if kwargs["data"]["mode"] == "fast" else "fast")
            if link == "different":
                extra = REAL_APPEND(*args, **dict(kwargs, data=dict(data, competence_event="f" * 64)))
                assert extra.status == "written"
            else:
                event, = [event for event in disk.events() if event.event_id == result.event_id]
                payload = dict(event.data, mode=data["mode"], seq=event.data["seq"] + 1000)
                payload.pop("w_version")
                payload.pop("competence_event")
                assert disk.held.append(replace(event, event_id="f" * 64, data=payload))
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    reply = disk.invoke(door)
    assert len([event for event in disk.events() if event.kind == "mode_selected"]) == 2
    assert_unknown(reply, disk)


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_opposite_trained_decisions_are_unknown(disk, monkeypatch, door):
    disk.host.mount("fast")

    def append(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == "mode_selected":
            extra = REAL_APPEND(*args, **dict(kwargs, data=dict(kwargs["data"], mode="slow")))
            assert extra.status == "written"
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    reply = disk.invoke(door)
    decisions = [event for event in disk.events() if event.kind == "mode_selected"]
    assert len(decisions) == 2 and {event.data["mode"] for event in decisions} == {"fast", "slow"}
    for key in ("session_id", "invocation_id", "competence_event", "policy_sha256"):
        assert len({event.data[key] for event in decisions}) == 1
    assert_unknown(reply, disk)


class ReplyStopped(BaseException):
    """A host stop outside Exception, independent of the built-in stop types."""


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("stop", [KeyboardInterrupt, asyncio.CancelledError, GeneratorExit, ReplyStopped],
                         ids=["interrupt", "cancel", "generator", "host-stop"])
@pytest.mark.parametrize("next_mode", ["missing", "slow", "fast"])
def test_stop_discards_route_and_next_reply_decides(disk, monkeypatch, door, stop, next_mode):
    disk.host.path.write_bytes(b"null")
    original = importlib.import_module
    requested = stop("stop before route collection")

    def stopped(name, *args, **kwargs):
        if name == "g6.harness.trained_route" and any(
                event.kind == "mode_selected" for event in disk.events()):
            raise requested
        return original(name, *args, **kwargs)

    with monkeypatch.context() as stopping:
        stopping.setattr(importlib, "import_module", stopped)
        with pytest.raises(stop) as caught:
            disk.invoke(door)
    assert caught.value is requested
    assert not disk.host.observations
    assert not [event for event in disk.events() if event.kind in ("review_invoked", "budget_snapshot")]
    assert session_frame._REVIEW.get() is None and session_frame._INVOCATION.get() is None
    assert trained_route._ROUTE.get() is None

    prior = {event.event_id for event in disk.events()}
    if next_mode == "missing":
        def missing(name, *args, **kwargs):
            if name == "g6.harness.control_data":
                raise ImportError("control data unavailable for next reply")
            return original(name, *args, **kwargs)
        monkeypatch.setattr(importlib, "import_module", missing)
    else:
        disk.host.mount(next_mode)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    expected = "fast" if next_mode == "fast" else "slow"
    assert scope.mode == expected
    assert scope.budget.ceilings == (FAST_REVIEW if expected == "fast" else SLOW_REVIEW)
    assert route(reply) is None or route(reply)["mode"] == scope.mode
    added = [event for event in disk.events() if event.event_id not in prior]
    decisions = [event for event in added if event.kind == "mode_selected"]
    if next_mode == "missing":
        assert not decisions and scope.mode_result is None and scope.invoked is None
    else:
        decision, = decisions
        assert scope.mode_result.event_id == decision.event_id
        assert decision.data["mode"] == route(reply)["mode"] == scope.mode
        invoked, = [event for event in added if event.kind == "review_invoked"]
        assert scope.invoked.event_id == invoked.event_id
        assert invoked.data["mode_event"] == decision.event_id
