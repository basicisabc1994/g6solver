# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Whole-review decision windows through the Python and MCP review doors."""
from contextlib import nullcontext

import pytest

from g6.harness import control, patch_review, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests._review_w2bp2r2.test_adversarial import evaluate, rig as legacy_rig  # noqa: F401
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND  # noqa: F401


@pytest.fixture(autouse=True)
def isolated_homes(tmp_path, monkeypatch):
    for name in ("G6_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        home = tmp_path / name.lower()
        home.mkdir()
        monkeypatch.setenv(name, str(home))


def invoke(host, door, evaluator):
    if door == "python":
        with control.reviewing("stop", host.root, "HEAD", "Review routing"):
            return evaluator(host.root)
    return review_reply.review(host.root, base="HEAD", task="Review routing", requirements=[])


def assert_unknown(scope, reply):
    assert scope.mode == "slow" and scope.budget.ceilings == SLOW_REVIEW
    assert scope.mode_result is None and scope.invoked is None
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert "unproven mode acknowledgement was ignored" in str(reply.get("warning_card"))
    assert route(review_reply.compact(reply, "window", None)) == route(reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("trained", [False, True], ids=["cold", "trained"])
@pytest.mark.parametrize("link", ["same", "other", "missing"])
def test_legacy_fresh_decisions_require_own_competence(legacy_rig, monkeypatch, door, trained, link):
    host = legacy_rig
    if trained:
        host.mount()
    else:
        monkeypatch.setattr(trained_route, "source", lambda: None)
    observed = []

    def evaluated(root, **kwargs):
        observed.append(session_frame._REVIEW.get())
        return evaluate(root, **kwargs)

    def append(*args, **kwargs):
        result = host.append(*args, **kwargs)
        # Inject before the final writer's local freshness snapshot.
        if args[3] == "competence_assessed":
            data = dict(mode="slow", router_kind="cold_rule", risk="medium", novelty="seen",
                        competence_event=result.event_id if link == "same" else "f" * 64,
                        choice_reason="fallback")
            extra = host.append(*(*args[:3], "mode_selected"), **dict(kwargs, data=data))
            if link == "missing":
                event = next(e for e in host.stored if e.event_id == extra.event_id)
                event.data.pop("competence_event")
                event.data.pop("w_version")
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    monkeypatch.setattr(patch_review, "review_patch", evaluated)
    with session_frame.use(host.frame):
        reply = invoke(host, door, evaluated)
    scope, = observed
    assert all("invocation_id" not in event.data for event in host.stored)
    if link == "same":
        assert_unknown(scope, reply)
        assert not [e for e in host.stored if e.kind == "review_invoked"]
    else:
        assert scope.mode == ("slow" if trained else "fast")
        assert scope.mode_result is not None and scope.invoked is not None
        assert scope.budget.ceilings == (SLOW_REVIEW if trained else FAST_REVIEW)
        assert route(reply)["router"] == "trained" if trained else route(reply) is None
        assert "unproven mode acknowledgement was ignored" not in str(reply.get("warning_card"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("entry", [False, True], ids=["entryless", "entry"])
def test_nested_review_reuses_own_invocation(disk, door, entry):
    host, frame = disk.host, disk.frame
    with session_frame.use(frame), (
        frame.entry("tool_review_patch", "d" * 64, "e" * 64) if entry else nullcontext()
    ):
        with control.reviewing("stop", host.root, "HEAD", "Review routing") as outer:
            reply = invoke(host, door, host.evaluate)
            assert host.observations[-1] is outer
            assert outer._depth == 1 and outer.invoked is not None
            assert route(reply)["mode"] == outer.mode
    for kind in ("competence_assessed", "mode_selected", "review_invoked"):
        assert len([e for e in disk.events() if e.kind == kind]) == 1


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_sequential_reviews_under_one_entry_have_separate_windows(disk, door):
    host, frame = disk.host, disk.frame
    host.mount("fast")
    with session_frame.use(frame), frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        first = invoke(host, door, host.evaluate)
        prior = {e.event_id for e in disk.events()}
        second = invoke(host, door, host.evaluate)
    scopes = host.observations
    assert len(scopes) == 2 and scopes[0] is not scopes[1]
    assert route(first) == route(second)
    assert all(scope.mode == "fast" and scope.invoked is not None for scope in scopes)
    assert scopes[1].mode_result.event_id not in prior
    assert len([e for e in disk.events() if e.kind == "review_invoked"]) == 2


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_unreadable_opening_snapshot_cannot_authorize_route(disk, monkeypatch, door):
    disk.host.mount("fast")
    events = disk.held.events
    reads = []

    def opening_fails(**filters):
        reads.append(None)
        if len(reads) == 1:
            raise OSError("opening store unreadable")
        return events(**filters)

    monkeypatch.setattr(disk.held, "events", opening_fails)
    reply = disk.invoke(door)
    assert_unknown(disk.host.observations[-1], reply)
    assert not [e for e in disk.events() if e.kind == "review_invoked"]


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_late_ambiguity_discards_fast_meter_before_effective_slow_meter(disk, monkeypatch, door):
    disk.host.mount("fast")
    decisions, injected = [], []

    def append(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == "mode_selected":
            decisions.append((args, kwargs))
        if args[3] == "budget_snapshot" and not injected:
            mode_args, mode_kwargs = decisions[0]
            injected.append(REAL_APPEND(*mode_args, **mode_kwargs).event_id)
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    assert_unknown(scope, reply)
    events = disk.events()
    assert not [e for e in events if e.kind == "review_invoked"]
    snapshots = [e for e in events if e.kind == "budget_snapshot"]
    fast = [e for e in snapshots if e.data["max_requests"] == FAST_REVIEW.requests]
    slow = [e for e in snapshots if e.data["max_requests"] == SLOW_REVIEW.requests]
    assert fast and slow and len({e.data["meter_id"] for e in snapshots}) == 2
    labels = disk.held.annotations(scope.boundary.task)
    discarded = {e.data["target"] for e in labels if e.data.get("note") == "DISCARDED"}
    assert discarded == {e.event_id for e in fast}
    effective = [e for e in snapshots if e.event_id not in discarded]
    assert effective == slow
    assert {e.data["meter_id"] for e in effective} == {scope.budget.meter_id}
    assert all(e.data["requests"] == e.data["runs"] == 0 for e in snapshots)
    assert all((e.data["max_seconds"], e.data["max_requests"], e.data["max_runs"])
               == (SLOW_REVIEW.seconds, SLOW_REVIEW.requests, SLOW_REVIEW.runs) for e in effective)
