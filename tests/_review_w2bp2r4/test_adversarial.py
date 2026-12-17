"""Review 4: revision-bound, offline MCP counterexamples and independent coverage.

Only persistence and evaluation are scripted unless a test explicitly says otherwise.
The real route, scope, budgets, calibration decoder, reply and compactor are exercised.
Memory records establish identity/ordering, not filesystem durability.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import threading
import time
from types import SimpleNamespace
from uuid import UUID

import pytest

from g6.harness import control, control_data, patch_review, session_frame, signal_admission, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_schema, typed_writer
from g6.harness.workflow_boundary import EventBoundary
from g6.mcp import review_reply

REAL_REVIEW = patch_review.review_patch

H = "b" * 64
CELL = dict(language="python", ast_kind="function", test_loading="unknown", risk="medium", oracle_mask=0)


@pytest.fixture
def rig(monkeypatch, tmp_path):
    assert Path(trained_route.__file__).resolve().is_relative_to(Path.cwd() / "src")
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setenv("G6_LEARNING", "off")
    for name in ("G6_LEARNED_ROUTER", "G6_MODE_ROUTER", "G6_METACOGNITION"):
        monkeypatch.delenv(name, raising=False)
    stored, observations = [], []
    lock = threading.RLock()
    cell = control_data.feature_cell(**CELL)
    registry = dict(version=1, schema_sha256=cell[1], cells=[dict(
        scope_id=cell[0], schema_sha256=cell[1], n=20, correct=18)])
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: registry)
    monkeypatch.setattr(control, "cell_inputs", lambda *a: dict(CELL))
    from g6.harness import completion_loop
    monkeypatch.setattr(completion_loop, "_patch_now", lambda *a: H)

    def append(record, task, run, kind, *, data, session_id, phase, **kwargs):
        with lock:
            payload = dict(data, w_version=1, session_id=session_id, phase=phase, seq=len(stored))
            if kwargs.get("invocation_id") is not None:
                payload["invocation_id"] = kwargs["invocation_id"]
            assert typed_schema.validate(kind, payload) == (), (kind, payload)
            ident = hashlib.sha256(str(len(stored)).encode()).hexdigest()
            stored.append(SimpleNamespace(kind=kind, data=payload, event_id=ident,
                                          project=H, task=task, run=run, missing=()))
            return typed_writer.WriteResult("written", event_id=ident, seq=len(stored) - 1)
    monkeypatch.setattr(typed_writer, "append_typed", append)

    def make_frame(tag):
        sid = hashlib.sha256(tag.encode()).hexdigest()
        record = SimpleNamespace(project=H, events=lambda **kw: list(stored))
        boundary = EventBoundary(record, H, hashlib.md5(tag.encode()).hexdigest(), sid, "repair")
        frame = session_frame.Frame(boundary, tmp_path, "Review routing", client="codex")
        monkeypatch.setattr(frame, "_events", lambda: [e for e in list(stored) if e.data["session_id"] == sid])
        return frame
    frame = make_frame("review-a")
    path = tmp_path / "policy.json"
    policy = dict(version=1, objective=trained_route.OBJECTIVE, schema_sha256=cell[1],
                  candidate_sha256=control.CANDIDATE, family="codex", dataset_sha256="d" * 64,
                  policy_version=3, trials=40, cells=[dict(scope_id=cell[0], variants=[dict(
                      variant_sha256="a" * 64, mode="slow", eligible=True, cost=1.0)])])
    admissions = {}

    def mount(mode="slow", *, target=path, candidate=None):
        policy["cells"][0]["variants"][0]["mode"] = mode
        raw = json.dumps(policy).encode()
        target.write_bytes(raw)
        digest = hashlib.sha256(raw).hexdigest()
        expected = signal_admission.Expected("mode_policy", "1" * 64,
            control.CANDIDATE if candidate is None else candidate, "codex", digest, "d" * 64)
        calibration = tmp_path / (digest + "-" + expected.candidate_sha256[:8] + ".json")
        row = dict(vars(expected), n_correct=200, false_declines=0, observed_rate=0.,
                   wilson_upper=signal_admission._wilson_upper(0, 200))
        calibration.write_text(json.dumps(dict(version=1, classes=[row])), encoding="utf-8")
        admission = signal_admission.load(calibration, expected=expected)
        assert admission.admitted, admission
        admissions[digest] = admission
        monkeypatch.setattr(control, "admission", lambda signal: admissions.get(
            hashlib.sha256(path.read_bytes()).hexdigest()) if signal == "mode_policy" and path.exists() else None)
        monkeypatch.setattr(trained_route, "source", lambda: path)
        return digest, admission

    def evaluate(root, **kw):
        active = session_frame._REVIEW.get()
        observations.append(active)
        change = SimpleNamespace(repo=Path(root), base_commit="c" * 40, files=["app.py"])
        return patch_review._reply(change, [], [], [], [], [], [], {}, {}, [], H, "", {}, time.monotonic(),
                                   task="Review routing", config={"propose": False})
    monkeypatch.setattr(patch_review, "review_patch", evaluate)
    # Keep ephemeral request ids deterministic for differential reply comparisons.
    monkeypatch.setattr(patch_review, "uuid", SimpleNamespace(uuid4=lambda: UUID(int=1)))

    def invoke(*, frame=frame, bound=False):
        with session_frame.use(frame):
            if bound:
                with control.reviewing("stop", tmp_path, "HEAD", "Review routing"):
                    return review_reply.review(tmp_path, base="HEAD", task="Review routing", requirements=[])
            return review_reply.review(tmp_path, base="HEAD", task="Review routing", requirements=[])
    mount()
    return SimpleNamespace(root=tmp_path, path=path, policy=policy, frame=frame, make_frame=make_frame,
        stored=stored, append=append, mount=mount, invoke=invoke, evaluate=evaluate,
        observations=observations, admissions=admissions, registry=registry)


def route(reply):
    return reply["assessment"].get("mode_route")


@pytest.mark.parametrize("bound", [False, True], ids=["mcp", "bound_mcp"])
def test_calibration_for_another_candidate_cannot_train(rig, bound):
    digest, admission = rig.mount(candidate="7" * 64)
    assert admission.candidate_sha256 != control.CANDIDATE
    assert admission.policy_sha256 == digest
    reply = rig.invoke(bound=bound)
    assert route(reply)["router"] == "cold_rule", route(reply)
    assert rig.observations[-1].mode == "fast"
    assert not [e for e in rig.stored if e.kind == "mode_selected" and e.data["router_kind"] == "trained"]


@pytest.mark.parametrize("mutation", ["rewrite", "delete"])
def test_inflight_policy_uses_the_bytes_it_read_then_next_review_refreshes(rig, monkeypatch, mutation):
    old_digest, admitted = rig.mount()
    original = rig.append
    changed = []
    def append(*args, **kw):
        result = original(*args, **kw)
        if args[3] == "routing_policy" and not changed:
            changed.append(True)
            if mutation == "rewrite":
                rig.mount("fast")
            else:
                rig.path.unlink()
        return result
    monkeypatch.setattr(typed_writer, "append_typed", append)
    first = rig.invoke(bound=True)
    assert route(first) == dict(router="trained", mode="slow", reason="measured_cost", policy_sha256=old_digest)
    second = rig.invoke(bound=True)
    assert route(second)["mode"] == "fast"
    assert route(second)["router"] == ("trained" if mutation == "rewrite" else "cold_rule")
    if mutation == "rewrite":
        assert route(second)["policy_sha256"] != old_digest
    else:
        assert route(second)["reason"] == "missing"


@pytest.mark.parametrize("same_session", [False, True], ids=["different_sessions", "same_session"])
def test_two_mcp_reviews_interleave_without_crossing_routes_or_records(rig, monkeypatch, same_session):
    other = rig.frame if same_session else rig.make_frame("review-b")
    slow_path = rig.root / "slow.json"
    fast_path = rig.root / "fast.json"
    slow_digest, slow_admission = rig.mount("slow", target=slow_path)
    fast_digest, fast_admission = rig.mount("fast", target=fast_path)
    local = threading.local()
    monkeypatch.setattr(trained_route, "source", lambda: slow_path if local.tag == "a" else fast_path)
    monkeypatch.setattr(control, "admission", lambda signal: (
        slow_admission if local.tag == "a" else fast_admission) if signal == "mode_policy" else None)
    rendezvous = threading.Barrier(2)
    original = rig.append
    def append(*args, **kw):
        result = original(*args, **kw)
        if args[3] in ("routing_policy", "mode_selected"):
            rendezvous.wait(timeout=10)
        return result
    monkeypatch.setattr(typed_writer, "append_typed", append)
    def invoke(tag, frame):
        local.tag = tag
        # Independent contexts: neither review inherits another review's active scope.
        return rig.invoke(frame=frame, bound=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(invoke, "a", rig.frame)
        b = pool.submit(invoke, "b", other)
        replies = [a.result(timeout=20), b.result(timeout=20)]
    for reply, mode, digest in zip(replies, ("slow", "fast"), (slow_digest, fast_digest)):
        assert route(reply) == dict(router="trained", mode=mode, reason="measured_cost", policy_sha256=digest)
        assert route(review_reply.compact(reply, "review4-job", None)) == route(reply) or not hasattr(typed_schema, "MODE_ROUTE")
    assert {s.mode for s in rig.observations} == {"slow", "fast"}
    assert len({id(s.budget) for s in rig.observations}) == 2
    assert {s.budget.ceilings for s in rig.observations} == {FAST_REVIEW, SLOW_REVIEW}
    for scope in rig.observations:
        mode = next(e for e in rig.stored if e.event_id == scope.mode_result.event_id)
        invoked = next(e for e in rig.stored if e.event_id == scope.invoked.event_id)
        assert mode.data["session_id"] == scope.boundary.session_id == invoked.data["session_id"]
        assert invoked.data["mode_event"] == mode.event_id
        assert mode.data["seq"] < invoked.data["seq"]
        prerequisites = [e for e in rig.stored if e.data["session_id"] == mode.data["session_id"] and
                         e.kind == "routing_policy" and e.data["policy_sha256"] == mode.data["policy_sha256"]]
        assert len(prerequisites) == 1 and prerequisites[0].data["seq"] < mode.data["seq"]


@pytest.mark.parametrize("text,off", [("OFF", True), (" off ", True), ("\tOfF\n", True),
    ("on", False), ("", False), ("false", False), ("0", False), ("disabled", False), ("unknown", False)])
def test_learned_router_environment_is_exact_normalised_off(rig, monkeypatch, text, off):
    monkeypatch.setenv("G6_LEARNED_ROUTER", text)
    if off:
        monkeypatch.setattr(trained_route, "read", lambda *a: pytest.fail("disabled read"))
    reply = rig.invoke(bound=True)
    assert route(reply)["router"] == ("cold_rule" if off else "trained")
    assert route(reply)["reason"] == ("off" if off else "measured_cost")


@pytest.mark.parametrize("payload", [
    b"[" * 2000 + b"0" + b"]" * 2000,
    b'{"x":' + b"9" * 10000 + b"}",
    b" " * (trained_route.MAX_POLICY_BYTES + 1),
    b'{"cells":[{"scope_id":"x","variants":[{"mode":"fast","mode":"slow"}]}]}',
    b'{"x":NaN}', b'{"x":Infinity}', b'{"x":1e10000}',
    b'null', b'[]', b'1',
], ids=["nested", "huge_integer", "oversize", "nested_duplicate", "nan", "infinity", "overflow", "null", "list", "scalar"])
def test_hostile_policy_bytes_cannot_route_or_raise(rig, payload):
    rig.path.write_bytes(payload)
    reply = rig.invoke(bound=True)
    assert route(reply)["router"] == "cold_rule"
    assert route(reply)["reason"] in ("unreadable", "invalid")
    assert rig.observations[-1].mode == "fast"
    assert not [e for e in rig.stored if e.kind in ("signal_calibration", "routing_policy")]


@pytest.mark.parametrize("kind", ["file_symlink", "directory_symlink", "hardlink", "junction"])
def test_linked_policy_is_refused_before_admission(rig, monkeypatch, kind):
    linked = rig.root / "linked.json"
    try:
        if kind == "file_symlink":
            linked.symlink_to(rig.path)
        elif kind == "directory_symlink":
            alias = rig.root / "alias"
            alias.symlink_to(rig.root, target_is_directory=True)
            linked = alias / rig.path.name
        elif kind == "hardlink":
            os.link(rig.path, linked)
        else:
            if os.name != "nt":
                pytest.skip("Windows junction check")
            import _winapi
            alias = rig.root / "alias"
            _winapi.CreateJunction(str(rig.root), str(alias))
            linked = alias / rig.path.name
    except OSError as exc:
        pytest.skip(f"Sandbox link creation stopped ({getattr(exc, 'winerror', None)}): {exc}")
    monkeypatch.setattr(trained_route, "source", lambda: linked)
    reply = rig.invoke(bound=True)
    assert route(reply) == dict(router="cold_rule", mode="fast", reason="unreadable")
    assert not [e for e in rig.stored if e.kind in ("signal_calibration", "routing_policy")]


def script_real_python_entry(rig, monkeypatch):
    """Real public Python entry, scripted tree inspection and assessment work, real _reply."""
    monkeypatch.setattr(patch_review, "review_patch", REAL_REVIEW)
    monkeypatch.setattr(patch_review.repo_tests, "checked_repo", lambda repo: Path(repo))
    monkeypatch.setattr(patch_review.repo_tests, "snapshot", lambda *a: {})
    monkeypatch.setattr(patch_review.repo_tests, "change", lambda *a: SimpleNamespace(
        repo=rig.root, base_commit="c" * 40, files=["app.py"]))
    monkeypatch.setattr(patch_review, "_assess", lambda root, *a, **k: rig.evaluate(root))


@pytest.mark.xfail(strict=True, reason="w2b-p2 reviewer-recorded limit python-mcp-mounted-route; 0.5.0 known limit")
def test_direct_python_and_mcp_expose_the_same_mounted_route(rig, monkeypatch):
    script_real_python_entry(rig, monkeypatch)
    args = dict(task="Review routing", requirements=[], search={"propose": False})
    with session_frame.use(rig.frame):
        python = patch_review.review_patch(rig.root, **args)
        mcp = review_reply.review(rig.root, **args)
    assert "assessment" in python and "assessment" in mcp
    assert route(python) == route(mcp), (route(python), route(mcp))


@pytest.mark.parametrize("mode", ["fast", "slow"])
def test_scoped_python_and_mcp_match_all_reply_fields(rig, monkeypatch, mode):
    rig.mount(mode)
    script_real_python_entry(rig, monkeypatch)
    args = dict(task="Review routing", requirements=[], search={"propose": False})
    with session_frame.use(rig.frame):
        with control.reviewing("stop", rig.root, "HEAD", "Review routing"):
            python = patch_review.review_patch(rig.root, **args)
        mcp = review_reply.review(rig.root, **args)
    assert python == mcp
    assert route(python)["mode"] == mode
    for key in ("request_id", "run_id", "warning_card", "completion_state", "reliability_label"):
        assert python.get(key) == mcp.get(key)
    compact = review_reply.compact(mcp, "review4-job", None)
    for key in review_reply.ENVELOPE:
        if key in mcp:
            assert compact[key] == mcp[key]
    assert compact["warning_card"] == mcp["warning_card"]


@pytest.mark.parametrize("stage,code", [("evidence", "check_not_run"), ("integrity", "protected_changed"),
                                      ("evidence", "check_failed")])
def test_mode_has_no_influence_on_evidence_or_protection(rig, monkeypatch, stage, code):
    reason = dict(stage=stage, code=code, detail="Review 4 controlled evaluation evidence")
    def evaluate(root, **kwargs):
        rig.observations.append(session_frame._REVIEW.get())
        change = SimpleNamespace(repo=Path(root), base_commit="c" * 40, files=["app.py"])
        return patch_review._reply(change, [], [reason], [], [], [], [], {}, {}, [], H, "", {}, time.monotonic(),
                                   task="Review routing", config={"propose": False})
    monkeypatch.setattr(patch_review, "review_patch", evaluate)
    replies = []
    for mode in ("fast", "slow"):
        rig.mount(mode)
        reply = rig.invoke(bound=True)
        assert route(reply)["router"] == "trained" and route(reply)["mode"] == mode
        assert rig.observations[-1].budget.ceilings == (FAST_REVIEW if mode == "fast" else SLOW_REVIEW)
        del reply["assessment"]["mode_route"]
        replies.append(reply)
    assert replies[0] == replies[1]
    assert replies[0]["completion_state"] != "verified"
    assert replies[0]["merge"]["status"] == "requires_separate_approval"


@pytest.mark.xfail(strict=True, reason="w2b-p2 reviewer-recorded limit interleaved-mcp-receipt-links; 0.5.0 known limit")
def test_interleaved_mcp_review_keeps_its_own_receipt_links(rig, monkeypatch):
    """A runs a check, B opens/completes, then A replies; independent MCP entries, one session.

    The check is a schema-checked synthetic execution observation, not a real pytest run.
    Only advisory ledger links are asserted; outcomes remain unchanged.
    """
    first_checked, second_done = threading.Event(), threading.Event()
    local = threading.local()
    observed = {}
    def evaluate(root, **kwargs):
        scope = session_frame._REVIEW.get()
        observed[local.tag] = scope
        if local.tag == "a":
            recorded = rig.frame.boundary.write("check_recorded", dict(check_sha256="9" * 64,
                side="patch", kind="suite", verdict="passed", completed=True,
                source_unchanged=True, seconds=.1, run_index=0))
            observed["receipt"] = recorded.event_id
            first_checked.set()
            assert second_done.wait(timeout=10)
        return rig.evaluate(root, **kwargs)
    monkeypatch.setattr(patch_review, "review_patch", evaluate)
    def invoke(tag):
        local.tag = tag
        if tag == "b":
            assert first_checked.wait(timeout=10)
        try:
            with session_frame.use(rig.frame), rig.frame.entry("tool_review_patch", H, H):
                # The pre-open makes this comparison apply before M1 as well.
                return rig.invoke(bound=True)
        finally:
            if tag == "b":
                second_done.set()
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.submit(invoke, "a"), pool.submit(invoke, "b")
        replies = [a.result(timeout=20), b.result(timeout=20)]
    assert all(route(r)["router"] == "trained" for r in replies)
    invocation_a = observed["a"].boundary.invocation_id
    overclaim_a, = [e for e in rig.stored if e.kind == "overclaim_observed" and
                   e.data.get("invocation_id") == invocation_a]
    assert overclaim_a.data["current_receipt_events"] == [observed["receipt"]], overclaim_a.data
