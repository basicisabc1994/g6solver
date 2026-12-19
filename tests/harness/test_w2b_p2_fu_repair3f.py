# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Step 4: unusable policies record and apply exactly the cold decision.

Policy reading, routing, acknowledgement read-back, review budgets, replies and
MCP compaction are production code. The inherited schema-checked memory sink
and scripted evaluation establish agreement and ordering, not disk durability.
"""
from pathlib import Path

import pytest

from g6.harness import control, control_data, patch_review, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests.harness.test_w2b_p2_repair2 import CELL, evaluate, mounted  # noqa: F401


FALLBACKS = [
    pytest.param("missing", None, "missing", id="missing"),
    pytest.param("wrong_type", None, "unreadable", id="wrong-type"),
    pytest.param("directory", None, "unreadable", id="directory"),
    pytest.param("open", None, "unreadable", id="unreadable-open"),
    pytest.param("read", None, "unreadable", id="unreadable-read"),
    pytest.param("close", None, "unreadable", id="unreadable-close"),
    pytest.param("oversized", None, "unreadable", id="oversized"),
    pytest.param("decode", None, "unreadable", id="undecodable"),
    pytest.param("invalid", None, "invalid", id="invalid"),
    pytest.param("validation", None, "unreadable", id="validation-error"),
    pytest.param("hash", (10., 10.25, 10.5), "unreadable", id="hash-before"),
    pytest.param("hash", (10., 10.25, 11.), "deadline", id="hash-deadline"),
    pytest.param("clock", (10., 11.), "deadline", id="deadline-read"),
    pytest.param("clock", (10., 10.25, 11.), "deadline", id="deadline-decode"),
    pytest.param("clock", (10., 10.25, 10.5, 11.), "deadline", id="deadline-validation"),
    pytest.param("decode", (10., 10.25, 11.), "deadline", id="decode-error-deadline"),
    pytest.param("validation", (10., 10.25, 10.5, 11.), "deadline", id="validation-error-deadline"),
    pytest.param("clock", (10., 9.), "deadline", id="backward-read"),
    pytest.param("clock", (10., 10.5, 10.25), "deadline", id="backward-decode"),
    pytest.param("clock", (10., 10.25, 10.5, 10.4), "deadline", id="backward-validation"),
]
for _stage in range(4):
    for _name, _bad in (("nan", float("nan")), ("inf", float("inf")), ("negative-inf", float("-inf"))):
        _ticks = [10., 10.25, 10.5, 10.75]
        _ticks[_stage] = _bad
        FALLBACKS.append(pytest.param("clock", _ticks, "unreadable", id=f"{_name}-stage{_stage}"))


def inject_fallback(mounted, monkeypatch, fault, ticks):
    if fault == "missing":
        mounted.path.unlink()
    elif fault == "wrong_type":
        monkeypatch.setattr(trained_route, "source", lambda: object())
    elif fault == "directory":
        monkeypatch.setattr(trained_route, "source", lambda: mounted.root)
    elif fault in ("open", "read", "close"):
        original_open = Path.open

        class Stream:
            def __init__(self, handle):
                self.handle = handle

            def __enter__(self):
                return self

            def read(self, *args):
                if fault == "read":
                    raise OSError("policy read failed")
                return self.handle.read(*args)

            def __exit__(self, *args):
                self.handle.close()
                if fault == "close":
                    raise OSError("policy close failed")

        def opened(path, *args, **kwargs):
            if path == mounted.path and args == ("rb",):
                if fault == "open":
                    raise OSError("policy cannot be opened")
                return Stream(original_open(path, *args, **kwargs))
            return original_open(path, *args, **kwargs)

        monkeypatch.setattr(Path, "open", opened)
    elif fault in ("oversized", "decode", "invalid"):
        mounted.path.write_bytes({"oversized": b" " * (trained_route.MAX_POLICY_BYTES + 1),
                                 "decode": b"\xff", "invalid": b"null"}[fault])
    elif fault in ("hash", "validation"):
        def failed(*args):
            raise MemoryError("policy operation unavailable")

        monkeypatch.setattr(trained_route, "sha256" if fault == "hash" else "valid", failed)
    if ticks is not None:
        read = trained_route.read
        clock = iter(ticks)
        monkeypatch.setattr(trained_route, "read", lambda path: read(path, clock=lambda: next(clock)))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("cell_kind,expected_mode,choice_reason", [
    ("ordinary", "fast", "fallback"), ("high_risk", "slow", "risk"), ("novel", "slow", "novelty"),
])
@pytest.mark.parametrize("fault,ticks,reason", FALLBACKS)
def test_unusable_policy_has_one_agreeing_cold_mode(
        mounted, monkeypatch, door, cell_kind, expected_mode, choice_reason, fault, ticks, reason):
    # LEAD NOTE 2026-12-10 (w2b-p2-fu step 4): an unusable policy falls back to exactly the cold rule (FAST for ordinary cells, SLOW for high-risk or novel).
    if cell_kind == "high_risk":
        inputs = dict(CELL, risk="high")
        cell = control_data.feature_cell(**inputs)
        registry = dict(version=1, schema_sha256=cell[1], cells=[dict(
            scope_id=cell[0], schema_sha256=cell[1], n=20, correct=18)])
        monkeypatch.setattr(control, "cell_inputs", lambda *args: dict(inputs))
        monkeypatch.setattr(control_data, "read_registry", lambda path=None: registry)
    elif cell_kind == "novel":
        monkeypatch.setattr(control_data, "read_registry", lambda path=None: dict(
            version=1, schema_sha256=control_data.SCHEMA_SHA256, cells=[]))
    inject_fallback(mounted, monkeypatch, fault, ticks)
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
    scope, = observed
    selected = [event for event in mounted.stored if event.kind == "mode_selected"]
    assert len(selected) == 1, f"expected one cold mode event, got {len(selected)}"
    event, = selected
    route = reply["assessment"]["mode_route"]
    assert route == dict(router="cold_rule", mode=expected_mode, reason=reason)
    assert route["mode"] == scope.mode == event.data["mode"] == expected_mode
    assert scope.budget.ceilings == (FAST_REVIEW if expected_mode == "fast" else SLOW_REVIEW)
    assert event.data["router_kind"] == "cold_rule"
    assert event.data["choice_reason"] == choice_reason
    assert "policy_sha256" not in event.data
    assert scope.mode_result.event_id == event.event_id
    invoked, = [event for event in mounted.stored if event.kind == "review_invoked"]
    assert invoked.data["mode_event"] == event.event_id == scope.mode_result.event_id
    assert event.data["seq"] < invoked.data["seq"]
    assert scope.invoked.event_id == invoked.event_id
    assert not [event for event in mounted.stored if event.kind in ("signal_calibration", "routing_policy")]
    assert review_reply.compact(reply, "correction-step4", None)["assessment"]["mode_route"] == route


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("ack", ["empty", "unbacked", "none"])
def test_hash_failure_with_unproven_mode_ack_stays_not_recorded(mounted, monkeypatch, door, ack):
    inject_fallback(mounted, monkeypatch, "hash", (10., 10.25, 10.5))
    append = typed_writer.append_typed

    def unproven(*args, **kwargs):
        if args[3] == "mode_selected":
            return {"empty": typed_writer.WriteResult("written"),
                    "unbacked": typed_writer.WriteResult("written", event_id="e" * 64, seq=1000),
                    "none": None}[ack]
        return append(*args, **kwargs)

    monkeypatch.setattr(typed_writer, "append_typed", unproven)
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
    scope, = observed
    route = reply["assessment"]["mode_route"]
    assert route == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert scope.mode == "slow" and scope.budget.ceilings == SLOW_REVIEW
    assert scope.mode_result is None and scope.invoked is None
    assert not [event for event in mounted.stored if event.kind in ("mode_selected", "review_invoked")]
    assert review_reply.compact(reply, "correction-step4", None)["assessment"]["mode_route"] == route
