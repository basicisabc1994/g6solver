# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Correction step 2: cold decisions remain auditable through Python and MCP.

The existing memory sink scripts persistence and evaluation. Policy reads, mode
selection, acknowledgement validation, review scopes, replies and compaction run
production code; these checks establish ordering and identity, not durability.
"""
from pathlib import Path

import pytest

from g6.harness import control, patch_review, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests.harness.test_w2b_p2_repair2 import evaluate, mounted  # noqa: F401


@pytest.fixture
def invoke(mounted, monkeypatch):
    observed = []

    def evaluated(root, **kwargs):
        observed.append(session_frame._REVIEW.get())
        return evaluate(root, **kwargs)

    monkeypatch.setattr(patch_review, "review_patch", evaluated)

    def call(door):
        with session_frame.use(mounted.frame):
            if door == "python":
                with control.reviewing("stop", mounted.root, "HEAD", "Review routing"):
                    reply = evaluated(mounted.root)
            else:
                reply = review_reply.review(mounted.root, base="HEAD", task="Review routing", requirements=[])
        route = reply["assessment"]["mode_route"]
        assert review_reply.compact(reply, "correction-step2", None)["assessment"]["mode_route"] == route
        return route, observed[-1]

    return call


def script_clock(monkeypatch, ticks):
    read = trained_route.read
    clock = iter(ticks)
    monkeypatch.setattr(trained_route, "read", lambda path: read(path, clock=lambda: next(clock)))


FALLBACKS = [
    pytest.param("unreadable", None, "unreadable", id="unreadable"),
    pytest.param("oversized", None, "unreadable", id="oversized"),
    pytest.param("decode", None, "unreadable", id="decode"),
    pytest.param("validation", None, "invalid", id="validation"),
    pytest.param("clock", (10., 11.), "deadline", id="deadline-read"),
    pytest.param("clock", (10., 10.25, 11.), "deadline", id="deadline-decode"),
    pytest.param("clock", (10., 10.25, 10.5, 11.), "deadline", id="deadline-validation"),
]
for _stage in range(4):
    for _name, _bad in (("nan", float("nan")), ("inf", float("inf")), ("negative-inf", float("-inf"))):
        _ticks = [10., 10.25, 10.5, 10.75]
        _ticks[_stage] = _bad
        FALLBACKS.append(pytest.param("clock", _ticks, "unreadable", id=f"{_name}-stage{_stage}"))
FALLBACKS.extend([
    pytest.param("clock", (10., 9.), "deadline", id="backward-read"),
    pytest.param("clock", (10., 10.5, 10.25), "deadline", id="backward-decode"),
    pytest.param("clock", (10., 10.25, 10.5, 10.4), "deadline", id="backward-validation"),
])


def inject_fallback(mounted, monkeypatch, fault, ticks):
    if fault == "unreadable":
        original_open = Path.open

        def unreadable(path, *args, **kwargs):
            if path == mounted.path and args == ("rb",):
                raise OSError("policy cannot be opened")
            return original_open(path, *args, **kwargs)

        monkeypatch.setattr(Path, "open", unreadable)
    elif fault == "oversized":
        mounted.path.write_bytes(b" " * (trained_route.MAX_POLICY_BYTES + 1))
    elif fault == "decode":
        mounted.path.write_bytes(b"\xff")
    elif fault == "validation":
        mounted.path.write_bytes(b"{}")
    if ticks is not None:
        script_clock(monkeypatch, ticks)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("fault,ticks,reason", FALLBACKS)
def test_cold_fallback_records_one_mode_before_review(mounted, monkeypatch, invoke, door, fault, ticks, reason):
    inject_fallback(mounted, monkeypatch, fault, ticks)
    route, scope = invoke(door)
    selected, = [e for e in mounted.stored if e.kind == "mode_selected"]
    assert selected.data["router_kind"] == "cold_rule"
    assert selected.data["mode"] == "fast"
    assert selected.data["choice_reason"] == "fallback"
    assert "policy_sha256" not in selected.data
    invoked, = [e for e in mounted.stored if e.kind == "review_invoked"]
    assert selected.data["seq"] < invoked.data["seq"]
    assert invoked.data["mode_event"] == selected.event_id == scope.mode_result.event_id
    assert scope.invoked.event_id == invoked.event_id
    assert route == dict(router="cold_rule", mode="fast", reason=reason)
    assert scope.mode == "fast" and scope.budget.ceilings == FAST_REVIEW
    assert not [e for e in mounted.stored if e.kind in ("signal_calibration", "routing_policy")]


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("exception", [OSError, MemoryError, RuntimeError])
@pytest.mark.parametrize("end,reason", [(10.5, "unreadable"), (11., "deadline")], ids=["before", "exact"])
def test_hash_failure_keeps_code_without_mode_record(mounted, monkeypatch, invoke, door, exception, end, reason):
    ticks = [10.]
    read = trained_route.read
    reads = []

    def reading(path):
        result = read(path, clock=lambda: ticks[0])
        reads.append(result)
        return result

    def failed_hash(raw):
        ticks[0] = end
        raise exception("policy hashing failed")

    monkeypatch.setattr(trained_route, "read", reading)
    monkeypatch.setattr(trained_route, "sha256", failed_hash)
    route, scope = invoke(door)
    assert reads == [(None, None, reason)]
    assert route == dict(router="cold_rule", mode="fast", reason=reason)
    assert scope.mode == "fast" and scope.budget.ceilings == FAST_REVIEW
    # LEAD NOTE 2026-12-10 (w2b-p2-fu step 4): a policy-hash failure records exactly one cold mode ack.
    selected, = [e for e in mounted.stored if e.kind == "mode_selected"]
    assert selected.data["router_kind"] == "cold_rule" and selected.data["mode"] == "fast"
    assert "policy_sha256" not in selected.data
    invoked, = [e for e in mounted.stored if e.kind == "review_invoked"]
    assert scope.mode_result.event_id == selected.event_id == invoked.data["mode_event"]
    assert scope.invoked.event_id == invoked.event_id
    assert not [e for e in mounted.stored if e.kind in ("signal_calibration", "routing_policy")]


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("fallback", [False, True], ids=["trained", "cold"])
@pytest.mark.parametrize("ack", ["empty", "unbacked", "none"])
def test_unproven_ack_records_no_mode_or_invocation(mounted, monkeypatch, invoke, door, fallback, ack):
    if fallback:
        inject_fallback(mounted, monkeypatch, "oversized", None)
    append = typed_writer.append_typed
    attempts = []

    def unproven(*args, **kwargs):
        if args[3] == "mode_selected":
            attempts.append(args[3])
            return {"empty": typed_writer.WriteResult("written"),
                    "unbacked": typed_writer.WriteResult("written", event_id="e" * 64, seq=1000),
                    "none": None}[ack]
        return append(*args, **kwargs)

    monkeypatch.setattr(typed_writer, "append_typed", unproven)
    route, scope = invoke(door)
    assert attempts == ["mode_selected"]
    assert route == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert scope.mode == "slow" and scope.budget.ceilings == SLOW_REVIEW
    assert scope.mode_result is None and scope.invoked is None
    assert not [e for e in mounted.stored if e.kind in ("mode_selected", "review_invoked")]
