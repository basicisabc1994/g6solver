# SPDX-License-Identifier: Apache-2.0
"""MCP route visibility, malformed-clock/write fallbacks and the closed reply schema.

Only evaluation and persistence are scripted; routing, Frame, _reply and MCP compaction are real.
The memory sink establishes record ordering, not disk durability.
"""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import time
from types import SimpleNamespace

import pytest

from g6.harness import control, control_data, patch_review, session_frame, signal_admission, trained_route
from g6.harness.shared_budget import SLOW_REVIEW
from g6.harness.workflow import typed_schema, typed_writer
from g6.harness.workflow_boundary import EventBoundary
from g6.mcp import review_reply

CELL = dict(language="python", ast_kind="function", test_loading="unknown", risk="medium", oracle_mask=0)
H = "b" * 64
REASONS = {"measured_cost", "off", "missing", "unreadable", "invalid", "deadline", "not_admitted", "stale",
           "novel_cell", "not_in_policy", "no_eligible_variant", "not_recorded"}


def evaluate(root, **kwargs):
    active = session_frame._REVIEW.get()
    assert active is not None and active._depth > 0
    change = SimpleNamespace(repo=Path(root), base_commit="c" * 40, files=["app.py"])
    return patch_review._reply(change, [], [], [], [], [], [], {}, {}, [], H, "", {}, time.monotonic(),
                               task="Review routing", config={"propose": False})


@pytest.fixture
def mounted(monkeypatch, tmp_path):
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    for name in ("G6_LEARNED_ROUTER", "G6_MODE_ROUTER", "G6_METACOGNITION"):
        monkeypatch.delenv(name, raising=False)
    cell = control_data.feature_cell(**CELL)
    registry = dict(version=1, schema_sha256=cell[1], cells=[dict(
        scope_id=cell[0], schema_sha256=cell[1], n=20, correct=18)])
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: registry)
    inputs = []

    def cell_inputs(root, base, task):
        inputs.append((Path(root), base, task))
        return dict(CELL)

    monkeypatch.setattr(control, "cell_inputs", cell_inputs)
    from g6.harness import completion_loop
    monkeypatch.setattr(completion_loop, "_patch_now", lambda *args: H)
    policy = dict(version=1, objective="cost_subject_to_catch_and_acceptance", schema_sha256=cell[1],
                  candidate_sha256=control.CANDIDATE, family="codex", dataset_sha256="d" * 64,
                  policy_version=3, trials=40, cells=[dict(scope_id=cell[0], variants=[dict(
                      variant_sha256="a" * 64, mode="slow", eligible=True, cost=1.0)])])
    raw = json.dumps(policy).encode()
    path = tmp_path / "policy.json"
    path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    admission = signal_admission.Admission(True, "pass", signal="mode_policy", class_id="1" * 64,
        candidate_sha256=control.CANDIDATE, family="codex", policy_sha256=digest, dataset_sha256="d" * 64,
        calibration_sha256="4" * 64, n_correct=200)
    monkeypatch.setattr(control, "admission", lambda signal: admission if signal == "mode_policy" else None)
    monkeypatch.setattr(trained_route, "source", lambda: path)
    stored = []

    def append(record, task, run, kind, *, data, session_id, phase, **kwargs):
        payload = dict(data, w_version=1, session_id=session_id, phase=phase, seq=len(stored))
        assert not typed_schema.validate(kind, payload)
        ident = hashlib.sha256(str(len(stored)).encode()).hexdigest()
        stored.append(SimpleNamespace(kind=kind, data=payload, event_id=ident, task=task, run=run))
        return typed_writer.WriteResult("written", event_id=ident, seq=len(stored) - 1)

    monkeypatch.setattr(typed_writer, "append_typed", append)
    record = SimpleNamespace(project=H, events=lambda **kwargs: list(stored))
    boundary = EventBoundary(record, H, "c" * 32, H, "repair")
    frame = session_frame.Frame(boundary, tmp_path, "Review routing", client="codex")
    monkeypatch.setattr(frame, "_events", lambda: list(stored))

    @contextmanager
    def opened():
        with session_frame.use(frame), control.reviewing("stop", tmp_path, "HEAD", "Review routing") as scope:
            assert scope is not None
            yield scope, evaluate(tmp_path)

    return SimpleNamespace(frame=frame, root=tmp_path, path=path, digest=digest, opened=opened,
                           stored=stored, inputs=inputs)


def test_mcp_entry_uses_measured_cell_and_mounted_policy(mounted, monkeypatch):
    monkeypatch.setattr(patch_review, "review_patch", evaluate)
    with session_frame.use(mounted.frame):
        reply = review_reply.review(mounted.root, base="review-base", task="Review routing", requirements=[])
    assert reply["assessment"].get("mode_route") == dict(
        router="trained", mode="slow", reason="measured_cost", policy_sha256=mounted.digest)
    assert mounted.inputs == [(mounted.root, "review-base", "Review routing")]
    calibration, = [e for e in mounted.stored if e.kind == "signal_calibration"]
    policy, = [e for e in mounted.stored if e.kind == "routing_policy"]
    mode, = [e for e in mounted.stored if e.kind == "mode_selected"]
    invoked, = [e for e in mounted.stored if e.kind == "review_invoked"]
    assert calibration.data["seq"] < policy.data["seq"] < mode.data["seq"] < invoked.data["seq"]
    assert invoked.data["mode_event"] == mode.event_id


@pytest.mark.parametrize("policy", [True, False], ids=["mounted", "unmounted"])
def test_default_mcp_reply_keeps_route_only_when_mounted(mounted, monkeypatch, policy):
    if not policy:
        monkeypatch.setattr(trained_route, "source", lambda: None)
    with mounted.opened() as (_, reply):
        compact = review_reply.compact(reply, "repair2-job", None)
    if policy:
        assert compact["assessment"].get("mode_route") == dict(
            router="trained", mode="slow", reason="measured_cost", policy_sha256=mounted.digest)
    else:
        assert "mode_route" not in reply["assessment"]
        assert "mode_route" not in compact["assessment"]


def test_unmounted_default_reply_is_byte_identical():
    # Captured from HEAD 34a30619 before implementation; exact JSON bytes and field order.
    before = r'''{"assessment": {"report": "Report", "outcome": "insufficient_evidence", "reasons": [], "next_actions": [], "unknowns": []}, "merge": {"status": "requires_separate_approval"}, "job_id": "repair2-job", "full_assessment": {"file": null, "detail": "metaharness_job(job_id=\"repair2-job\", detail=\"full\")", "holds": "every field of the review: each requirement's status, assessment.completion (what was demonstrated, what is not established, each reproduction with its text, preservation, open questions, every activity), the scope with every check run, the gate, the grounding and all the evidence", "note": "This is the compact reply: show assessment.report as it is. G6 could not save the full assessment to a file, and this server keeps it only until it restarts; metaharness_job(job_id=\"repair2-job\", detail=\"full\") returns it.", "shortened": []}, "ok": true, "warning_card": null, "evidence": []}'''
    reply = dict(ok=True, assessment=dict(report="Report", outcome="insufficient_evidence"),
                 merge=dict(status="requires_separate_approval"))
    assert json.dumps(review_reply.compact(reply, "repair2-job", None), ensure_ascii=False).encode() == before.encode()


@pytest.mark.parametrize("ticks", [
    (10., 9., 9., 9.), (10., float("nan"), 10., 10.),
    (10., float("inf"), 10., 10.), (10., float("-inf"), 10., 10.),
    (10., 10.5, 10.25, 10.75), (float("nan"), 10., 10., 10.),
    (float("inf"), 10., 10., 10.), (float("-inf"), 10., 10., 10.),
    (10., 10.25, 10.5, 10.4),
], ids=["backward", "nan", "positive_infinity", "negative_infinity", "decreasing",
        "start_nan", "start_positive_infinity", "start_negative_infinity", "decreasing_at_validation"])
def test_bad_clock_uses_slow_default_with_deadline(mounted, monkeypatch, ticks):
    read = trained_route.read
    clock = iter(ticks)
    monkeypatch.setattr(trained_route, "read", lambda path: read(path, clock=lambda: next(clock)))
    with mounted.opened() as (scope, reply):
        # ruling 2026-12-09e: default route = cold rule
        assert scope.mode == "fast"
        # ruling 2026-12-09e: default route = cold rule
        assert scope.budget.ceilings == session_frame.FAST_REVIEW and scope.budget.ceilings != SLOW_REVIEW
        # ruling 2026-12-09e: default route = cold rule
        assert reply["assessment"].get("mode_route") == dict(router="cold_rule", mode="fast",
            reason="deadline" if all(float("-inf") < tick < float("inf") for tick in ticks) else "unreadable")
    assert not [e for e in mounted.stored if e.kind in ("signal_calibration", "routing_policy")]
    mode, = [e for e in mounted.stored if e.kind == "mode_selected"]
    # ruling 2026-12-09e: default route = cold rule
    assert mode.data["mode"] == "fast" and mode.data["router_kind"] == "cold_rule"


def test_none_policy_acknowledgement_uses_slow_default_with_not_recorded(mounted, monkeypatch):
    append = typed_writer.append_typed

    def write(*args, **kwargs):
        return None if args[3] == "routing_policy" else append(*args, **kwargs)

    monkeypatch.setattr(typed_writer, "append_typed", write)
    with mounted.opened() as (scope, reply):
        # ruling 2026-12-09e: default route = cold rule
        assert scope.mode == "fast" and scope.budget.ceilings == session_frame.FAST_REVIEW
        # ruling 2026-12-09e: default route = cold rule
        assert reply["assessment"].get("mode_route") == dict(
            router="cold_rule", mode="fast", reason="not_recorded")
    mode, = [e for e in mounted.stored if e.kind == "mode_selected"]
    # ruling 2026-12-09e: default route = cold rule
    assert mode.data["mode"] == "fast" and mode.data["router_kind"] == "cold_rule"


def test_mode_route_schema_closes_reasons_and_shape():
    route = dict(router="cold_rule", mode="slow", reason="deadline")
    assert typed_schema.validate_mode_route(route) == ()
    for reason in REASONS:
        assert typed_schema.validate_mode_route(dict(route, reason=reason)) == ()
    assert set(typed_schema.MODE_ROUTE["reason"][2:-1].split(",")) == REASONS
    for invalid in (dict(route, reason="unknown_reason"), dict(route, router="other"), dict(route, mode="other"),
                    dict(route, policy_sha256="bad"), dict(route, extra=True), {"router": "cold_rule"}):
        assert typed_schema.validate_mode_route(invalid)
    assert typed_schema.validate_mode_route(dict(route, policy_sha256=H)) == ()


def test_invalid_route_is_not_set(mounted, monkeypatch):
    monkeypatch.setattr(typed_schema, "validate_mode_route", lambda route: ("field_type",))
    with mounted.opened() as (scope, reply):
        assert scope.mode == "slow"
        assert "mode_route" not in reply["assessment"]
