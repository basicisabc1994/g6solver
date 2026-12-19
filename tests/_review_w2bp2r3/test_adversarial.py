"""Review 3: production MCP entry, routing, reply and compaction; scripted evaluator/storage.

The memory sink proves consumer ordering, not disk durability. Clock/storage fault injection
is explicit. All production imports must come from the runner's named-revision archive.
"""
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import time
from types import SimpleNamespace

import pytest

from g6.harness import control, control_data, patch_review, session_frame, signal_admission, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_schema, typed_writer
from g6.harness.workflow_boundary import EventBoundary
from g6.mcp import review_reply

H = "b" * 64
CELL = dict(language="python", ast_kind="function", test_loading="unknown", risk="medium", oracle_mask=0)


@pytest.fixture
def rig(monkeypatch, tmp_path):
    assert Path(trained_route.__file__).resolve().is_relative_to(Path.cwd() / "src")
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    for name in ("G6_LEARNED_ROUTER", "G6_MODE_ROUTER", "G6_METACOGNITION"):
        monkeypatch.delenv(name, raising=False)
    inputs, stored, attempts, observed = [], [], [], []
    cell_inputs = dict(CELL)
    cell = control_data.feature_cell(**cell_inputs)
    registry = dict(version=1, schema_sha256=cell[1], cells=[dict(
        scope_id=cell[0], schema_sha256=cell[1], n=20, correct=18)])
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: registry)

    def measured(root, base, task):
        inputs.append((Path(root), base, task))
        return dict(cell_inputs)

    monkeypatch.setattr(control, "cell_inputs", measured)
    policy = dict(version=1, objective=trained_route.OBJECTIVE, schema_sha256=cell[1],
                  candidate_sha256=control.CANDIDATE, family="codex", dataset_sha256="d" * 64,
                  policy_version=3, trials=40, cells=[dict(scope_id=cell[0], variants=[dict(
                      variant_sha256="a" * 64, mode="slow", eligible=True, cost=1.0)])])
    path = tmp_path / "policy.json"

    def mount():
        raw = json.dumps(policy).encode()
        path.write_bytes(raw)
        digest = hashlib.sha256(raw).hexdigest()
        admission = signal_admission.Admission(True, "pass", signal="mode_policy", class_id="1" * 64,
            candidate_sha256=control.CANDIDATE, family="codex", policy_sha256=digest,
            dataset_sha256="d" * 64, calibration_sha256="4" * 64, n_correct=200)
        monkeypatch.setattr(control, "admission", lambda signal: admission if signal == "mode_policy" else None)
        monkeypatch.setattr(trained_route, "source", lambda: path)
        return digest

    def append(record, task, run, kind, *, data, session_id, phase, **kwargs):
        attempts.append(kind)
        payload = dict(data, w_version=1, session_id=session_id, phase=phase, seq=len(stored))
        assert typed_schema.validate(kind, payload) == (), (kind, payload)
        ident = hashlib.sha256(str(len(stored)).encode()).hexdigest()
        stored.append(SimpleNamespace(kind=kind, data=payload, event_id=ident, task=task, run=run))
        return typed_writer.WriteResult("written", event_id=ident, seq=len(stored) - 1)

    monkeypatch.setattr(typed_writer, "append_typed", append)
    record = SimpleNamespace(project=H, events=lambda **kwargs: list(stored))
    boundary = EventBoundary(record, H, "c" * 32, H, "repair")
    frame = session_frame.Frame(boundary, tmp_path, "Review routing", client="codex")
    monkeypatch.setattr(frame, "_events", lambda: list(stored))

    def evaluate(root, **kwargs):
        active = session_frame._REVIEW.get()
        assert active is not None and active._depth > 0
        observed.append(active)
        change = SimpleNamespace(repo=Path(root), base_commit="c" * 40, files=["app.py"])
        return patch_review._reply(change, [], [], [], [], [], [], {}, {}, [], H, "", {}, time.monotonic(),
                                   task="Review routing", config={"propose": False})

    monkeypatch.setattr(patch_review, "review_patch", evaluate)
    from g6.harness import completion_loop
    monkeypatch.setattr(completion_loop, "_patch_now", lambda *args: H)

    def invoke(entry="mcp"):
        with session_frame.use(frame):
            if entry == "bound_mcp":
                # Base predates the measured-cell MCP repair. Pre-open the real scope on BOTH revisions
                # for comparisons of the consumer independent of that already-known entry defect.
                with control.reviewing("stop", tmp_path, "review-base", "Review routing"):
                    reply = review_reply.review(tmp_path, base="review-base", task="Review routing", requirements=[])
            else:
                reply = review_reply.review(tmp_path, base="review-base", task="Review routing", requirements=[])
        return reply, review_reply.compact(reply, "review3-job", None), observed[-1]

    mount()
    return SimpleNamespace(root=tmp_path, frame=frame, stored=stored, append=append, attempts=attempts,
                           inputs=inputs, cell_inputs=cell_inputs, registry=registry, policy=policy,
                           path=path, mount=mount, invoke=invoke, evaluate=evaluate)


def clock_script(monkeypatch, ticks):
    original = trained_route.read
    values = iter(ticks)

    def clock():
        value = next(values)
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(trained_route, "read", lambda path: original(path, clock=clock))


def assert_cold(rig, reason, expected_mode="fast", entry="mcp"):
    reply, compact, scope = rig.invoke(entry)
    expected = dict(router="cold_rule", mode=expected_mode, reason=reason)
    assert scope.mode == expected_mode, (scope.mode, reply["assessment"].get("mode_route"))
    assert reply["assessment"].get("mode_route") == expected
    assert compact["assessment"].get("mode_route") == expected
    assert scope.budget.ceilings == (FAST_REVIEW if expected_mode == "fast" else SLOW_REVIEW)
    assert not [e for e in rig.stored if e.kind == "mode_selected" and e.data["router_kind"] == "trained"]


@pytest.mark.parametrize("stage", [1, 2, 3], ids=["read", "decode", "validation"])
@pytest.mark.parametrize("end", [11.0, math.nextafter(11.0, math.inf), 12.0],
                         ids=["exact_deadline", "one_ulp_late", "late"])
@pytest.mark.parametrize("entry", ["mcp", "bound_mcp"])
def test_finite_deadline_reason(rig, monkeypatch, stage, end, entry):
    ticks = [10.0, 10.25, 10.5, 10.75]
    ticks[stage:] = [end] * (4 - stage)
    clock_script(monkeypatch, ticks)
    assert_cold(rig, "deadline", entry=entry)


@pytest.mark.parametrize("stage", range(4), ids=["start", "read", "decode", "validation"])
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"), None, "10", RuntimeError("clock")],
                         ids=["nan", "inf", "-inf", "none", "str", "raises"])
@pytest.mark.parametrize("cold_mode", ["fast", "slow"])
def test_bad_clock_uses_cold_rule(rig, monkeypatch, stage, bad, cold_mode):
    if cold_mode == "slow":
        rig.cell_inputs["risk"] = "high"
        rig.policy["cells"][0]["variants"][0]["mode"] = "fast"
        rig.mount()
    ticks = [10.0, 10.25, 10.5, 10.75]
    ticks[stage] = bad
    clock_script(monkeypatch, ticks)
    assert_cold(rig, "unreadable", cold_mode)
    assert not [e for e in rig.stored if e.kind in ("signal_calibration", "routing_policy")]


@pytest.mark.parametrize("ticks", [
    [0.0, -0.0, 0.0, 0.0], [0.0, 5e-324, 1e-323, 1.5e-323],
    [10.0, 10.0, 10.0, 10.0], [10.0, 10.25, 10.5, math.nextafter(11., 0.)],
    [10, 10, 10, 10], [Decimal("10"), Decimal("10.1"), Decimal("10.2"), Decimal("10.3")],
    [True, True, True, True],
], ids=["negative_zero", "subnormal", "exact_start", "before_deadline", "int", "decimal", "bool"])
def test_finite_on_time_numeric_clock_routes(rig, monkeypatch, ticks):
    clock_script(monkeypatch, ticks)
    reply, compact, scope = rig.invoke()
    assert scope.mode == "slow"
    assert reply["assessment"]["mode_route"]["router"] == "trained"
    assert compact["assessment"].get("mode_route") == reply["assessment"]["mode_route"]


@pytest.mark.parametrize("ticks", [
    [0., -5e-324, 0., 0.], [0., 1e-323, 5e-324, 1e-323],
    [0., 5e-324, 1e-323, 5e-324], [10., 10.25, 10.1, 10.5],
], ids=["before_start_subnormal", "decode_subnormal", "validation_subnormal", "decode"])
def test_backward_clock_reason(rig, monkeypatch, ticks):
    clock_script(monkeypatch, ticks)
    assert_cold(rig, "deadline")


@pytest.mark.parametrize("fault", ["none", "false", "zero", "empty", "object", "dict_status", "raises",
                                   "partial_none", "partial_raises"])
def test_bad_policy_ack_is_not_recorded(rig, monkeypatch, fault):
    def append(*args, **kwargs):
        if args[3] == "routing_policy":
            if fault.startswith("partial"):
                rig.append(*args, **kwargs)
            if fault.endswith("raises"):
                raise OSError("scripted acknowledgement loss")
            return {"none": None, "false": False, "zero": 0, "empty": {}, "object": object(),
                    "dict_status": {"status": "written"}, "partial_none": None}.get(fault)
        return rig.append(*args, **kwargs)
    monkeypatch.setattr(typed_writer, "append_typed", append)
    assert_cold(rig, "not_recorded")


@pytest.mark.parametrize("kind,reason", [("routing_policy", "not_recorded"),
                                        ("signal_calibration", "not_admitted")])
@pytest.mark.parametrize("ack", ["status_only", "empty_write_result", "duplicate_without_identity"])
@pytest.mark.parametrize("entry", ["mcp", "bound_mcp"])
def test_nonrecord_success_ack_cannot_train(rig, monkeypatch, kind, reason, ack, entry):
    def append(*args, **kwargs):
        if args[3] == kind:
            if ack == "status_only":
                return SimpleNamespace(status="written")
            return typed_writer.WriteResult("duplicate" if ack.startswith("duplicate") else "written")
        return rig.append(*args, **kwargs)
    monkeypatch.setattr(typed_writer, "append_typed", append)
    assert_cold(rig, reason, entry=entry)


@pytest.mark.parametrize("stage", ["json_value", "valid"])
def test_deadline_rechecked_after_work(rig, monkeypatch, stage):
    now = [0.0]
    original = getattr(trained_route, stage)
    def late(*args, **kwargs):
        result = original(*args, **kwargs)
        now[0] = 1.0
        return result
    monkeypatch.setattr(trained_route, stage, late)
    read = trained_route.read
    monkeypatch.setattr(trained_route, "read", lambda path: read(path, clock=lambda: now[0]))
    assert_cold(rig, "deadline")


@pytest.mark.parametrize("failure", ["rejection", "exception"])
def test_route_validation_failure_cannot_leak_trained_or_crash(rig, monkeypatch, failure):
    if not hasattr(typed_schema, "validate_mode_route"):
        pytest.skip("MODE_ROUTE validator was added after base")
    def reject(route):
        if failure == "exception":
            raise ValueError("scripted validation failure")
        return ("field_type",)
    monkeypatch.setattr(typed_schema, "validate_mode_route", reject)
    rig.policy["cells"][0]["variants"][0]["mode"] = "fast"
    rig.mount()
    reply, compact, scope = rig.invoke()
    assert scope.mode == "slow"
    assert "mode_route" not in reply["assessment"]
    assert "mode_route" not in compact["assessment"]


@pytest.mark.parametrize("disabled", ["no_source", "off"])
def test_disabled_has_no_policy_io(rig, monkeypatch, disabled):
    if disabled == "no_source":
        monkeypatch.setattr(trained_route, "source", lambda: None)
    else:
        monkeypatch.setenv("G6_LEARNED_ROUTER", "off")
    monkeypatch.setattr(trained_route, "read", lambda *a, **k: pytest.fail("forbidden policy read"))
    reply, compact, scope = rig.invoke()
    assert scope.mode == "fast"
    assert not [e for e in rig.stored if e.kind in ("signal_calibration", "routing_policy")]
    if disabled == "no_source":
        assert "mode_route" not in reply["assessment"] and "mode_route" not in compact["assessment"]
    else:
        assert compact["assessment"]["mode_route"] == dict(router="cold_rule", mode="fast", reason="off")


def test_mcp_measured_cell_and_record_order(rig):
    reply, compact, scope = rig.invoke()
    assert rig.inputs == [(rig.root, "review-base", "Review routing")]
    assert compact["assessment"].get("mode_route") == reply["assessment"]["mode_route"]
    assert scope.mode == "slow" and reply["assessment"]["mode_route"]["router"] == "trained"
    ordered = [e for e in rig.stored if e.kind in
               ("signal_calibration", "routing_policy", "mode_selected", "review_invoked")]
    assert [e.kind for e in ordered] == ["signal_calibration", "routing_policy", "mode_selected", "review_invoked"]
    assert ordered[-1].data["mode_event"] == ordered[-2].event_id


def test_novel_cell_keeps_slow(rig):
    rig.registry["cells"] = []
    rig.policy["cells"][0]["variants"][0]["mode"] = "fast"
    rig.mount()
    assert_cold(rig, "novel_cell", "slow")


def test_schema_and_document_agree():
    if not hasattr(typed_schema, "MODE_ROUTE"):
        pytest.skip("MODE_ROUTE added after base")
    reasons = {"measured_cost", "off", "missing", "unreadable", "invalid", "deadline", "not_admitted",
               "stale", "novel_cell", "not_in_policy", "no_eligible_variant", "not_recorded"}
    assert set(typed_schema.MODE_ROUTE["reason"][2:-1].split(",")) == reasons
    doc = Path("docs/product_global_specs/w2_control_contract.md").read_text(encoding="utf-8")
    section = doc.split("mounted, the reply's assessment gains `mode_route`:")[1].split("The mode only chooses")[0]
    for reason in reasons:
        assert "`" + reason + "`" in section
    for reason in reasons:
        for mode in ("fast", "slow"):
            assert typed_schema.validate_mode_route(dict(router="cold_rule", mode=mode, reason=reason)) == ()
    for extra in ({"reason": "read"}, {"mode": "other"}, {"extra": True}, {"policy_sha256": None}):
        assert typed_schema.validate_mode_route({"router": "cold_rule", "mode": "fast", "reason": "off", **extra})


@pytest.mark.parametrize("mode", ["fast", "slow"])
@pytest.mark.parametrize("stage,outcome", [("evidence", "insufficient_evidence"),
                                         ("integrity", "test_integrity_compromised")])
def test_mcp_trained_mode_preserves_evidence_protection_and_caps(rig, monkeypatch, mode, stage, outcome):
    rig.policy["cells"][0]["variants"][0]["mode"] = mode
    rig.mount()
    reason = dict(stage=stage, code="check_not_run" if stage == "evidence" else "protected_changed",
                  detail="A required check did not run" if stage == "evidence" else "Protected bytes changed")

    def evaluate(root, **kwargs):
        rig.evaluate(root, **kwargs)  # Capture the production scope for invoke's assertions.
        change = SimpleNamespace(repo=Path(root), base_commit="c" * 40, files=["app.py"])
        return patch_review._reply(change, [], [reason], [], [], [], [], {}, {}, [], H, "", {}, time.monotonic(),
                                   task="Review routing", config={"propose": False})

    monkeypatch.setattr(patch_review, "review_patch", evaluate)
    reply, compact, scope = rig.invoke()
    assert scope.mode == mode and reply["assessment"]["mode_route"]["router"] == "trained"
    assert scope.budget.ceilings == (FAST_REVIEW if mode == "fast" else SLOW_REVIEW)
    assert reply["assessment"]["outcome"] == compact["assessment"]["outcome"] == outcome
    assert reply["assessment"]["reasons"] == compact["assessment"]["reasons"] == [reason]
    assert reply["merge"]["status"] == "requires_separate_approval"
