"""Real routing, Frame, MCP review entry, _reply and compaction; schema-checked memory persistence.

Only the evaluator is scripted (no repository execution/model call). Persistence fault injections are explicit;
these tests establish consumer behavior, not filesystem durability. Production imports come from run_review's archive.
"""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import time
from types import SimpleNamespace

import pytest

from g6.harness import control, control_data, session_frame, signal_admission, trained_route, patch_review
from g6.harness.workflow import typed_schema, typed_writer
from g6.harness.workflow_boundary import EventBoundary
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.mcp import review_reply

CELL = dict(language="python", ast_kind="function", test_loading="unknown", risk="medium", oracle_mask=0)
H = "b" * 64


def make_policy(mode="slow"):
    return dict(version=1, objective=trained_route.OBJECTIVE, schema_sha256=control_data.SCHEMA_SHA256,
                candidate_sha256=control.CANDIDATE, family="codex", dataset_sha256="d" * 64,
                policy_version=3, trials=40, cells=[dict(scope_id=control_data.feature_cell(**CELL)[0],
                variants=[dict(variant_sha256="a" * 64, mode=mode, eligible=True, cost=1.0)])])


def evaluate(root, **kwargs):
    """A fixed evaluator, using the production reply producer and process/outcome adapter."""
    active = session_frame._REVIEW.get()
    assert active is not None and active._depth > 0
    change = SimpleNamespace(repo=Path(root), base_commit="c" * 40, files=["app.py"])
    return patch_review._reply(change, [], [], [], [], [], [], {}, {}, [], H, "", {}, time.monotonic(),
                               task="Review routing", config={"propose": False})


@pytest.fixture
def rig(monkeypatch, tmp_path):
    assert Path(trained_route.__file__).resolve().is_relative_to(Path.cwd() / "src"), "production is not from snapshot"
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    for name in ("G6_LEARNED_ROUTER", "G6_MODE_ROUTER", "G6_METACOGNITION"):
        monkeypatch.delenv(name, raising=False)
    cell = control_data.feature_cell(**CELL)
    registry = dict(version=1, schema_sha256=cell[1], cells=[dict(
        scope_id=cell[0], schema_sha256=cell[1], n=20, correct=18)])
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: registry)
    monkeypatch.setattr(control, "cell_inputs", lambda *args: dict(CELL))
    from g6.harness import completion_loop
    monkeypatch.setattr(completion_loop, "_patch_now", lambda *args: H)
    stored, attempts = [], []

    def append(record, task, run, kind, *, data, session_id, phase, **kwargs):
        attempts.append(kind)
        payload = dict(data, w_version=1, session_id=session_id, phase=phase, seq=len(stored))
        assert not typed_schema.validate(kind, payload), (kind, typed_schema.validate(kind, payload))
        ident = hashlib.sha256(str(len(stored)).encode()).hexdigest()
        stored.append(SimpleNamespace(kind=kind, data=payload, event_id=ident, task=task, run=run))
        return typed_writer.WriteResult("written", event_id=ident, seq=len(stored) - 1)

    monkeypatch.setattr(typed_writer, "append_typed", append)
    record = SimpleNamespace(project=H, events=lambda **kw: list(stored))
    boundary = EventBoundary(record, H, "c" * 32, H, "repair")
    frame = session_frame.Frame(boundary, tmp_path, "Review routing", client="codex")
    monkeypatch.setattr(frame, "_events", lambda: list(stored))
    path = tmp_path / "policy.json"

    def mount(found=None, raw=None):
        path.write_bytes(raw if raw is not None else json.dumps(found or make_policy()).encode())
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        held = signal_admission.Admission(True, "pass", signal="mode_policy", class_id="1" * 64,
            candidate_sha256=control.CANDIDATE, family="codex", policy_sha256=digest, dataset_sha256="d" * 64,
            calibration_sha256="4" * 64, n_correct=200)
        monkeypatch.setattr(control, "admission", lambda signal: held if signal == "mode_policy" else None)
        monkeypatch.setattr(trained_route, "source", lambda: path)
        return digest

    @contextmanager
    def opened():
        with session_frame.use(frame), control.reviewing("stop", tmp_path, "HEAD", "Review routing") as scope:
            assert scope is not None
            yield scope, evaluate(tmp_path)

    mount()
    return SimpleNamespace(frame=frame, root=tmp_path, stored=stored, attempts=attempts, append=append,
                           mount=mount, opened=opened, registry=registry, path=path)


def route(reply):
    return reply["assessment"].get("mode_route")


def assert_cold(scope, reply, reason):
    assert scope.mode == "fast", (scope.mode, route(reply))
    assert route(reply) == dict(router="cold_rule", mode="fast", reason=reason)


def assert_order(events):
    selected = [e for e in events if e.kind == "mode_selected"]
    invoked = [e for e in events if e.kind == "review_invoked"]
    for event in invoked:
        matches = [m for m in selected if m.event_id == event.data["mode_event"]]
        assert len(matches) == 1 and matches[0].data["seq"] < event.data["seq"]
    for mode in selected:
        if mode.data["router_kind"] == "trained":
            before = events[:mode.data["seq"]]
            assert any(e.kind == "signal_calibration" and e.data["admitted"] for e in before)
            assert any(e.kind == "routing_policy" and e.data["status"] == "used" for e in before)


@pytest.mark.parametrize("kind,reason", [("signal_calibration", "not_admitted"), ("routing_policy", "not_recorded")])
@pytest.mark.parametrize("fault", ["raise", "missing", "off", "none", "stored_then_error"])
def test_prerequisite_failure_cannot_train(rig, monkeypatch, kind, reason, fault):
    def append(record, task, run, event_kind, **kwargs):
        if event_kind == kind:
            if fault == "stored_then_error":
                rig.append(record, task, run, event_kind, **kwargs)
            if fault in ("raise", "stored_then_error"):
                raise OSError("synthetic failed acknowledgement")
            if fault == "none":
                return None
            return typed_writer.WriteResult(fault)
        return rig.append(record, task, run, event_kind, **kwargs)

    monkeypatch.setattr(typed_writer, "append_typed", append)
    with rig.opened() as (scope, reply):
        assert_cold(scope, reply, reason)
    assert_order(rig.stored)


@pytest.mark.parametrize("kind,reason", [("signal_calibration", "not_admitted"), ("routing_policy", "not_recorded")])
def test_success_then_failure_then_retry_never_reuses_success(rig, monkeypatch, kind, reason):
    count = [0]

    def append(record, task, run, event_kind, **kwargs):
        if event_kind == kind:
            count[0] += 1
            if count[0] == 2:
                return typed_writer.WriteResult("missing")
        return rig.append(record, task, run, event_kind, **kwargs)

    monkeypatch.setattr(typed_writer, "append_typed", append)
    for index in range(3):
        with rig.opened() as (scope, reply):
            if index == 1:
                assert_cold(scope, reply, reason)
            else:
                assert scope.mode == "slow" and route(reply)["router"] == "trained"
    assert count == [3]
    assert_order(rig.stored)


def test_duplicate_acknowledgements_preserve_stored_identity_and_order(rig, monkeypatch):
    def append(*args, **kwargs):
        result = rig.append(*args, **kwargs)
        return typed_writer.WriteResult("duplicate", event_id=result.event_id, seq=result.seq)

    monkeypatch.setattr(typed_writer, "append_typed", append)
    with rig.opened() as (scope, reply):
        assert scope.mode == "slow" and route(reply)["router"] == "trained"
    assert_order(rig.stored)


@pytest.mark.parametrize("stage", ["decode", "validation"])
def test_late_work_never_trains_or_reports_trained(rig, monkeypatch, stage):
    now = [0.0]
    name = "json_value" if stage == "decode" else "valid"
    original = getattr(trained_route, name)

    def late(*args, **kwargs):
        result = original(*args, **kwargs)
        now[0] = 2.0
        return result

    monkeypatch.setattr(trained_route, name, late)
    read = trained_route.read
    monkeypatch.setattr(trained_route, "read", lambda path: read(path, clock=lambda: now[0]))
    with rig.opened() as (scope, reply):
        assert_cold(scope, reply, "deadline")
    assert not [e for e in rig.stored if e.kind in ("routing_policy", "signal_calibration")]


@pytest.mark.parametrize("ticks", [(10., 9., 9., 9.), (10., float("-inf"), float("-inf"), float("-inf")),
                                  (10., 10.5, 10.25, 10.75)], ids=["before_start", "negative_infinity", "between_checks"])
def test_backwards_clock_never_trains(rig, monkeypatch, ticks):
    read = trained_route.read
    clock = iter(ticks)
    monkeypatch.setattr(trained_route, "read", lambda path: read(path, clock=lambda: next(clock)))
    with rig.opened() as (scope, reply):
        assert scope.mode == "fast" and route(reply)["router"] == "cold_rule", (
            f"backwards clock {ticks} selected {scope.mode}: {route(reply)}")


@pytest.mark.parametrize("seconds", [0., -1.])
def test_nonpositive_read_deadline_never_trains(rig, monkeypatch, seconds):
    monkeypatch.setattr(trained_route, "MAX_SECONDS", seconds)
    read = trained_route.read
    monkeypatch.setattr(trained_route, "read", lambda path: read(path, clock=lambda: 0.))
    with rig.opened() as (scope, reply):
        assert scope.mode == "fast" and route(reply)["router"] == "cold_rule"


@pytest.mark.parametrize("raw", [b"[" * 2000 + b"]" * 2000, b"[" + b"0," * 400000 + b"0]"],
                         ids=["deep_nesting", "huge_array"])
def test_nested_or_large_arrays_never_train(rig, raw):
    assert len(raw) < 1024 * 1024
    rig.mount(raw=raw)
    with rig.opened() as (scope, reply):
        assert scope.mode == "fast" and route(reply)["router"] == "cold_rule"


@pytest.mark.parametrize("disabled", ["no_source", "off"])
def test_no_policy_read_or_policy_writes_when_disabled(rig, monkeypatch, disabled):
    if disabled == "no_source":
        monkeypatch.setattr(trained_route, "source", lambda: None)
    else:
        monkeypatch.setenv("G6_LEARNED_ROUTER", "off")
    monkeypatch.setattr(trained_route, "read", lambda *args, **kw: pytest.fail("forbidden policy read"))
    monkeypatch.setattr(control, "admission", lambda signal: pytest.fail("forbidden mode admission lookup")
                        if signal == "mode_policy" else None)
    with rig.opened() as (scope, reply):
        assert scope.mode == "fast"
        assert route(reply) is None if disabled == "no_source" else route(reply)["reason"] == "off"
    assert not [e for e in rig.stored if e.kind in ("signal_calibration", "routing_policy")]


def test_novel_cell_keeps_cold_rule_and_existing_caps(rig):
    rig.registry["cells"] = []
    rig.mount(make_policy("fast"))
    with rig.opened() as (scope, reply):
        assert scope.mode == "slow" and route(reply)["reason"] == "novel_cell"
        assert scope.budget.ceilings == SLOW_REVIEW
    assert_order(rig.stored)


def test_mcp_review_entry_uses_mounted_policy_for_measured_cell(rig, monkeypatch):
    """The actual MCP job entry is review_reply.review; evaluator work is scripted, routing is real."""
    monkeypatch.setattr(patch_review, "review_patch", evaluate)
    with session_frame.use(rig.frame):
        reply = review_reply.review(rig.root, task="Review routing", requirements=[])
    expected = dict(router="trained", mode="slow", reason="measured_cost",
                    policy_sha256=hashlib.sha256(rig.path.read_bytes()).hexdigest())
    assert route(reply) == expected, f"MCP ignored mounted policy: {route(reply)}; attempts={rig.attempts}"


def test_default_mcp_reply_retains_route_from_real_reply_producer(rig):
    with rig.opened() as (scope, reply):
        expected = route(reply)
        assert expected["router"] == "trained"
        compact = review_reply.compact(reply, "review2-job", None)
    assert route(compact) == expected, f"MCP compaction discarded mode_route={expected}"


def test_doc_and_emitted_reason_set_agree():
    import ast
    module = ast.parse(Path(trained_route.__file__).read_text(encoding="utf-8"))
    reasons = {"off", "not_recorded"}
    for fn in module.body:
        if isinstance(fn, ast.FunctionDef) and fn.name in ("read", "choose", "_judge"):
            for node in ast.walk(fn):
                if isinstance(node, ast.Return):
                    for value in ast.walk(node.value):
                        if isinstance(value, ast.Tuple):
                            last = value.elts[-1]
                            if isinstance(last, ast.Constant) and type(last.value) is str:
                                reasons.add(last.value)
    reasons.discard("read")  # read's successful internal marker is replaced by _judge's result.
    doc = Path("docs/product_global_specs/w2_control_contract.md").read_text(encoding="utf-8")
    section = doc.split("mounted, the reply's assessment gains `mode_route`:")[-1] if "mounted, the reply's assessment gains `mode_route`:" in doc else doc.split("`mode_route`: the router")[-1]
    section = section.split("The mode only chooses")[0]
    import re
    documented = set(re.findall(r"`([a-z_]+)`", section)) - {"trained", "cold_rule", "mode_route"}
    assert documented == reasons, (documented, reasons)


def test_event_schema_validates_event_reasons_but_declares_no_reply_route_schema():
    """Do not conflate mode_selected.choice_reason with assessment.mode_route.reason."""
    spec = typed_schema.REGISTRY["mode_selected"]["choice_reason"]
    assert spec == "E[risk,novelty,contradiction,measured_cost,fallback]"
    assert all(typed_schema.accepts(spec, value) for value in (
        "risk", "novelty", "contradiction", "measured_cost", "fallback"))
    assert not typed_schema.accepts(spec, "deadline")
    assert "mode_route" not in typed_schema.REGISTRY
    assert not any("mode_route" in fields for fields in typed_schema.REGISTRY.values())


@pytest.mark.parametrize("mode", ["fast", "slow"])
@pytest.mark.parametrize("stage,outcome", [("evidence", "insufficient_evidence"),
                                         ("integrity", "test_integrity_compromised")])
def test_trained_route_keeps_evidence_reasons_and_fixed_caps(rig, mode, stage, outcome):
    rig.mount(make_policy(mode))
    with rig.opened() as (scope, reply):
        assert scope.mode == mode and route(reply)["router"] == "trained"
        assert scope.budget.ceilings == (FAST_REVIEW if mode == "fast" else SLOW_REVIEW)
        reason = dict(stage=stage, code="check_not_run" if stage == "evidence" else "protected_changed",
                      detail="The required check did not run" if stage == "evidence" else "Protected bytes changed")
        change = SimpleNamespace(repo=rig.root, base_commit="c" * 40, files=["app.py"])
        reply = patch_review._reply(change, [], [reason], [], [], [], [], {}, {}, [], H, "", {}, time.monotonic(),
                                   task="Review routing", config={"propose": False})
        assert reply["assessment"]["outcome"] == outcome
        assert reply["assessment"]["reasons"] == [reason]
        assert reply["merge"]["status"] == "requires_separate_approval"


@pytest.mark.parametrize("fault", ["raise", "missing", "off"])
def test_mode_write_failure_never_trains_or_invokes(rig, monkeypatch, fault):
    def append(record, task, run, kind, **kwargs):
        if kind == "mode_selected":
            if fault == "raise":
                raise OSError("synthetic mode failure")
            return typed_writer.WriteResult(fault)
        return rig.append(record, task, run, kind, **kwargs)

    monkeypatch.setattr(typed_writer, "append_typed", append)
    with rig.opened() as (scope, reply):
        assert scope.mode == "slow" and route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")
        assert scope.budget.ceilings == SLOW_REVIEW
    assert not [e for e in rig.stored if e.kind in ("mode_selected", "review_invoked")]


def test_nested_mcp_review_reuses_recorded_mode_without_duplicate_writes(rig, monkeypatch):
    monkeypatch.setattr(patch_review, "review_patch", evaluate)
    with rig.opened() as (outer, reply):
        before = len(rig.stored)
        nested = review_reply.review(rig.root, task="Review routing", requirements=[])
        assert route(nested) == route(reply)
        assert not [e for e in rig.stored[before:] if e.kind in (
            "signal_calibration", "routing_policy", "mode_selected", "review_invoked")]
    assert_order(rig.stored)


@pytest.mark.xfail(strict=True, reason="w2b-p2 reviewer-recorded limit L2-policy-read-deadline; 0.5.0 known limit")
def test_blocked_policy_read_returns_by_deadline(rig, monkeypatch):
    """A controlled filesystem stall. Always release the read and join the worker, including on failure."""
    import threading

    entered, release, done = threading.Event(), threading.Event(), threading.Event()
    original_open = Path.open
    result, errors = [], []

    class Stalled:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.stream.close()

        def read(self, count):
            entered.set()
            assert release.wait(5), "test did not release stalled read"
            return self.stream.read(count)

    def open_file(path, *args, **kwargs):
        stream = original_open(path, *args, **kwargs)
        return Stalled(stream) if path == rig.path and args == ("rb",) else stream

    def worker():
        try:
            with rig.opened() as (scope, reply):
                result.append((scope.mode, route(reply)))
        except BaseException as error:
            errors.append(error)
        finally:
            done.set()

    monkeypatch.setattr(Path, "open", open_file)
    thread = threading.Thread(target=worker)
    thread.start()
    try:
        assert entered.wait(2), errors
        returned_in_time = done.wait(trained_route.MAX_SECONDS + .25)
    finally:
        release.set()
        thread.join(5)
    assert not thread.is_alive() and not errors, errors
    assert returned_in_time, f"policy read blocked past one second; reply only after release: {result}"
