# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Legacy record matching and review-local ambiguity through Python and MCP."""
from concurrent.futures import ThreadPoolExecutor
import threading
from types import SimpleNamespace

import pytest

from g6.harness import control, patch_review, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests._review_w2bp2r2.test_adversarial import evaluate, rig as legacy_rig  # noqa: F401
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401


@pytest.fixture(autouse=True)
def _isolated_homes(tmp_path, monkeypatch):
    for name in ("G6_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        home = tmp_path / name.lower()
        home.mkdir()
        monkeypatch.setenv(name, str(home))


def invoke(host, door, evaluator):
    with session_frame.use(host.frame):
        if door == "python":
            with control.reviewing("stop", host.root, "HEAD", "Review routing"):
                return evaluator(host.root)
        return review_reply.review(host.root, base="HEAD", task="Review routing", requirements=[])


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("trained", [False, True], ids=["cold", "trained"])
def test_past_record_still_routes_a_later_entryless_review(legacy_rig, monkeypatch, door, trained):
    """The r2/r3 sink omits optional invocation attribution, including on later reviews."""
    host = legacy_rig
    policy_digest = host.mount() if trained else None
    if not trained:
        monkeypatch.setattr(trained_route, "source", lambda: None)
    observations = []

    def evaluated(root, **kwargs):
        observations.append(session_frame._REVIEW.get())
        return evaluate(root, **kwargs)

    monkeypatch.setattr(patch_review, "review_patch", evaluated)
    first = invoke(host, door, evaluated)
    prior = {event.event_id for event in host.stored}
    later = invoke(host, door, evaluated)
    expected_mode = "slow" if trained else "fast"
    expected_route = (dict(router="trained", mode="slow", reason="measured_cost",
                           policy_sha256=policy_digest) if trained else None)
    # A later review must still read these legacy records with the pre-correction attribution rules.
    assert observations[-1].mode == expected_mode
    assert route(later) == route(first) == expected_route
    assert route(review_reply.compact(later, "repair3c2", None)) == expected_route
    assert len(observations) == 2
    assert all("invocation_id" not in event.data for event in host.stored)
    added = [event for event in host.stored if event.event_id not in prior]
    selected, = [event for event in added if event.kind == "mode_selected"]
    invoked, = [event for event in added if event.kind == "review_invoked"]
    assert invoked.data["mode_event"] == selected.event_id == observations[-1].mode_result.event_id
    assert selected.data["seq"] < invoked.data["seq"]
    assert all(scope.budget.ceilings == (SLOW_REVIEW if trained else FAST_REVIEW) for scope in observations)
    assert "unproven mode acknowledgement was ignored" not in str(later.get("warning_card"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("trained", [False, True], ids=["cold", "trained"])
def test_concurrent_entryless_reviews_keep_their_route_and_link(rig, monkeypatch, door, trained):
    local = threading.local()
    policies = {}
    for mode in ("slow", "fast"):
        path = rig.root / (mode + ".json")
        digest, admission = rig.mount(mode, target=path)
        policies[mode] = path, digest, admission
    monkeypatch.setattr(trained_route, "source", lambda: policies[local.mode][0] if trained else None)
    monkeypatch.setattr(control, "admission", lambda signal: (
        policies[local.mode][2] if signal == "mode_policy" else None))
    if not trained:
        from g6.harness import control_data

        registry = rig.registry
        monkeypatch.setattr(control_data, "read_registry", lambda path=None: (
            registry if local.mode == "fast" else dict(registry, cells=[])))
    rendezvous = threading.Barrier(2)
    original = rig.append

    def append(*args, **kwargs):
        result = original(*args, **kwargs)
        if args[3] == "mode_selected":
            rendezvous.wait(timeout=10)
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)

    def review(mode):
        local.mode = mode
        return invoke(rig, door, rig.evaluate)

    with ThreadPoolExecutor(max_workers=2) as pool:
        slow, fast = pool.submit(review, "slow"), pool.submit(review, "fast")
        replies = slow.result(timeout=20), fast.result(timeout=20)
    for reply, mode in zip(replies, ("slow", "fast")):
        expected = (dict(router="trained", mode=mode, reason="measured_cost",
                         policy_sha256=policies[mode][1]) if trained else None)
        assert route(reply) == expected
        assert route(review_reply.compact(reply, "repair3c2", None)) == expected
    assert len(rig.observations) == 2
    assert {scope.mode for scope in rig.observations} == {"slow", "fast"}
    assert len({id(scope.budget) for scope in rig.observations}) == 2
    for scope in rig.observations:
        selected, = [event for event in rig.stored if event.event_id == scope.mode_result.event_id]
        invoked, = [event for event in rig.stored if event.event_id == scope.invoked.event_id]
        assert selected.data["mode"] == scope.mode
        assert scope.budget.ceilings == (FAST_REVIEW if scope.mode == "fast" else SLOW_REVIEW)
        assert invoked.data["mode_event"] == selected.event_id
        assert selected.data["seq"] < invoked.data["seq"]
        assert selected.data["invocation_id"] == invoked.data["invocation_id"] == scope.boundary.invocation_id
    assert session_frame._REVIEW.get() is None and session_frame._INVOCATION.get() is None
    assert trained_route.taken() is None


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("trained", [False, True], ids=["cold", "trained"])
@pytest.mark.parametrize("link", ["same", "different", "missing"])
def test_second_fresh_decision_within_entryless_review_is_ambiguous(rig, monkeypatch, door, trained, link):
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
    reply = invoke(rig, door, rig.evaluate)
    selected = [event for event in rig.stored if event.kind == "mode_selected"]
    assert len(selected) == 2
    assert len({event.data["invocation_id"] for event in selected}) == 1
    scope, = rig.observations
    assert scope.mode == "slow" and scope.budget.ceilings == SLOW_REVIEW
    assert scope.mode_result is None and scope.invoked is None
    assert not [event for event in rig.stored if event.kind == "review_invoked"]
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert "unproven mode acknowledgement was ignored" in str(reply.get("warning_card"))
    assert route(review_reply.compact(reply, "repair3c2", None)) == route(reply)
