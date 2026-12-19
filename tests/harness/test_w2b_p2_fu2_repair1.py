# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Cold routing requires a new, matching mode record before changing an allowance.

The inherited schema-checked memory sink scripts persistence; review scopes,
read-back checks, allowances, Python/MCP replies and compaction are production.
These tests establish record agreement and ordering, not disk durability.
"""
from types import SimpleNamespace

import pytest

from g6.harness import control, control_data, patch_review, session_frame
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests.harness.test_w2b_p2_repair2 import CELL, evaluate, mounted  # noqa: F401


@pytest.fixture
def cold(mounted, monkeypatch):
    mounted.path.write_bytes(b"null")
    monkeypatch.setenv("G6_LEARNING", "off")
    observations = []

    def evaluated(root, **kwargs):
        observations.append(session_frame._REVIEW.get())
        return evaluate(root, **kwargs)

    monkeypatch.setattr(patch_review, "review_patch", evaluated)

    def invoke(door):
        with session_frame.use(mounted.frame):
            if door == "python":
                with control.reviewing("stop", mounted.root, "HEAD", "Review routing"):
                    return evaluated(mounted.root)
            return review_reply.review(mounted.root, base="HEAD", task="Review routing", requirements=[])

    return SimpleNamespace(host=mounted, invoke=invoke, observations=observations)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("fault", [
    "unreadable_before", "unreadable_after", "fabricated", "previous",
    "unreadable_fabricated", "unreadable_previous",
])
def test_unproven_cold_ack_changes_nothing(cold, monkeypatch, door, fault):
    # Removing read-back must fail these checks even with an identified writer ack.
    host = cold.host
    record = host.frame.boundary.record
    events = record.events
    old = None
    if fault in ("previous", "unreadable_previous"):
        assert cold.invoke(door)["assessment"]["mode_route"]["mode"] == "fast"
        old, = [event for event in host.stored if event.kind == "mode_selected"]
    cold.observations.clear()
    prior = {event.event_id for event in host.stored}
    append = typed_writer.append_typed

    def unreadable(**kwargs):
        raise OSError("mode acknowledgement store unavailable")

    def write(*args, **kwargs):
        kind = args[3]
        if kind == "mode_selected" and fault in ("fabricated", "unreadable_fabricated"):
            return typed_writer.WriteResult("written", event_id="e" * 64, seq=1000)
        if kind == "mode_selected" and fault in ("previous", "unreadable_previous"):
            return typed_writer.WriteResult("duplicate", event_id=old.event_id, seq=old.data["seq"])
        result = append(*args, **kwargs)
        if kind == "competence_assessed" and fault.startswith("unreadable_") and fault != "unreadable_after":
            monkeypatch.setattr(record, "events", unreadable)
        elif kind == "mode_selected":
            if fault == "unreadable_before":
                # A later readable record cannot supply the missing before snapshot.
                monkeypatch.setattr(record, "events", events)
            elif fault == "unreadable_after":
                monkeypatch.setattr(record, "events", unreadable)
        return result

    monkeypatch.setattr(typed_writer, "append_typed", write)
    reply = cold.invoke(door)
    scope, = cold.observations
    route = reply["assessment"]["mode_route"]
    assert route == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert scope.mode == "slow" and scope.budget.ceilings == SLOW_REVIEW
    assert scope.mode_result is None and scope.invoked is None
    added = [event for event in events() if event.event_id not in prior]
    assert not [event for event in added if event.kind == "review_invoked"]
    if fault in ("fabricated", "previous", "unreadable_fabricated", "unreadable_previous"):
        assert not [event for event in added if event.kind == "mode_selected"]
    assert review_reply.compact(reply, "cold-ack", None)["assessment"]["mode_route"] == route


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("cell_kind,mode,choice_reason", [
    ("ordinary", "fast", "fallback"), ("high_risk", "slow", "risk"), ("novel", "slow", "novelty"),
])
def test_readable_new_cold_ack_keeps_cold_rule(cold, monkeypatch, door, cell_kind, mode, choice_reason):
    # Rejecting every cold ack would break the ordinary fast control.
    host = cold.host
    if cell_kind == "high_risk":
        inputs = dict(CELL, risk="high")
        cell = control_data.feature_cell(**inputs)
        monkeypatch.setattr(control, "cell_inputs", lambda *args: dict(inputs))
        monkeypatch.setattr(control_data, "read_registry", lambda path=None: dict(
            version=1, schema_sha256=cell[1], cells=[dict(
                scope_id=cell[0], schema_sha256=cell[1], n=20, correct=18)]))
    elif cell_kind == "novel":
        monkeypatch.setattr(control_data, "read_registry", lambda path=None: dict(
            version=1, schema_sha256=control_data.SCHEMA_SHA256, cells=[]))

    reply = cold.invoke(door)
    scope, = cold.observations
    route = reply["assessment"]["mode_route"]
    assert route == dict(router="cold_rule", mode=mode, reason="invalid")
    selected, = [event for event in host.stored if event.kind == "mode_selected"]
    assert selected.data["router_kind"] == "cold_rule"
    assert selected.data["mode"] == scope.mode == route["mode"] == mode
    assert selected.data["choice_reason"] == choice_reason
    assert scope.budget.ceilings == (FAST_REVIEW if mode == "fast" else SLOW_REVIEW)
    assert scope.mode_result.event_id == selected.event_id
    assert scope.mode_result.seq == selected.data["seq"]
    assert selected.task == scope.boundary.task and selected.run == scope.boundary.run
    competence, = [event for event in host.stored if event.kind == "competence_assessed"]
    assert selected.data["competence_event"] == competence.event_id
    invoked, = [event for event in host.stored if event.kind == "review_invoked"]
    assert invoked.event_id == scope.invoked.event_id
    assert invoked.data["mode_event"] == selected.event_id
    assert competence.data["seq"] < selected.data["seq"] < invoked.data["seq"]
    assert review_reply.compact(reply, "cold-control", None)["assessment"]["mode_route"] == route
