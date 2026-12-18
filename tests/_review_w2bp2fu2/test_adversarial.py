"""Independent review 2; named-revision production, offline evaluation, real record controls."""
import asyncio
from dataclasses import asdict, replace
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import control, session_frame, trained_route
from g6.harness.shared_budget import SLOW_REVIEW, FAST_REVIEW
from g6.harness.workflow import policy, record, typed_writer
from g6.harness.workflow_boundary import EventBoundary
from g6.mcp import review_reply
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401

REAL_APPEND = typed_writer.append_typed


def allowance(value):
    return json.dumps(asdict(value), sort_keys=True, separators=(",", ":")).encode()


@pytest.fixture
def disk(rig, monkeypatch):
    monkeypatch.setattr(typed_writer, "append_typed", REAL_APPEND)
    held = record.ProjectRecord("b" * 64)
    task = "a" * 64
    run = held.start_run(task, "tool_calls", "fu2-local", baseline_sha256="c" * 64)
    frame = session_frame.Frame(EventBoundary(held, task, run, hashlib.sha256(b"fu2").hexdigest(), "repair"),
                                rig.root, "Review routing", client="codex")

    def invoke(door="mcp"):
        with session_frame.use(frame), frame.entry("tool_review_patch", "d" * 64, "e" * 64):
            if door == "python":
                with control.reviewing("stop", rig.root, "HEAD", "Review routing"):
                    return rig.evaluate(rig.root)
            return review_reply.review(rig.root, base="HEAD", task="Review routing", requirements=[])

    return SimpleNamespace(host=rig, frame=frame, held=held, invoke=invoke,
        events=lambda: held.events(task=task, run=run))


def inject_failure(host, monkeypatch, stage, exception, end):
    ticks = [10.]
    original = trained_route.read
    monkeypatch.setattr(trained_route, "read", lambda path: original(path, clock=lambda: ticks[0]))

    def fail(*args, **kwargs):
        ticks[0] = end
        raise exception("scripted policy operation")

    if stage == "read":
        original_open = Path.open

        class Stream:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            read = staticmethod(fail)

        monkeypatch.setattr(Path, "open", lambda self, *args, **kwargs:
                            Stream() if self == host.path and args == ("rb",)
                            else original_open(self, *args, **kwargs))
    else:
        monkeypatch.setattr(trained_route, "json_value" if stage == "decode" else "valid", fail)


@pytest.mark.parametrize("stage", ["read", "decode", "validation"])
@pytest.mark.parametrize("end,reason", [(math.nextafter(11., -math.inf), "unreadable"),
    (11., "deadline"), (math.nextafter(11., math.inf), "deadline"), (9., "deadline")],
    ids=["just_before", "exact", "just_after", "backward"])
def test_exception_boundary(rig, monkeypatch, stage, end, reason):
    inject_failure(rig, monkeypatch, stage, TimeoutError, end)
    reply = rig.invoke(bound=True)
    assert route(reply) == dict(router="cold_rule", mode="fast", reason=reason)
    assert rig.observations[-1].budget.ceilings == FAST_REVIEW


@pytest.mark.parametrize("door", ["mcp", "python"])
@pytest.mark.parametrize("stage", ["read", "decode", "validation"])
@pytest.mark.parametrize("exception", [KeyboardInterrupt, asyncio.CancelledError], ids=["interrupt", "cancel"])
@pytest.mark.parametrize("end,reason", [(10.5, "unreadable"), (11., "deadline")], ids=["before", "exact"])
def test_baseexception_is_classified(disk, monkeypatch, door, stage, exception, end, reason):
    # LEAD NOTE 2026-12-09 (w2b-p2-fu review 2, precedence): a non-Exception BaseException outranks any Exception
    # and re-raises; a person's stop request is never turned into a reply or classified, so R2-F1 is not a finding.
    # The node keeps its id and fault injection and now asserts, on both doors: the stop re-raises as the same type;
    # no trained claim or mode route (routing_policy, signal_calibration, mode_selected) is recorded; every stored
    # byte outside the run's own workflow record (policy, calibration and allowance stores) is identical with the
    # same listing; and the workflow record is complete: the run chain only gains whole lines, the opened entry is
    # finished, and the only new files are the documented session index, its usage accounting and lock files.
    root = disk.host.root
    chain_path = disk.held.run_chain(disk.frame.boundary.task, disk.frame.boundary.run).path
    workflow = chain_path.parents[3].relative_to(root).as_posix() + "/"
    chain, session = chain_path.relative_to(root).as_posix(), workflow + "sessions/" + disk.frame.session_id

    def stored():
        return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None
                for p in sorted(root.rglob("*"))}

    before, events_before = stored(), {e.event_id for e in disk.events()}
    observations = len(disk.host.observations)
    inject_failure(disk.host, monkeypatch, stage, exception, end)
    with pytest.raises(exception) as stopped:
        disk.invoke(door)
    assert type(stopped.value) is exception, f"policy {stage}: the {reason} stop changed type"
    added = [e for e in disk.events() if e.event_id not in events_before]
    assert not [e.kind for e in added if e.kind in ("mode_selected", "routing_policy", "signal_calibration")]
    started = {e.event_id for e in added if e.kind == "entry_started"}
    assert started and started == {e.data["start_event"] for e in added if e.kind == "entry_finished"}
    assert len(disk.host.observations) == observations, "a stopped review must not evaluate"
    assert trained_route._ROUTE.get() is None
    after = stored()
    outside = lambda tree: {k: v for k, v in tree.items() if not k.startswith(workflow)}  # noqa: E731
    assert outside(after) == outside(before), "a store outside the run's record changed or gained a file"
    assert [k for k in before if after.get(k, b"") != before[k] and k != chain] == []
    assert after[chain].startswith(before[chain]) and after[chain].endswith(b"\n"), "run chain left half-written"
    new = sorted(set(after) - set(before))
    # restated (lead ruling, repair 2): the session store keeps one atomic state file inside the record
    assert set(new) <= {workflow + "sessions", *(session + tail for tail in (
        policy.SESSION_STATE, policy.SESSION_STATE + ".lock", "writer.lock"))}, new
    for name in (session + policy.SESSION_STATE,):
        if name in after:
            json.loads(after[name])


@pytest.mark.parametrize("fault", ["clock_raises", "clock_wrong_type"])
def test_exception_handler_clock_failure_stays_unreadable(rig, monkeypatch, fault):
    original = trained_route.read
    count = [0]

    def clock():
        count[0] += 1
        if count[0] == 1:
            return 10.
        if fault == "clock_raises":
            raise RuntimeError("clock failed")
        return object()

    monkeypatch.setattr(trained_route, "read", lambda path: original(path, clock=clock))
    monkeypatch.setattr(trained_route, "json_value", lambda *a, **k: (_ for _ in ()).throw(ValueError()))
    assert route(rig.invoke(bound=True)) == dict(router="cold_rule", mode="fast", reason="unreadable")


@pytest.mark.parametrize("door", ["mcp", "python"])
@pytest.mark.parametrize("end,reason", [(10.5, "unreadable"), (11., "deadline")], ids=["before", "exact"])
def test_policy_digest_exception_is_classified(disk, monkeypatch, door, end, reason):
    ticks = [10.]
    original = trained_route.read
    monkeypatch.setattr(trained_route, "read", lambda path: original(path, clock=lambda: ticks[0]))

    def digest_fails(raw):
        ticks[0] = end
        raise MemoryError("policy digest allocation failed")

    monkeypatch.setattr(trained_route, "sha256", digest_fails)
    reply = disk.invoke(door)
    assert route(reply) == dict(router="cold_rule", mode="fast", reason=reason), route(reply)


@pytest.mark.parametrize("door", ["mcp", "python"])
@pytest.mark.parametrize("mode", ["slow", "fast"])
def test_real_stored_mode_control(disk, door, mode):
    digest, _ = disk.host.mount(mode)
    reply = disk.invoke(door)
    assert route(reply) == dict(router="trained", mode=mode, reason="measured_cost", policy_sha256=digest)
    observed = disk.host.observations[-1]
    assert allowance(observed.budget.ceilings) == allowance(FAST_REVIEW if mode == "fast" else SLOW_REVIEW)
    selected = next(e for e in disk.events() if e.kind == "mode_selected")
    assert selected.event_id == observed.mode_result.event_id
    assert selected.data["invocation_id"] is not None


@pytest.mark.parametrize("door", ["mcp", "python"])
@pytest.mark.parametrize("fault", ["empty", "old", "session", "task", "run", "phase", "invocation",
    "mode", "policy", "schema", "duplicate", "truncate", "rewrite", "read_raises", "seq_collision"])
def test_final_ack_refusal_preserves_exact_allowance(disk, monkeypatch, door, fault):
    disk.host.mount("fast")
    old = None
    if fault == "old":
        assert route(disk.invoke(door))["router"] == "trained"
        previous = next(e for e in disk.events() if e.kind == "mode_selected")
        old = typed_writer.WriteResult("duplicate", event_id=previous.event_id, seq=previous.data["seq"])

    path = disk.held.run_chain(disk.frame.boundary.task, disk.frame.boundary.run).path
    events = disk.held.events

    def append(*args, **kwargs):
        if args[3] == "mode_selected" and fault in ("empty", "old"):
            return typed_writer.WriteResult("written") if fault == "empty" else old
        result = REAL_APPEND(*args, **kwargs)
        if args[3] != "mode_selected":
            return result
        if fault in ("truncate", "rewrite"):
            raw = path.read_bytes()
            path.write_bytes(raw[:-10] if fault == "truncate" else raw.replace(b'"mode": "fast"', b'"mode": "slow"'))
        elif fault == "read_raises":
            def broken(**kwargs):
                raise OSError("record unavailable after append")
            monkeypatch.setattr(disk.held, "events", broken)
        else:
            # A real write followed by the read's view of a replaced entry. Disk
            # integrity failures are covered separately by truncate/rewrite.
            def changed(**filters):
                found = list(events(**filters))
                index = next(i for i, e in enumerate(found) if e.event_id == result.event_id)
                event = found[index]
                if fault == "duplicate":
                    return (*found, event)
                if fault == "seq_collision":
                    data = dict(event.data)
                    return (*found, replace(event, event_id="f" * 64, data=data))
                values = vars(event).copy()
                values["data"] = dict(event.data)
                if fault in ("task", "run"):
                    values[fault] = "9" * (32 if fault == "run" else 64)
                else:
                    key = dict(session="session_id", phase="phase", invocation="invocation_id",
                               mode="mode", policy="policy_sha256", schema="router_kind")[fault]
                    values["data"][key] = {"phase": "observe", "mode": "slow", "schema": "bad"}.get(fault, "9" * 64)
                found[index] = SimpleNamespace(**values)
                return tuple(found)
            monkeypatch.setattr(disk.held, "events", changed)
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    reply = disk.invoke(door)
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded"), route(reply)
    observed = disk.host.observations[-1]
    assert allowance(observed.budget.ceilings) == allowance(SLOW_REVIEW)
    assert observed.mode_result is None
    assert observed.invoked is None
