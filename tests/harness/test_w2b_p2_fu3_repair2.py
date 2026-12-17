# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Construction, failed observations and durable meter discard at both review doors."""
import inspect

import pytest

from g6.harness import control, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND  # noqa: F401


@pytest.fixture(autouse=True)
def isolated_homes(tmp_path, monkeypatch):
    for name in ("G6_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        home = tmp_path / name.lower()
        home.mkdir()
        monkeypatch.setenv(name, str(home))


def unknown(disk, reply):
    scope = disk.host.observations[-1]
    assert scope.mode == "slow"
    assert scope.mode_result is None and scope.invoked is None
    assert scope.budget.ceilings == SLOW_REVIEW
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert "unproven mode acknowledgement was ignored" in str(reply.get("warning_card"))
    assert not [e for e in disk.events() if e.kind == "review_invoked"]
    return scope


def mount(disk, monkeypatch, kind):
    if kind == "trained":
        disk.host.mount("fast")
    else:
        monkeypatch.setattr(trained_route, "source", lambda: None)
    if kind == "no-cell":
        monkeypatch.setattr(control, "cell_inputs", lambda *args: None)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("kind", ["cold", "trained", "no-cell"])
@pytest.mark.parametrize("mode", ["fast", "slow"])
def test_construction_read_cannot_hide_an_in_window_decision(disk, monkeypatch, door, kind, mode):
    mount(disk, monkeypatch, kind)
    events = disk.held.events
    injected = []

    def during_construction(**filters):
        constructing = any(frame.function == "__init__" and isinstance(
            frame.frame.f_locals.get("self"), session_frame.Review) for frame in inspect.stack())
        if constructing and not injected:
            boundary = disk.frame.boundary
            result = REAL_APPEND(boundary.record, boundary.task, boundary.run, "mode_selected",
                session_id=boundary.session_id, phase=boundary.phase, invocation_id=boundary.invocation_id,
                data=dict(mode=mode, router_kind="cold_rule", risk="medium", novelty="seen",
                          competence_event="f" * 64, choice_reason="fallback"))
            assert result.status == "written"
            injected.append(result.event_id)
        return events(**filters)

    monkeypatch.setattr(disk.held, "events", during_construction)
    reply = disk.invoke(door)
    decisions = [e for e in disk.events() if e.kind == "mode_selected"]
    assert len(decisions) == 2 and decisions[0].event_id == injected[0]
    unknown(disk, reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("kind", ["cold", "trained", "no-cell"])
@pytest.mark.parametrize("fault", ["missing", "unreadable"])
def test_failed_opening_budget_still_invalidates_the_ack(disk, monkeypatch, door, kind, fault):
    mount(disk, monkeypatch, kind)
    modes, attempted, saved = [], [], []
    chain = disk.held.run_chain(disk.frame.boundary.task, disk.frame.boundary.run).path

    def append(*args, **kwargs):
        if args[3] == "budget_snapshot" and not attempted:
            attempted.append(True)
            if fault == "unreadable":
                saved.append(chain.read_bytes())
                chain.write_bytes(saved[0][:-10])
                return REAL_APPEND(*args, **kwargs)
            mode_args, mode_kwargs = modes[0]
            assert REAL_APPEND(*mode_args, **mode_kwargs).status == "written"
            return typed_writer.WriteResult("missing", missing=("append_failed",))
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == "mode_selected":
            modes.append((args, kwargs))
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    try:
        reply = disk.invoke(door)
    finally:
        if saved:
            chain.write_bytes(saved[0])
    unknown(disk, reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("fault", ["false", "raises"])
def test_discard_failure_cannot_leave_effective_fast_snapshots(disk, monkeypatch, door, fault):
    disk.host.mount("fast")
    modes, injected, refused = [], [], []

    def append(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == "mode_selected":
            modes.append((args, kwargs))
        if args[3] == "budget_snapshot" and not injected:
            mode_args, mode_kwargs = modes[0]
            injected.append(REAL_APPEND(*mode_args, **mode_kwargs).event_id)
        return result

    def annotate(event):
        refused.append(event.event_id)
        if fault == "raises":
            raise OSError("discard persistence unavailable")
        return False

    monkeypatch.setattr(typed_writer, "append_typed", append)
    monkeypatch.setattr(disk.held, "annotate", annotate)
    with pytest.warns(RuntimeWarning, match="G6_E_WORKFLOW_RECORD_UNREADABLE"):
        reply = disk.invoke(door)
    scope = unknown(disk, reply)
    assert scope.record_error == "G6_E_WORKFLOW_RECORD_UNREADABLE"
    assert refused
    discarded = {e.data["target"] for e in disk.held.annotations(disk.frame.boundary.task)
                 if e.data.get("note") == "DISCARDED"}
    effective = [e for e in disk.events() if e.kind == "budget_snapshot" and e.event_id not in discarded]
    assert not [e for e in effective if e.data["max_requests"] == FAST_REVIEW.requests]
