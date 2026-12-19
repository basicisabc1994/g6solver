# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Cold fallback agreement when the store cannot prove a prerequisite.

The schema-checked memory sink acknowledges writes without a readable record,
as in the original regression fixtures. It establishes the single cold audit
event and applied allowance, not disk durability. Evaluation alone is scripted;
policy reads, routing, review scopes, reply construction and MCP compaction run
production code. A trained decision still requires full read-back proof.
"""
from pathlib import Path

import pytest

from g6.harness import control, patch_review, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests.harness.test_w2b_p2_repair2 import evaluate, mounted  # noqa: F401


FALLBACKS = [
    pytest.param("late", "decode", None, "deadline", id="late-decode"),
    pytest.param("late", "validation", None, "deadline", id="late-validation"),
    pytest.param("unreadable", "open", None, "unreadable", id="unreadable-open"),
    pytest.param("unreadable", "oversized", None, "unreadable", id="unreadable-oversized"),
]
for _kind in ("signal_calibration", "routing_policy"):
    for _status in ("missing", "off"):
        FALLBACKS.append(pytest.param("unstored", _kind, _status, "not_recorded",
                                     id=f"unstored-{_kind}-{_status}"))
    for _ack in ("empty", "unbacked"):
        FALLBACKS.append(pytest.param("unproven", _kind, _ack, "not_recorded",
                                     id=f"unproven-{_kind}-{_ack}"))
    FALLBACKS.append(pytest.param("raises", _kind, None, "not_recorded", id=f"readback-raises-{_kind}"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("fault,stage,ack,reason", FALLBACKS)
def test_cold_fallback_reply_allowance_and_single_mode_agree(mounted, monkeypatch, door, fault, stage, ack, reason):
    record = mounted.frame.boundary.record
    if fault != "raises":
        # The original regression's object record has no reader; the writer
        # still appends schema-valid events to the independent memory sink.
        monkeypatch.delattr(record, "events")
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
            mounted.path.write_bytes(b" " * (trained_route.MAX_POLICY_BYTES + 1))
        else:
            original_open = Path.open

            def unreadable(path, *args, **kwargs):
                if path == mounted.path and args == ("rb",):
                    raise OSError("policy cannot be opened")
                return original_open(path, *args, **kwargs)

            monkeypatch.setattr(Path, "open", unreadable)
    else:
        append = typed_writer.append_typed

        def failed_prerequisite(*args, **kwargs):
            if args[3] != stage:
                return append(*args, **kwargs)
            if fault == "unstored":
                return typed_writer.WriteResult(ack)
            if fault == "unproven":
                return (typed_writer.WriteResult("written") if ack == "empty" else
                        typed_writer.WriteResult("written", event_id="e" * 64, seq=1000))
            result = append(*args, **kwargs)

            def broken(**kwargs):
                raise OSError("prerequisite read-back failed")

            monkeypatch.setattr(record, "events", broken)
            return result

        monkeypatch.setattr(typed_writer, "append_typed", failed_prerequisite)

    observed = []

    def evaluated(root, **kwargs):
        observed.append(session_frame._REVIEW.get())
        return evaluate(root, **kwargs)

    monkeypatch.setattr(patch_review, "review_patch", evaluated)
    with session_frame.use(mounted.frame):
        if door == "python":
            with control.reviewing("stop", mounted.root, "HEAD", "Review routing"):
                reply = evaluated(mounted.root)
        else:
            reply = review_reply.review(mounted.root, base="HEAD", task="Review routing", requirements=[])
    route = reply["assessment"]["mode_route"]
    scope, = observed
    selected, = [event for event in mounted.stored if event.kind == "mode_selected"]
    allowance_mode = "fast" if scope.budget.ceilings == FAST_REVIEW else "slow"
    # LEAD NOTE 2026-12-10 (w2b-p2-fu2 r1 completion): an unreadable event store fails safe: slow, not_recorded, with a warning
    if fault == "raises":
        assert route == dict(router="cold_rule", mode="slow", reason="not_recorded")
        assert route["mode"] == scope.mode == allowance_mode == "slow"
        assert scope.budget.ceilings == SLOW_REVIEW
        assert reply.get("warning_card")
        assert review_reply.compact(reply, "correction-step3", None)["assessment"]["mode_route"] == route
        return
    assert route["mode"] == scope.mode == allowance_mode == selected.data["mode"] == "fast"
    assert route == dict(router="cold_rule", mode="fast", reason=reason)
    assert selected.data["router_kind"] == "cold_rule" and selected.data["choice_reason"] == "fallback"
    assert "policy_sha256" not in selected.data
    assert scope.mode_result.event_id == selected.event_id
    invoked, = [event for event in mounted.stored if event.kind == "review_invoked"]
    assert invoked.data["mode_event"] == selected.event_id
    assert selected.data["seq"] < invoked.data["seq"]
    assert review_reply.compact(reply, "correction-step3", None)["assessment"]["mode_route"] == route
