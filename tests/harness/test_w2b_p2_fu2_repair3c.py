# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Each review owns its decision; only another decision in that invocation conflicts."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from types import SimpleNamespace
import threading

import pytest

from g6.harness import control, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401


@pytest.fixture(autouse=True)
def _isolated_homes(tmp_path, monkeypatch):
    for name in ("G6_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        home = tmp_path / name.lower()
        home.mkdir()
        monkeypatch.setenv(name, str(home))


def invoke(rig, door, entry):
    scope = rig.frame.entry("tool_review_patch", "d" * 64, "e" * 64) if entry else nullcontext()
    with session_frame.use(rig.frame), scope:
        if door == "python":
            with control.reviewing("stop", rig.root, "HEAD", "Review routing"):
                return rig.evaluate(rig.root)
        return review_reply.review(rig.root, base="HEAD", task="Review routing", requirements=[])


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("entry", [False, True], ids=["review-only", "entry"])
@pytest.mark.parametrize("interleaved", [False, True], ids=["sequential", "interleaved"])
def test_same_session_reviews_keep_their_own_trained_route_and_link(rig, monkeypatch, door, entry, interleaved):
    local = threading.local()
    policies = {}
    for mode in ("slow", "fast"):
        path = rig.root / (mode + ".json")
        digest, admission = rig.mount(mode, target=path)
        policies[mode] = path, digest, admission
    monkeypatch.setattr(trained_route, "source", lambda: policies[local.mode][0])
    monkeypatch.setattr(control, "admission", lambda signal: (
        policies[local.mode][2] if signal == "mode_policy" else None))
    if interleaved:
        rendezvous = threading.Barrier(2)
        original = rig.append

        def append(*args, **kwargs):
            result = original(*args, **kwargs)
            if args[3] in ("routing_policy", "mode_selected"):
                rendezvous.wait(timeout=10)
            return result

        monkeypatch.setattr(typed_writer, "append_typed", append)

    def review(mode):
        local.mode = mode
        return invoke(rig, door, entry)

    if interleaved:
        with ThreadPoolExecutor(max_workers=2) as pool:
            slow, fast = pool.submit(review, "slow"), pool.submit(review, "fast")
            replies = slow.result(timeout=20), fast.result(timeout=20)
    else:
        replies = review("slow"), review("fast")
    for reply, mode in zip(replies, ("slow", "fast")):
        assert route(reply) == dict(router="trained", mode=mode, reason="measured_cost",
                                   policy_sha256=policies[mode][1])
        assert route(review_reply.compact(reply, "repair3c", None)) == route(reply)
    assert len(rig.observations) == 2
    assert len({scope.boundary.invocation_id for scope in rig.observations}) == 2
    assert len({id(scope.budget) for scope in rig.observations}) == 2
    if entry:
        starts = [event for event in rig.stored if event.kind == "entry_started"]
        assert len(starts) == 2
        assert {event.data["invocation_id"] for event in starts} == {
            scope.boundary.invocation_id for scope in rig.observations}
    for scope in rig.observations:
        assert scope.boundary.invocation_id is not None
        selected, = [event for event in rig.stored if event.event_id == scope.mode_result.event_id]
        invoked, = [event for event in rig.stored if event.event_id == scope.invoked.event_id]
        assert selected.data["mode"] == scope.mode
        assert scope.budget.ceilings == (FAST_REVIEW if scope.mode == "fast" else SLOW_REVIEW)
        assert selected.run == invoked.run == scope.boundary.run
        assert selected.data["invocation_id"] == invoked.data["invocation_id"] == scope.boundary.invocation_id
        assert invoked.data["mode_event"] == selected.event_id
        assert selected.data["seq"] < invoked.data["seq"]
    assert session_frame._INVOCATION.get() is None and session_frame._REVIEW.get() is None
    assert trained_route.taken() is None


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("entry", [False, True], ids=["review-only", "entry"])
@pytest.mark.parametrize("trained", [False, True], ids=["cold", "trained"])
@pytest.mark.parametrize("link", ["same", "different", "missing"])
def test_second_fresh_decision_in_one_invocation_is_still_ambiguous(rig, monkeypatch, door, entry, trained, link):
    if trained:
        rig.mount("fast")
    else:
        rig.path.write_bytes(b"null")
    original = rig.append

    def append(*args, **kwargs):
        result = original(*args, **kwargs)
        if args[3] == "mode_selected":
            data = dict(kwargs["data"], mode="slow" if kwargs["data"]["mode"] == "fast" else "fast")
            if link == "different":
                data["competence_event"] = "f" * 64
            if link == "missing":
                event = next(event for event in rig.stored if event.event_id == result.event_id)
                payload = dict(event.data, mode=data["mode"], seq=event.data["seq"] + 1000)
                payload.pop("w_version")
                payload.pop("competence_event")
                rig.stored.append(SimpleNamespace(**dict(vars(event), event_id="f" * 64, data=payload)))
            else:
                assert original(*args, **dict(kwargs, data=data)).status == "written"
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    reply = invoke(rig, door, entry)
    decisions = [event for event in rig.stored if event.kind == "mode_selected"]
    assert len(decisions) == 2
    assert len({event.data.get("invocation_id") for event in decisions}) == 1
    if entry:
        started, = [event for event in rig.stored if event.kind == "entry_started"]
        assert decisions[0].data["invocation_id"] == started.data["invocation_id"]
    scope, = rig.observations
    assert scope.mode == "slow" and scope.budget.ceilings == SLOW_REVIEW
    assert scope.mode_result is None and scope.invoked is None
    assert not [event for event in rig.stored if event.kind == "review_invoked"]
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert "unproven mode acknowledgement was ignored" in str(reply.get("warning_card"))
    assert route(review_reply.compact(reply, "repair3c", None)) == route(reply)
