"""Independent follow-up review probes; production always comes from runner's named snapshot.

Evaluation is scripted by the inherited rig. `disk_rig` restores the real typed
writer and ProjectRecord; no synthetic git history or model process is needed.
"""
from dataclasses import replace
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import control, control_data, session_frame, trained_route
from g6.harness.workflow import record, typed_writer
from g6.harness.workflow_boundary import EventBoundary
from g6.mcp import review_reply
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401

REAL_APPEND = typed_writer.append_typed


@pytest.fixture
def disk_rig(rig, monkeypatch):
    """Same mounted real calibration/policy, now with actual production persistence."""
    monkeypatch.setattr(typed_writer, "append_typed", REAL_APPEND)
    held = record.ProjectRecord("b" * 64)
    task = "a" * 64
    run = held.start_run(task, "tool_calls", "fu1-local", baseline_sha256="c" * 64)
    sid = hashlib.sha256(b"fu1-disk").hexdigest()
    frame = session_frame.Frame(EventBoundary(held, task, run, sid, "repair"),
                                rig.root, "Review routing", client="codex")

    def invoke():
        with session_frame.use(frame), frame.entry("tool_review_patch", "d" * 64, "e" * 64):
            return review_reply.review(rig.root, base="HEAD", task="Review routing", requirements=[])

    return SimpleNamespace(host=rig, frame=frame, record=held, invoke=invoke,
                           events=lambda: held.events(task=task, run=run))


def test_real_disk_positive_control(disk_rig):
    reply = disk_rig.invoke()
    assert route(reply)["router"] == "trained", route(reply)
    for kind in ("signal_calibration", "routing_policy", "mode_selected", "review_invoked"):
        assert any(e.kind == kind for e in disk_rig.events()), kind


@pytest.mark.parametrize("stage", ["read", "decode"])
@pytest.mark.parametrize("end", [11., 12., 9.], ids=["exact", "late", "backward"])
def test_exception_at_finite_deadline_reports_deadline(rig, monkeypatch, stage, end):
    """An I/O/decoder failure after budget expiry must not erase the deadline."""
    ticks = [10.]
    original_read = trained_route.read
    monkeypatch.setattr(trained_route, "read", lambda path: original_read(path, clock=lambda: ticks[0]))

    def fail(*a, **kw):
        ticks[0] = end
        raise TimeoutError("scripted read finished with error at deadline")

    if stage == "read":
        original_open = Path.open

        class Stream:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            read = staticmethod(fail)

        monkeypatch.setattr(Path, "open", lambda self, *a, **kw:
                            Stream() if self == rig.path and a == ("rb",) else original_open(self, *a, **kw))
    else:
        # Keep the real decoder's failure path, rather than inventing a validation exception.
        rig.path.write_bytes(b'{"version":')
        decode = trained_route.json_value
        def bad_decode(*a, **kw):
            ticks[0] = end
            return decode(*a, **kw)
        monkeypatch.setattr(trained_route, "json_value", bad_decode)
    reply = rig.invoke(bound=True)
    assert route(reply) == dict(router="cold_rule", mode="fast", reason="deadline"), route(reply)


@pytest.mark.parametrize("fault", ["status_only", "empty", "foreign", "no_record"])
def test_identity_free_mode_ack_cannot_train(disk_rig, monkeypatch, fault):
    """Both prerequisites persist; the final mode write itself never happens."""
    prior_modes = []
    old = None
    if fault == "foreign":
        assert route(disk_rig.invoke())["router"] == "trained"
        prior_modes = [e for e in disk_rig.events() if e.kind == "mode_selected"]
        previous, = prior_modes
        old = typed_writer.WriteResult("duplicate", event_id=previous.event_id, seq=previous.data["seq"])

    def append(*a, **kw):
        if a[3] == "mode_selected":
            return {"status_only": SimpleNamespace(status="written"),
                    "empty": typed_writer.WriteResult("written"),
                    "foreign": old,
                    "no_record": typed_writer.WriteResult("written", event_id="e" * 64, seq=1000)}[fault]
        return REAL_APPEND(*a, **kw)

    monkeypatch.setattr(typed_writer, "append_typed", append)
    reply = disk_rig.invoke()
    assert any(e.kind == "routing_policy" for e in disk_rig.events())
    assert [e for e in disk_rig.events() if e.kind == "mode_selected"] == prior_modes
    assert route(reply) is None or route(reply)["router"] == "cold_rule", route(reply)


def test_unstored_mode_ack_can_lower_high_risk_allowance(disk_rig, monkeypatch):
    host = disk_rig.host
    inputs = dict(language="python", ast_kind="function", test_loading="unknown", risk="high", oracle_mask=0)
    cell = control_data.feature_cell(**inputs)
    monkeypatch.setattr(control, "cell_inputs", lambda *a: dict(inputs))
    host.registry["cells"][0]["scope_id"] = cell[0]
    host.policy["cells"][0]["scope_id"] = cell[0]
    host.mount("fast")
    assert control_data.cold_mode("high", "seen", False)[0] == "slow"

    def append(*a, **kw):
        if a[3] == "mode_selected":
            return typed_writer.WriteResult("written")  # no write, no event identity
        return REAL_APPEND(*a, **kw)

    monkeypatch.setattr(typed_writer, "append_typed", append)
    reply = disk_rig.invoke()
    observed = host.observations[-1]
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded"), (
        route(reply), observed.mode, observed.budget.ceilings)


def test_bind_diagnostic_preserves_hidden_sandbox_error(monkeypatch, tmp_path):
    """Run the lead fixture's bind setup with the swallowed identity error visible."""
    import subprocess
    from g6.harness.workflow import adapters
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    adapters.identities(repo, "Review routing")
    assert session_frame.bind("fu1-bind", repo, "Review routing", "HEAD",
                              client="codex", phase="repair") is not None


@pytest.mark.parametrize("kind", ["signal_calibration", "routing_policy"])
@pytest.mark.parametrize("fault", ["old", "session", "task", "run", "payload", "duplicate",
    pytest.param("raises", marks=pytest.mark.xfail(strict=True, reason="w2b-p2 reviewer-recorded limit prerequisite-readback-raises; 0.5.0 known limit"))])
def test_prerequisite_readback_rejects_foreign_or_changed_record(rig, monkeypatch, kind, fault):
    first = rig.invoke(bound=True)
    assert route(first)["router"] == "trained"
    old = next(e for e in rig.stored if e.kind == kind)

    def append(*a, **kw):
        if a[3] == kind and fault == "old":
            return typed_writer.WriteResult("duplicate", event_id=old.event_id, seq=old.data["seq"])
        result = rig.append(*a, **kw)
        if a[3] == kind:
            event = rig.stored[-1]
            if fault == "session":
                event.data["session_id"] = "9" * 64
            elif fault in ("task", "run"):
                setattr(event, fault, "9" * (32 if fault == "run" else 64))
            elif fault == "payload":
                event.data["policy_sha256"] = "9" * 64
            elif fault == "duplicate":
                rig.stored.append(SimpleNamespace(**vars(event)))
            elif fault == "raises":
                def broken(**kw):
                    raise OSError("read failed after write")
                monkeypatch.setattr(rig.frame.boundary.record, "events", broken)
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    reply = rig.invoke(bound=True)
    assert route(reply) == dict(router="cold_rule", mode="fast", reason="not_recorded"), route(reply)


@pytest.mark.parametrize("fault", ["truncate", "rewrite", "raises"])
@pytest.mark.parametrize("kind", ["signal_calibration", "routing_policy"])
def test_disk_prerequisite_damage_keeps_cold(disk_rig, monkeypatch, fault, kind):
    held = disk_rig.record
    path = held.run_chain(disk_rig.frame.boundary.task, disk_rig.frame.boundary.run).path

    def append(*a, **kw):
        result = REAL_APPEND(*a, **kw)
        if a[3] == kind:
            if fault == "raises":
                def broken(**kw):
                    raise OSError("record read failed")
                monkeypatch.setattr(held, "events", broken)
            elif fault == "truncate":
                data = path.read_bytes()
                path.write_bytes(data[:-10])
            else:
                path.write_bytes(path.read_bytes().replace(b'"policy_sha256": "', b'"policy_sha256": "9', 1))
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    reply = disk_rig.invoke()
    assert route(reply)["router"] == "cold_rule", route(reply)


def test_another_candidates_calibration_cannot_train_real_disk(disk_rig):
    disk_rig.host.mount(candidate="7" * 64)
    reply = disk_rig.invoke()
    assert route(reply) == dict(router="cold_rule", mode="fast", reason="not_recorded"), route(reply)


@pytest.mark.parametrize("key", ["candidate_sha256", "policy_sha256", "calibration_sha256"])
def test_changed_calibration_digest_is_read_back_from_real_disk(disk_rig, monkeypatch, key):
    def append(*a, **kw):
        if a[3] == "signal_calibration":
            kw["data"] = dict(kw["data"], **{key: "7" * 64})
        return REAL_APPEND(*a, **kw)
    monkeypatch.setattr(typed_writer, "append_typed", append)
    reply = disk_rig.invoke()
    assert route(reply) == dict(router="cold_rule", mode="fast", reason="not_recorded"), route(reply)


def test_semantically_equal_different_policy_encoding_needs_its_own_calibration(disk_rig, monkeypatch):
    import json
    host = disk_rig.host
    old_digest = hashlib.sha256(host.path.read_bytes()).hexdigest()
    old_admission = host.admissions[old_digest]
    raw = json.dumps(host.policy, indent=2, sort_keys=True).encode()
    assert json.loads(raw) == json.loads(host.path.read_bytes())
    assert hashlib.sha256(raw).hexdigest() != old_digest
    host.path.write_bytes(raw)
    monkeypatch.setattr(control, "admission", lambda signal: old_admission if signal == "mode_policy" else None)
    reply = disk_rig.invoke()
    assert route(reply) == dict(router="cold_rule", mode="fast", reason="not_recorded"), route(reply)


@pytest.mark.parametrize("admission_bytes", ["captured", "replacement"])
def test_policy_replaced_during_admission_keeps_consistent_capture(disk_rig, monkeypatch, admission_bytes):
    host = disk_rig.host
    digest = hashlib.sha256(host.path.read_bytes()).hexdigest()
    captured = host.admissions[digest]
    def admit(signal):
        if signal != "mode_policy":
            return None
        new_digest, replacement = host.mount("fast")
        return captured if admission_bytes == "captured" else replacement
    monkeypatch.setattr(control, "admission", admit)
    reply = disk_rig.invoke()
    if admission_bytes == "captured":
        assert route(reply) == dict(router="trained", mode="slow", reason="measured_cost", policy_sha256=digest)
    else:
        assert route(reply) == dict(router="cold_rule", mode="fast", reason="not_recorded")


def test_scoped_python_and_mcp_same_review_reply_match(disk_rig):
    host, frame = disk_rig.host, disk_rig.frame
    with session_frame.use(frame), frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        with control.reviewing("stop", host.root, "HEAD", "Review routing"):
            python_reply = host.evaluate(host.root)
            mcp_reply = review_reply.review(host.root, base="HEAD", task="Review routing", requirements=[])
            assert route(python_reply)["router"] == "trained"
            assert python_reply == mcp_reply
            assert review_reply.compact(mcp_reply, "fu1", None)["assessment"]["mode_route"] == route(mcp_reply)

