# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""MCP regressions for finite deadlines and stored policy/calibration identities.

Persistence and evaluation are scripted; calibration loading, routing, scopes,
allowances, full replies and compaction are production code. No durability claim.
"""
from dataclasses import replace
import hashlib
import json
import math
from types import SimpleNamespace

import pytest

from g6.harness import control, patch_review, session_frame, signal_admission, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests.harness.test_w2b_p2_repair2 import evaluate, mounted  # noqa: F401


@pytest.fixture
def rig(mounted, monkeypatch):
    original = typed_writer.append_typed
    observed = []

    def append(*args, **kwargs):
        result = original(*args, **kwargs)
        if kwargs.get("invocation_id") is not None:
            mounted.stored[-1].data["invocation_id"] = kwargs["invocation_id"]
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    def evaluated(root, **kwargs):
        observed.append(session_frame._REVIEW.get())
        return evaluate(root, **kwargs)

    monkeypatch.setattr(patch_review, "review_patch", evaluated)

    def mount(candidate=control.CANDIDATE):
        expected = signal_admission.Expected("mode_policy", "1" * 64, candidate, "codex",
                                             mounted.digest, "d" * 64)
        row = dict(vars(expected), n_correct=200, false_declines=0, observed_rate=0.,
                   wilson_upper=signal_admission._wilson_upper(0, 200))
        path = mounted.root / "calibration.json"
        path.write_text(json.dumps(dict(version=1, classes=[row])), encoding="utf-8")
        admission = signal_admission.load(path, expected=expected)
        assert admission.admitted
        monkeypatch.setattr(control, "admission", lambda signal: admission if signal == "mode_policy" else None)
        return admission

    def invoke(bound=False, frame=None):
        active = frame or mounted.frame
        with session_frame.use(active):
            if bound:
                with control.reviewing("stop", mounted.root, "HEAD", "Review routing"):
                    reply = review_reply.review(mounted.root, base="HEAD", task="Review routing", requirements=[])
            else:
                reply = review_reply.review(mounted.root, base="HEAD", task="Review routing", requirements=[])
        compact = review_reply.compact(reply, "followup-repair1", None)
        assert compact["assessment"]["mode_route"] == reply["assessment"]["mode_route"]
        for key in ("completion_state", "warning_card", "evidence", "request_id", "run_id"):
            assert compact.get(key) == reply.get(key)
        return reply["assessment"]["mode_route"]

    mount()
    return SimpleNamespace(host=mounted, append=append, mount=mount, invoke=invoke, observed=observed)


def assert_cold(rig, bound, reason):
    assert rig.invoke(bound) == dict(router="cold_rule", mode="fast", reason=reason)
    assert rig.observed[-1].budget.ceilings == FAST_REVIEW
    selected = [e for e in rig.host.stored if e.kind == "mode_selected"][-1]
    assert selected.data["router_kind"] == "cold_rule"
    assert "policy_sha256" not in selected.data
    invoked = [e for e in rig.host.stored if e.kind == "review_invoked"][-1]
    assert invoked.data["mode_event"] == selected.event_id
    assert selected.data["seq"] < invoked.data["seq"]


@pytest.mark.parametrize("bound", [False, True], ids=["mcp", "bound_mcp"])
@pytest.mark.parametrize("stage", [1, 2, 3], ids=["read", "decode", "validation"])
@pytest.mark.parametrize("end", [11., math.nextafter(11., math.inf), 12.], ids=["exact", "ulp", "late"])
def test_finite_read_deadline(rig, monkeypatch, bound, stage, end):
    ticks = [10., 10.25, 10.5, 10.75]
    ticks[stage:] = [end] * (4 - stage)
    clock = iter(ticks)
    original = trained_route.read
    monkeypatch.setattr(trained_route, "read", lambda path: original(path, clock=lambda: next(clock)))
    assert_cold(rig, bound, "deadline")
    assert not [e for e in rig.host.stored if e.kind in ("signal_calibration", "routing_policy")]


@pytest.mark.parametrize("bound", [False, True], ids=["mcp", "bound_mcp"])
@pytest.mark.parametrize("fault", ["none", "dict", "status_only", "empty", "duplicate_without_id",
                                  "bad_id", "bad_seq", "bool_seq", "not_stored", "raises"])
def test_nonrecord_policy_ack(rig, monkeypatch, bound, fault):
    def append(*args, **kwargs):
        if args[3] != "routing_policy":
            return rig.append(*args, **kwargs)
        if fault == "raises":
            raise OSError("scripted policy write failure")
        return {
            "none": None, "dict": dict(status="written"), "status_only": SimpleNamespace(status="written"),
            "empty": typed_writer.WriteResult("written"),
            "duplicate_without_id": typed_writer.WriteResult("duplicate", seq=0),
            "bad_id": typed_writer.WriteResult("written", event_id="bad", seq=0),
            "bad_seq": typed_writer.WriteResult("written", event_id="a" * 64, seq=-1),
            "bool_seq": typed_writer.WriteResult("written", event_id="a" * 64, seq=True),
            "not_stored": typed_writer.WriteResult("written", event_id="a" * 64, seq=999),
        }[fault]

    monkeypatch.setattr(typed_writer, "append_typed", append)
    assert_cold(rig, bound, "not_recorded")


@pytest.mark.parametrize("bound", [False, True], ids=["mcp", "bound_mcp"])
@pytest.mark.parametrize("fault", ["schema", "payload", "session", "task", "run", "phase", "invocation", "seq",
                                  "duplicate_identity"])
def test_policy_ack_must_name_this_reviews_valid_record(rig, monkeypatch, bound, fault):
    def append(*args, **kwargs):
        result = rig.append(*args, **kwargs)
        if args[3] == "routing_policy":
            event = rig.host.stored[-1]
            if fault == "schema":
                event.data["status"] = "invented"
            elif fault == "payload":
                event.data["policy_sha256"] = "9" * 64
            elif fault in ("session", "phase", "invocation"):
                event.data[{"session": "session_id", "phase": "phase", "invocation": "invocation_id"}[fault]] = (
                    "unknown" if fault == "phase" else "9" * 64)
            elif fault in ("task", "run"):
                setattr(event, fault, "9" * (32 if fault == "run" else 64))
            elif fault == "seq":
                return replace(result, seq=result.seq + 1)
            else:
                rig.host.stored.append(SimpleNamespace(**vars(event)))
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    assert_cold(rig, bound, "not_recorded")


@pytest.mark.parametrize("bound", [False, True], ids=["mcp", "bound_mcp"])
@pytest.mark.parametrize("other_session", [False, True], ids=["previous_review", "other_session"])
def test_old_real_policy_record_cannot_authorize_this_review(rig, monkeypatch, bound, other_session):
    assert rig.invoke(bound)["router"] == "trained"
    old = next(e for e in rig.host.stored if e.kind == "routing_policy")
    frame = rig.host.frame
    if other_session:
        boundary = replace(frame.boundary, session_id=hashlib.sha256(b"another session").hexdigest())
        frame = session_frame.Frame(boundary, rig.host.root, "Review routing", client="codex")
        monkeypatch.setattr(frame, "_events", lambda: [e for e in rig.host.stored
                                                      if e.data["session_id"] == boundary.session_id])

    def append(*args, **kwargs):
        if args[3] == "routing_policy":
            return typed_writer.WriteResult("duplicate", event_id=old.event_id, seq=old.data["seq"])
        return rig.append(*args, **kwargs)

    monkeypatch.setattr(typed_writer, "append_typed", append)
    assert rig.invoke(bound, frame) == dict(router="cold_rule", mode="fast", reason="not_recorded")


@pytest.mark.parametrize("bound", [False, True], ids=["mcp", "bound_mcp"])
def test_another_candidates_real_calibration_is_not_recorded(rig, bound):
    rig.mount("7" * 64)
    assert_cold(rig, bound, "not_recorded")


@pytest.mark.parametrize("bound", [False, True], ids=["mcp", "bound_mcp"])
@pytest.mark.parametrize("key", ["candidate_sha256", "policy_sha256"])
@pytest.mark.parametrize("fault", ["missing", "mismatch"])
def test_calibration_binding_must_be_read_from_store(rig, monkeypatch, bound, key, fault):
    def append(*args, **kwargs):
        result = rig.append(*args, **kwargs)
        if args[3] == "signal_calibration":
            data = rig.host.stored[-1].data
            if fault == "missing":
                del data[key]
            else:
                data[key] = "7" * 64
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    assert_cold(rig, bound, "not_recorded")


@pytest.mark.parametrize("bound", [False, True], ids=["mcp", "bound_mcp"])
@pytest.mark.parametrize("mode", ["fast", "slow"])
@pytest.mark.parametrize("status", ["written", "duplicate"])
def test_real_current_session_and_candidate_record_trains(rig, monkeypatch, bound, mode, status):
    policy = json.loads(rig.host.path.read_bytes())
    policy["cells"][0]["variants"][0]["mode"] = mode
    raw = json.dumps(policy).encode()
    rig.host.path.write_bytes(raw)
    rig.host.digest = hashlib.sha256(raw).hexdigest()
    rig.mount()

    def append(*args, **kwargs):
        return replace(rig.append(*args, **kwargs), status=status)

    monkeypatch.setattr(typed_writer, "append_typed", append)
    assert rig.invoke(bound) == dict(router="trained", mode=mode, reason="measured_cost",
                                    policy_sha256=rig.host.digest)
    assert rig.observed[-1].budget.ceilings == (FAST_REVIEW if mode == "fast" else SLOW_REVIEW)
    calibration, policy, selected, invoked = [next(e for e in rig.host.stored if e.kind == kind) for kind in (
        "signal_calibration", "routing_policy", "mode_selected", "review_invoked")]
    assert calibration.data["candidate_sha256"] == control.CANDIDATE
    assert calibration.data["policy_sha256"] == policy.data["policy_sha256"] == rig.host.digest
    assert calibration.data["seq"] < policy.data["seq"] < selected.data["seq"] < invoked.data["seq"]
