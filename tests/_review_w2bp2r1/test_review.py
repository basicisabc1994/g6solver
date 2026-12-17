"""Adversarial W2b part 2 checks; production and shared fixtures come from the selected archive."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from g6.harness import control, control_data, session_frame, signal_admission
from tests.harness.test_control_data import scope_table
from tests.harness.test_control_review import ARTIFACT, CELL, TASK, events, of, rig  # noqa: F401

try:
    from g6.harness import trained_route
except ImportError:
    trained_route = None

trained_only = pytest.mark.skipif(trained_route is None, reason="trained route does not exist at this revision")
D = "d" * 64


def policy(mode="slow", **changes):
    found = dict(version=1, objective="cost_subject_to_catch_and_acceptance",
                 schema_sha256=control_data.SCHEMA_SHA256, candidate_sha256=control.CANDIDATE, family="codex",
                 dataset_sha256=D, policy_version=3, trials=40,
                 cells=[dict(scope_id=control_data.feature_cell(**CELL)[0], variants=[dict(
                     variant_sha256="a" * 64, mode=mode, eligible=True, cost=1.0)])])
    found.update(changes)
    return found


@pytest.fixture
def mounted(rig, monkeypatch, tmp_path):
    monkeypatch.delenv("G6_LEARNED_ROUTER", raising=False)
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: scope_table(control_data.feature_cell(**CELL)))

    def mount(found=None, *, raw=None, admission_changes=None, rejected=False):
        data = raw if raw is not None else json.dumps(policy() if found is None else found).encode()
        path = tmp_path / "policy.json"
        path.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        expected = signal_admission.Expected("mode_policy", "1" * 64, control.CANDIDATE, "codex", digest, D)
        if admission_changes:
            from dataclasses import replace
            expected = replace(expected, **admission_changes)
        k = 200 if rejected else 0
        row = dict(vars(expected), n_correct=200, false_declines=k, observed_rate=k / 200,
                   wilson_upper=signal_admission._wilson_upper(k, 200))
        calibration_path = tmp_path / "calibration.json"
        calibration_path.write_text(json.dumps(dict(version=1, classes=[row])), encoding="utf-8")
        held = signal_admission.load(calibration_path, expected=expected)
        assert held.admitted is (not rejected)
        monkeypatch.setattr(control, "admission", lambda signal: held if signal == "mode_policy" else None)
        monkeypatch.setattr(trained_route, "source", lambda: path)
        return path, digest

    def opened():
        with session_frame.use(rig.frame), control.reviewing("stop", rig.root, "HEAD", TASK) as scope:
            assert scope is not None, "review scope failed to open"
            reply = trained_route.reply_fields() if trained_route is not None else {}
            return scope.mode, reply, events(rig.frame), scope

    rig.mount, rig.opened = mount, opened
    return rig


def test_unmounted_default_keeps_cold_mode_events_and_reply(mounted, monkeypatch):
    if trained_route is not None:
        monkeypatch.setattr(trained_route, "source", lambda: None)
        monkeypatch.setattr(trained_route, "read", lambda *a, **k: pytest.fail("unmounted policy read"))
    mode, reply, held, _ = mounted.opened()
    assert mode == "fast" and reply == {}
    assert not of(held, "routing_policy") and not of(held, "signal_calibration")
    assert of(held, "mode_selected")[0].data["router_kind"] == "cold_rule"


@trained_only
@pytest.mark.parametrize("refused_kind", ["signal_calibration", "routing_policy"])
def test_missing_prerequisite_event_cannot_claim_trained_route(mounted, monkeypatch, refused_kind):
    mounted.mount()
    append = session_frame.typed_writer.append_typed
    attempts = []

    def refuse_one(record, task, run, kind, **kwargs):
        if kind == refused_kind:
            attempts.append(kind)
            return session_frame.typed_writer.WriteResult("missing", missing=("append_failed",))
        return append(record, task, run, kind, **kwargs)

    monkeypatch.setattr(session_frame.typed_writer, "append_typed", refuse_one)
    mode, reply, held, _ = mounted.opened()
    assert attempts and not of(held, refused_kind)
    assert not [e for e in of(held, "mode_selected") if e.data["router_kind"] == "trained"], (
        f"trained mode stored and invoked with no {refused_kind}: mode={mode}, reply={reply}, "
        f"invoked={bool(of(held, 'review_invoked'))}")


@trained_only
def test_decode_past_deadline_cannot_route(mounted, monkeypatch):
    mounted.mount()
    decode, read = trained_route.json_value, trained_route.read
    now = [0.0]

    def decode_after_deadline(*args, **kwargs):
        value = decode(*args, **kwargs)
        now[0] = 1.5  # Time spent in the actual decoder; the deadline starts at zero.
        return value

    monkeypatch.setattr(trained_route, "json_value", decode_after_deadline)
    monkeypatch.setattr(trained_route, "read", lambda path: read(path, clock=lambda: now[0]))
    mode, reply, held, _ = mounted.opened()
    assert mode == "fast" and reply["mode_route"]["router"] == "cold_rule", (
        f"policy finishing decode after {now[0]}s selected {mode}: {reply}")


@trained_only
def test_validation_past_deadline_cannot_route(mounted, monkeypatch):
    mounted.mount()
    valid, read = trained_route.valid, trained_route.read
    now = [0.0]

    def validate_after_deadline(value):
        found = valid(value)
        now[0] = 1.5
        return found

    monkeypatch.setattr(trained_route, "valid", validate_after_deadline)
    monkeypatch.setattr(trained_route, "read", lambda path: read(path, clock=lambda: now[0]))
    mode, reply, _, _ = mounted.opened()
    assert mode == "fast" and reply["mode_route"]["router"] == "cold_rule", (
        f"policy finishing validation after {now[0]}s selected {mode}: {reply}")


@trained_only
def test_off_does_not_read_policy_or_emit_policy_events(mounted, monkeypatch):
    mounted.mount()
    monkeypatch.setenv("G6_LEARNED_ROUTER", "off")
    monkeypatch.setattr(trained_route, "read", lambda *a, **k: pytest.fail("disabled policy read"))
    mode, reply, held, _ = mounted.opened()
    assert mode == "fast" and reply["mode_route"] == dict(router="cold_rule", mode="fast", reason="off")
    assert not of(held, "routing_policy") and not of(held, "signal_calibration")


@trained_only
@pytest.mark.parametrize("case", ["bytes", "dataset", "family", "candidate", "schema", "rejected",
                                 "duplicate", "nonfinite", "oversized", "novel", "extra_check_key",
                                 "unadmitted", "no_row", "no_eligible", "low_sample", "below_threshold",
                                 "missing", "late_read", "bad_json"])
def test_invalid_unadmitted_or_novel_policy_cannot_route(mounted, monkeypatch, case):
    found, changes, raw = policy(), {}, None
    if case in ("bytes", "dataset", "family"):
        changes = {{"bytes": "policy_sha256", "dataset": "dataset_sha256", "family": "family"}[case]:
                   "claude" if case == "family" else "9" * 64}
    elif case in ("candidate", "schema"):
        found[case + "_sha256"] = "9" * 64
    elif case == "duplicate":
        raw = json.dumps(found).replace('"version": 1', '"version": 1, "version": 1').encode()
    elif case == "nonfinite":
        raw = json.dumps(found).replace('"cost": 1.0', '"cost": NaN').encode()
    elif case == "oversized":
        raw = b" " * (1024 * 1024 + 1)
    elif case == "novel":
        monkeypatch.setattr(control_data, "read_registry", lambda path=None: None)
    elif case == "extra_check_key":
        found["cells"][0]["variants"][0]["skip_checks"] = True
    elif case == "no_row":
        found["cells"] = []
    elif case == "no_eligible":
        found["cells"][0]["variants"][0]["eligible"] = False
    elif case in ("low_sample", "below_threshold"):
        counts = dict(n=19, correct=19) if case == "low_sample" else dict(n=20, correct=1)
        monkeypatch.setattr(control_data, "read_registry", lambda path=None: scope_table(
            control_data.feature_cell(**CELL), **counts))
    elif case == "late_read":
        read = trained_route.read
        ticks = iter([0., 2.])
        monkeypatch.setattr(trained_route, "read", lambda path: read(path, clock=lambda: next(ticks)))
    elif case == "bad_json":
        raw = b"this is not JSON"
    path, _ = mounted.mount(found, raw=raw, admission_changes=changes, rejected=case == "rejected")
    if case == "unadmitted":
        monkeypatch.setattr(control, "admission", lambda signal: None)
    elif case == "missing":
        path.unlink()
    mode, reply, held, _ = mounted.opened()
    assert mode == ("slow" if case in ("novel", "low_sample", "below_threshold") else "fast")
    assert reply["mode_route"]["router"] == "cold_rule"
    assert not [e for e in of(held, "mode_selected") if e.data["router_kind"] == "trained"]
    if case == "rejected":
        cal, = of(held, "signal_calibration")
        routing, = of(held, "routing_policy")
        selected, = of(held, "mode_selected")
        invoked, = of(held, "review_invoked")
        assert cal.data["admitted"] is False
        assert cal.data["seq"] < routing.data["seq"] < selected.data["seq"] < invoked.data["seq"]


@trained_only
def test_successful_admission_precedes_mode_and_invocation(mounted):
    _, digest = mounted.mount()
    mode, reply, held, scope = mounted.opened()
    assert mode == "slow" and reply["mode_route"]["policy_sha256"] == digest
    ordered = [of(held, kind)[0] for kind in ("signal_calibration", "routing_policy", "mode_selected", "review_invoked")]
    assert [e.data["seq"] for e in ordered] == sorted(e.data["seq"] for e in ordered)
    from g6.harness.shared_budget import SLOW_REVIEW
    assert scope.budget.ceilings == SLOW_REVIEW


@trained_only
def test_cheapest_eligible_then_fast_then_digest():
    def one(mode, cost, ident, eligible=True):
        return dict(variant_sha256=ident * 64, mode=mode, cost=cost, eligible=eligible)
    slow = one("slow", 1., "0")
    fast_b, fast_a = one("fast", 1., "b"), one("fast", 1., "a")
    found = policy()
    found["cells"][0]["variants"] = [one("fast", 0., "f", False), fast_b, slow, fast_a]
    assert trained_route.valid(found)
    chosen, reason = trained_route.choose(found, found["cells"][0]["scope_id"])
    assert chosen == fast_a and reason == "measured_cost"
    slow["cost"] = 0.5
    assert trained_route.choose(found, found["cells"][0]["scope_id"])[0] == slow


@pytest.mark.xfail(strict=True, reason="w2b-p2 reviewer-recorded limit disk-record-bind; 0.5.0 known limit")
def test_disk_record_can_bind_in_this_sandbox(tmp_path, monkeypatch):
    """Diagnostic only: preserve the OS cause hidden by bind's nonfatal guard."""
    import sys
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    errors = []

    def trace(frame, event, arg):
        if event == "exception" and isinstance(arg[1], OSError):
            errors.append((frame.f_code.co_filename, frame.f_lineno, repr(arg[1])))
        return trace

    before = sys.gettrace()
    sys.settrace(trace)
    try:
        bound = session_frame.bind("diagnostic", tmp_path, TASK, "HEAD", client="codex", phase="repair")
    finally:
        sys.settrace(before)
    (Path(__file__).parent / "disk-errors.json").write_text(json.dumps(errors, indent=2), encoding="utf-8")
    assert bound is not None, "\n".join(str(error) for error in errors[-8:])
