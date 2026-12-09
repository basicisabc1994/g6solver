# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Ruling 2026-12-09e: rejected clocks and policy acknowledgements keep the cold rule.

Exercise the real MCP entry, review scope, reply producer and default compaction.
The repair-2 fixture scripts evaluation and persistence, not route selection or budgets.
"""
import pytest

from g6.harness import patch_review, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests.harness.test_w2b_p2_repair2 import evaluate, mounted  # noqa: F401


def assert_cold_mcp(mounted, monkeypatch, reason):
    def evaluated(root, **kwargs):
        scope = session_frame._REVIEW.get()
        assert scope.mode == "fast"
        assert scope.budget.ceilings == FAST_REVIEW
        return evaluate(root, **kwargs)

    monkeypatch.setattr(patch_review, "review_patch", evaluated)
    with session_frame.use(mounted.frame):
        reply = review_reply.review(mounted.root, base="HEAD", task="Review routing", requirements=[])
    expected = dict(router="cold_rule", mode="fast", reason=reason)
    assert reply["assessment"]["mode_route"] == expected
    assert review_reply.compact(reply, "repair3-job", None)["assessment"]["mode_route"] == expected
    selected, = [e for e in mounted.stored if e.kind == "mode_selected"]
    assert selected.data["mode"] == "fast" and selected.data["router_kind"] == "cold_rule"
    assert selected.data["choice_reason"] == "fallback" and "policy_sha256" not in selected.data
    invoked, = [e for e in mounted.stored if e.kind == "review_invoked"]
    assert invoked.data["mode_event"] == selected.event_id
    assert selected.data["seq"] < invoked.data["seq"]


def script_clock(monkeypatch, ticks):
    read = trained_route.read
    clock = iter(ticks)
    monkeypatch.setattr(trained_route, "read", lambda path: read(path, clock=lambda: next(clock)))


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")], ids=["nan", "inf", "-inf"])
@pytest.mark.parametrize("stage", range(4), ids=["start", "read", "decode", "validation"])
def test_nonfinite_clock_keeps_cold_rule_with_unreadable(mounted, monkeypatch, bad, stage):
    ticks = [10., 10.25, 10.5, 10.75]
    ticks[stage] = bad
    script_clock(monkeypatch, ticks)
    assert_cold_mcp(mounted, monkeypatch, "unreadable")
    assert not [e for e in mounted.stored if e.kind in ("signal_calibration", "routing_policy")]


@pytest.mark.parametrize("ticks", [
    (10., 9., 9., 9.), (10., 10.5, 10.25, 10.75), (10., 10.25, 10.5, 10.4),
], ids=["before_start", "decreasing_at_decode", "decreasing_at_validation"])
def test_backward_clock_keeps_cold_rule_with_deadline(mounted, monkeypatch, ticks):
    script_clock(monkeypatch, ticks)
    assert_cold_mcp(mounted, monkeypatch, "deadline")
    assert not [e for e in mounted.stored if e.kind in ("signal_calibration", "routing_policy")]


def test_none_routing_policy_acknowledgement_keeps_cold_rule(mounted, monkeypatch):
    append = typed_writer.append_typed

    def write(*args, **kwargs):
        return None if args[3] == "routing_policy" else append(*args, **kwargs)

    monkeypatch.setattr(typed_writer, "append_typed", write)
    assert_cold_mcp(mounted, monkeypatch, "not_recorded")
    assert not [e for e in mounted.stored if e.kind == "routing_policy"]


@pytest.mark.parametrize("ticks,reason", [
    ((10., 15., 15., 15.), "deadline"),  # LEAD RULING 2026-12-09 (w2b-p2-fu r1): a finite read timeout is deadline
    ((10., 10.25, 15., 15.), "deadline"),
    ((10., 10.25, 10.5, 15.), "deadline"),
], ids=["read", "decode", "validation"])
def test_finite_late_clock_preserves_existing_cold_route(mounted, monkeypatch, ticks, reason):
    # The finite read timeout follows the restated test_w2b_part2 pin.
    script_clock(monkeypatch, ticks)
    assert_cold_mcp(mounted, monkeypatch, reason)
    assert not [e for e in mounted.stored if e.kind in ("signal_calibration", "routing_policy")]
