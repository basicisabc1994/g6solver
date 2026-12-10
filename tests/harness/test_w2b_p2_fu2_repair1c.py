# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Cold-rule agreement and fail-safe store handling through Python and MCP.

The inherited schema-checked sink scripts persistence, not routing or allowances.
Both record and session readers are exercised; these checks do not prove disk durability.
"""
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import control, control_data, patch_review, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests.harness.test_w2b_p2_fu_repair3e import FALLBACKS
from tests.harness.test_w2b_p2_repair2 import CELL, evaluate, mounted  # noqa: F401


@pytest.fixture
def review(mounted, monkeypatch):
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

    return SimpleNamespace(host=mounted, observations=observations, invoke=invoke)


def _prerequisite_fault(host, monkeypatch, fault, stage, ack):
    if fault == "late":
        now = [10.]
        read = trained_route.read
        name = "json_value" if stage == "decode" else "valid"
        operation = getattr(trained_route, name)

        def late(*args, **kwargs):
            value = operation(*args, **kwargs)
            now[0] = 11.
            return value

        monkeypatch.setattr(trained_route, name, late)
        monkeypatch.setattr(trained_route, "read", lambda path: read(path, clock=lambda: now[0]))
    elif fault == "unreadable":
        if stage == "oversized":
            host.path.write_bytes(b" " * (trained_route.MAX_POLICY_BYTES + 1))
        else:
            opened = Path.open

            def unreadable(path, *args, **kwargs):
                if path == host.path and args == ("rb",):
                    raise OSError("policy unavailable")
                return opened(path, *args, **kwargs)

            monkeypatch.setattr(Path, "open", unreadable)
    else:
        append = typed_writer.append_typed

        def write(*args, **kwargs):
            if args[3] != stage:
                return append(*args, **kwargs)
            if fault == "unstored":
                return typed_writer.WriteResult(ack)
            return (typed_writer.WriteResult("written") if ack == "empty" else
                    typed_writer.WriteResult("written", event_id="e" * 64, seq=1000))

        monkeypatch.setattr(typed_writer, "append_typed", write)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("reader", ["record", "session"])
@pytest.mark.parametrize("cell_kind,mode,choice_reason", [
    ("ordinary", "fast", "fallback"), ("high_risk", "slow", "risk"), ("novel", "slow", "novelty"),
])
@pytest.mark.parametrize("fault,stage,ack,reason", [case for case in FALLBACKS if case.values[0] != "raises"])
def test_readable_prerequisite_failure_keeps_cold_rule(
        review, monkeypatch, door, reader, cell_kind, mode, choice_reason, fault, stage, ack, reason):
    # Applying the trained proof requirement to cold routing breaks the session-reader rows.
    host = review.host
    if reader == "session":
        monkeypatch.delattr(host.frame.boundary.record, "events")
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
    _prerequisite_fault(host, monkeypatch, fault, stage, ack)
    # With a record reader the policy write can be proven even when admission was absent.
    if reader == "record" and stage == "signal_calibration" and (fault == "unstored" or ack == "empty"):
        reason = "not_admitted"

    reply = review.invoke(door)
    scope, = review.observations
    route = reply["assessment"]["mode_route"]
    assert route == dict(router="cold_rule", mode=mode, reason=reason)
    selected, = [event for event in host.stored if event.kind == "mode_selected"]
    assert selected.data["mode"] == scope.mode == route["mode"] == mode
    assert selected.data["router_kind"] == "cold_rule" and selected.data["choice_reason"] == choice_reason
    assert "policy_sha256" not in selected.data
    assert scope.budget.ceilings == (FAST_REVIEW if mode == "fast" else SLOW_REVIEW)
    assert scope.mode_result.event_id == selected.event_id and scope.mode_result.seq == selected.data["seq"]
    competence, = [event for event in host.stored if event.kind == "competence_assessed"]
    invoked, = [event for event in host.stored if event.kind == "review_invoked"]
    assert selected.data["competence_event"] == competence.event_id
    assert invoked.data["mode_event"] == selected.event_id
    assert competence.data["seq"] < selected.data["seq"] < invoked.data["seq"]
    assert review_reply.compact(reply, "cold-completion", None)["assessment"]["mode_route"] == route


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("kind", ["signal_calibration", "routing_policy"])
def test_unreadable_store_after_prerequisite_fails_safe(review, monkeypatch, door, kind):
    # An independently readable session sink must not hide an existing record reader's failure.
    record = review.host.frame.boundary.record
    append = typed_writer.append_typed

    def unreadable(**kwargs):
        raise OSError("event store unavailable after prerequisite")

    def write(*args, **kwargs):
        result = append(*args, **kwargs)
        if args[3] == kind:
            monkeypatch.setattr(record, "events", unreadable)
        return result

    monkeypatch.setattr(typed_writer, "append_typed", write)
    reply = review.invoke(door)
    scope, = review.observations
    route = reply["assessment"]["mode_route"]
    assert route == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert scope.mode == route["mode"] == "slow" and scope.budget.ceilings == SLOW_REVIEW
    assert scope.mode_result is None and scope.invoked is None
    assert reply.get("warning_card")
    compact = review_reply.compact(reply, "unreadable-completion", None)
    assert compact["assessment"]["mode_route"] == route and compact.get("warning_card")


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("reader", ["record", "session"])
@pytest.mark.parametrize("fault", [
    "unreadable_before", "unreadable_after", "fabricated", "previous",
    "unreadable_fabricated", "unreadable_previous",
])
def test_unproven_cold_identity_changes_nothing(review, monkeypatch, door, reader, fault):
    # Trusting an ack alone, or recovering a missing before snapshot, breaks these controls.
    host = review.host
    host.path.write_bytes(b"null")
    if reader == "session":
        monkeypatch.delattr(host.frame.boundary.record, "events")
    reader_owner = host.frame.boundary.record if reader == "record" else host.frame
    reader_name = "events" if reader == "record" else "_events"
    original_reader = getattr(reader_owner, reader_name)
    old = None
    if fault in ("previous", "unreadable_previous"):
        assert review.invoke(door)["assessment"]["mode_route"]["mode"] == "fast"
        old, = [event for event in host.stored if event.kind == "mode_selected"]
    review.observations.clear()
    prior = {event.event_id for event in host.stored}
    append = typed_writer.append_typed

    def unreadable(**kwargs):
        raise OSError("cold event store unavailable")

    def write(*args, **kwargs):
        kind = args[3]
        if kind == "mode_selected" and fault in ("fabricated", "unreadable_fabricated"):
            return typed_writer.WriteResult("written", event_id="e" * 64, seq=1000)
        if kind == "mode_selected" and fault in ("previous", "unreadable_previous"):
            return typed_writer.WriteResult("duplicate", event_id=old.event_id, seq=old.data["seq"])
        result = append(*args, **kwargs)
        if kind == "competence_assessed" and fault.startswith("unreadable_") and fault != "unreadable_after":
            monkeypatch.setattr(reader_owner, reader_name, unreadable)
        elif kind == "mode_selected" and fault == "unreadable_before":
            monkeypatch.setattr(reader_owner, reader_name, original_reader)
        elif kind == "mode_selected" and fault == "unreadable_after":
            monkeypatch.setattr(reader_owner, reader_name, unreadable)
        return result

    monkeypatch.setattr(typed_writer, "append_typed", write)
    reply = review.invoke(door)
    scope, = review.observations
    route = reply["assessment"]["mode_route"]
    assert route == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert scope.mode == route["mode"] == "slow" and scope.budget.ceilings == SLOW_REVIEW
    assert scope.mode_result is None and scope.invoked is None
    added = [event for event in host.stored if event.event_id not in prior]
    assert not [event for event in added if event.kind == "review_invoked"]
    if fault in ("fabricated", "previous", "unreadable_fabricated", "unreadable_previous"):
        assert not [event for event in added if event.kind == "mode_selected"]
    assert reply.get("warning_card")
    assert review_reply.compact(reply, "identity-completion", None)["assessment"]["mode_route"] == route
