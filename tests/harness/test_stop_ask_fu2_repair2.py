# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair 2: a write-ahead start intent owns rollback and cancellation retries."""
import json
import os
import threading
from pathlib import Path

import pytest

from g6.harness import question_transport as qt, session_frame
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
OLD = (b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64
       + b'", "pre": "' + b"8" * 64 + b'"}, "extra": [7] }\n')


class ProcessCrash(BaseException):
    """An abrupt interruption bypasses ordinary error handlers."""


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "question", candidate_event=H, pre_checkpoint_sha256=H)


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.mark.parametrize("step", ["reservation", "request", "worker"])
def test_intent_precedes_start_side_effects(tmp_path, sink, monkeypatch, step):
    """A missing write-ahead owner must be caught before any irreversible start step."""
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    intent = slot.with_name(slot.name + ".intent")
    qt.mount(Respondent(qt.Reply("not_stated")))
    prepare, event = qt._prepare_slots, session_frame.write
    observed = []

    def check():
        assert intent.exists(), "start side effect has no durable intent"
        held = json.loads(intent.read_bytes())
        assert held["request_id"] and held["reservation"]["used"] == 2
        assert held["backup"] == slot.name + ".restore"
        assert held["step"] not in ("started", "cancelled")
        observed.append(held["step"])

    def reserve(path, previous):
        if step == "reservation":
            check()
        return prepare(path, previous)

    def publish(boundary, kind, data, **kwargs):
        if kind == "question_dispatched" and step == "request":
            check()
        return event(boundary, kind, data, **kwargs)

    def start(worker):
        if step == "worker":
            check()
        raise RuntimeError("worker unavailable")

    monkeypatch.setattr(qt, "_prepare_slots", reserve)
    monkeypatch.setattr(session_frame, "write", publish)
    monkeypatch.setattr(threading.Thread, "start", start)
    assert send(sink[0], tmp_path).status == "unavailable"
    assert observed
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert slot.read_bytes() == OLD


@pytest.mark.parametrize("fault", [OSError, ProcessCrash], ids=["io_error", "crash"])
@pytest.mark.parametrize("cut", ["before_reserve", "after_reserve", "before_request", "after_request", "before_start"])
def test_unconfirmed_step_cuts_restore_exact_bytes(tmp_path, sink, monkeypatch, cut, fault):
    """Each failed start step must leave a replayable owner and preserve all prior fields."""
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    prepare, event = qt._prepare_slots, session_frame.write
    fired = False

    def interrupt(point):
        nonlocal fired
        if point == cut:
            fired = True
            raise fault("cut " + point)

    def reserve(path, previous):
        interrupt("before_reserve")
        result = prepare(path, previous)
        interrupt("after_reserve")
        return result

    def publish(boundary, kind, data, **kwargs):
        if kind == "question_dispatched":
            interrupt("before_request")
        result = event(boundary, kind, data, **kwargs)
        if kind == "question_dispatched":
            interrupt("after_request")
        return result

    def start(worker):
        interrupt("before_start")
        raise RuntimeError("worker unavailable")

    with monkeypatch.context() as failures:
        failures.setattr(qt, "_prepare_slots", reserve)
        failures.setattr(session_frame, "write", publish)
        failures.setattr(threading.Thread, "start", start)
        try:
            send(sink[0], tmp_path)
        except (OSError, ProcessCrash):
            pass
    assert fired and not respondent.calls
    assert not [row for row in sink[1] if row.kind == "question_received"]
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert slot.read_bytes() == OLD
    assert not slot.with_name(slot.name + ".intent").exists()


@pytest.mark.parametrize("failure", ["missing", "error", "crash", "after_append"])
def test_cancellation_retries_with_one_request_identity(tmp_path, sink, monkeypatch, failure):
    """Losing the correction or its acknowledgement must leave one durable cancellation."""
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    intent = slot.with_name(slot.name + ".intent")
    backup = slot.with_name(slot.name + ".restore")
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    event = session_frame.write
    receipts, attempts = {}, []
    failing = True

    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling A): the backup is an owned envelope; return its decoded payload
    # after checking its owner and ledger identity match this session's own intent.
    def own_backup():
        envelope, own = json.loads(backup.read_bytes()), json.loads(intent.read_bytes())
        assert (envelope["owner"], envelope["ledger_id"]) == (own["owner"], own["ledger_id"])
        return bytes.fromhex(envelope["payload"])

    def publish(boundary, kind, data, **kwargs):
        if kind != "question_dispatch_cancelled":
            return event(boundary, kind, data, **kwargs)
        assert slot.read_bytes() == OLD, "restore must precede cancellation"
        assert intent.exists() and own_backup() == OLD
        identity = kwargs.get("occurrence_id")
        assert identity, "cancellation retries need a stable request identity"
        attempts.append(identity)
        if identity in receipts:
            if failing and failure == "after_append":
                raise ProcessCrash("duplicate acknowledgement lost")
            return receipts[identity]
        if failing and failure == "missing":
            return WriteResult("missing", missing=("append_failed",))
        if failing and failure in ("error", "crash"):
            raise (OSError if failure == "error" else ProcessCrash)("cancellation failed")
        receipts[identity] = event(boundary, kind, data, **kwargs)
        if failing:
            raise ProcessCrash("cancellation durable, acknowledgement lost")
        return receipts[identity]

    def start(worker):
        raise RuntimeError("worker unavailable")

    monkeypatch.setattr(session_frame, "write", publish)
    with monkeypatch.context() as failures:
        failures.setattr(threading.Thread, "start", start)
        with pytest.raises((OSError, ProcessCrash)):
            send(sink[0], tmp_path)
    assert intent.exists() and own_backup() == OLD
    for _ in range(2):
        try:
            qt.used(tmp_path)
        except ProcessCrash:
            pass
        assert intent.exists() and own_backup() == OLD
    failing = False
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert len(set(attempts)) == 1 and len(attempts) >= 2
    assert len([row for row in sink[1] if row.kind == "question_dispatch_cancelled"]) == 1
    assert slot.read_bytes() == OLD and not intent.exists() and not backup.exists()
    assert not respondent.calls


@pytest.mark.parametrize("started", [False, True])
def test_terminal_intent_precedes_backup_cleanup_and_is_cleared_last(tmp_path, sink, monkeypatch, started):
    """A cleanup error after confirmed startup must never refund the worker's slot."""
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    intent = slot.with_name(slot.name + ".intent")
    backup = slot.with_name(slot.name + ".restore")
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    unlink, replace = Path.unlink, Path.replace
    order = []

    def remove(path, *args, **kwargs):
        if path in (backup, intent) and path.exists():
            held = json.loads(intent.read_bytes())
            assert held["step"] == ("started" if started else "cancelled")
            order.append(path.name)
            if path == backup:
                raise ProcessCrash("terminal cleanup cut")
        return unlink(path, *args, **kwargs)

    def consume(path, target):
        if path == backup:
            remove(path)
        return replace(path, target)

    def start(worker):
        raise RuntimeError("worker unavailable")

    with monkeypatch.context() as failures:
        failures.setattr(Path, "unlink", remove)
        failures.setattr(Path, "replace", consume)
        if not started:
            failures.setattr(threading.Thread, "start", start)
        with pytest.raises(ProcessCrash, match="terminal cleanup cut"):
            send(sink[0], tmp_path)
    assert order == [backup.name] and backup.exists() and intent.exists()
    def finish(path, *args, **kwargs):
        if path == intent:
            assert not backup.exists(), "intent was cleared before backup cleanup"
            order.append(path.name)
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as observation:
        observation.setattr(Path, "unlink", finish)
        assert [qt.used(tmp_path) for _ in range(3)] == ([2] * 3 if started else [1] * 3)
    assert order[-1] == intent.name
    assert not intent.exists() and not backup.exists()
    if started:
        assert json.loads(slot.read_bytes())["used"] == 2
        assert not [row for row in sink[1] if row.kind == "question_dispatch_cancelled"]
    else:
        assert slot.read_bytes() == OLD and not respondent.calls


@pytest.mark.parametrize("fault", [OSError, ProcessCrash], ids=["io_error", "crash"])
@pytest.mark.parametrize("after", [False, True], ids=["before_publication", "after_publication"])
@pytest.mark.parametrize("step", ["intent", "reserved", "publishing", "published", "starting", "started"])
def test_each_intent_advance_is_replayable(tmp_path, sink, monkeypatch, step, after, fault):
    """An interrupted step advance must use its last durable state, including start confirmation."""
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    atomic = qt._atomic_slot_file
    fired = False

    def publish(path, data):
        nonlocal fired
        selected = path.name == qt.SLOTS + ".intent" and json.loads(data)["step"] == step and not fired
        if selected and not after:
            fired = True
            raise fault("intent publication cut")
        result = atomic(path, data)
        if selected:
            fired = True
            raise fault("intent acknowledgement cut")
        return result

    with monkeypatch.context() as failures:
        failures.setattr(qt, "_atomic_slot_file", publish)
        with pytest.raises(fault):
            send(sink[0], tmp_path)
    assert fired
    confirmed = step == "started" and after
    assert [qt.used(tmp_path) for _ in range(3)] == ([2] * 3 if confirmed else [1] * 3)
    if confirmed:
        assert not [row for row in sink[1] if row.kind == "question_dispatch_cancelled"]
    else:
        assert slot.read_bytes() == OLD and not respondent.calls
    assert not [row for row in sink[1] if row.kind == "question_received"]


def test_durable_cancelled_intent_cannot_replace_a_newer_generation(tmp_path, sink, monkeypatch):
    """Replaying an earlier terminal intent and backup must not resurrect its old pending answer."""
    slot = tmp_path / qt.SLOTS
    intent = slot.with_name(slot.name + ".intent")
    backup = slot.with_name(slot.name + ".restore")
    slot.write_bytes(OLD)
    qt.mount(Respondent(qt.Reply("not_stated")))

    def interrupt(*args):
        raise ProcessCrash("terminal cleanup interrupted")

    def start(worker):
        raise RuntimeError("worker unavailable")

    with monkeypatch.context() as failures:
        failures.setattr(qt, "_clean_start", interrupt)
        failures.setattr(threading.Thread, "start", start)
        with pytest.raises(ProcessCrash):
            send(sink[0], tmp_path)
    old_intent, old_backup = intent.read_bytes(), backup.read_bytes()
    assert qt.used(tmp_path) == 1
    assert qt.checkpoint(sink[0], tmp_path, H) == "changed"
    assert send(sink[0], tmp_path).ordinal == 2
    newer = slot.read_bytes()
    intent.write_bytes(old_intent)
    backup.write_bytes(old_backup)
    assert [qt.used(tmp_path) for _ in range(3)] == [2, 2, 2]
    assert slot.read_bytes() == newer


@pytest.mark.parametrize("cut", ["before_cancel", "after_cancel", "after_request"])
def test_real_event_ledger_retries_without_a_live_boundary(tmp_path, monkeypatch, cut):
    """Restart recovery must reconstruct attribution and deduplicate an acknowledged or lost append."""
    from g6.harness.workflow import record
    from g6.harness.workflow_boundary import EventBoundary

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    held = record.ProjectRecord("b" * 64)
    run = held.start_run("c" * 64, "tool_calls", "start-intent-regression", baseline_sha256=H)
    boundary = EventBoundary(held, "c" * 64, run, "d" * 64, "repair")
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    event, recover = session_frame.write, qt._recover_start
    crashed = False

    def publish(boundary, kind, data, **kwargs):
        nonlocal crashed
        if kind == "question_dispatch_cancelled" and cut == "before_cancel":
            crashed = True
            raise ProcessCrash("before cancellation append")
        result = event(boundary, kind, data, **kwargs)
        assert result.status in ("written", "duplicate"), result
        if ((kind == "question_dispatch_cancelled" and cut == "after_cancel")
                or (kind == "question_dispatched" and cut == "after_request")):
            crashed = True
            raise ProcessCrash("after durable event append")
        return result

    def no_unwinder_recovery(path):
        if not crashed:
            return recover(path)

    def start(worker):
        raise RuntimeError("worker unavailable")

    with monkeypatch.context() as failures:
        failures.setattr(session_frame, "write", publish)
        failures.setattr(threading.Thread, "start", start)
        failures.setattr(qt, "_recover_start", no_unwinder_recovery)
        with pytest.raises(ProcessCrash):
            send(boundary, tmp_path)
    assert crashed
    qt._START_BOUNDARIES.pop(slot, None)  # A reopened process has no live observer cache.
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert slot.read_bytes() == OLD and not respondent.calls
    rows = held.events(task=boundary.task)
    sent = [row for row in rows if row.kind == "question_dispatched"]
    cancelled = [row for row in rows if row.kind == "question_dispatch_cancelled"]
    assert len(sent) == len(cancelled) == 1
    assert cancelled[0].data["dispatch_event"] == sent[0].event_id
    assert not [row for row in rows if row.kind == "question_received"]


@pytest.mark.parametrize("absent", [False, True])
@pytest.mark.parametrize("fault", [OSError, ProcessCrash], ids=["io_error", "crash"])
def test_every_intent_recovery_io_cut_reopens_exact_bytes(tmp_path, sink, monkeypatch, absent, fault):
    """Fault the intent replay itself, including correction acknowledgement and terminal cleanup."""
    qt.mount(Respondent(qt.Reply("not_stated")))
    event = session_frame.write
    receipts = {}

    def idempotent(boundary, kind, data, **kwargs):
        identity = (kind, kwargs.get("occurrence_id"))
        if identity not in receipts:
            receipts[identity] = event(boundary, kind, data, **kwargs)
        return receipts[identity]

    monkeypatch.setattr(session_frame, "write", idempotent)

    def seed(name):
        folder = tmp_path / name
        folder.mkdir()
        slot = folder / qt.SLOTS
        if not absent:
            slot.write_bytes(OLD)

        def start(worker):
            raise RuntimeError("worker unavailable")

        with monkeypatch.context() as crash:
            crash.setattr(threading.Thread, "start", start)
            crash.setattr(qt, "_recover_start", lambda path: None)
            send(sink[0], folder)
        assert slot.with_name(slot.name + ".intent").exists()
        return folder, slot

    def recover(folder, cut):
        operations = []
        fired = False
        originals = {name: getattr(Path, name) for name in ("read_bytes", "write_bytes", "replace", "unlink")}
        atomic, fsync, append = qt._atomic_slot_file, os.fsync, session_frame.write

        def invoke(label, action):
            nonlocal fired
            operations.append("before " + label)
            if cut == len(operations) - 1:
                fired = True
                raise fault(label)
            result = action()
            operations.append("after " + label)
            if cut == len(operations) - 1:
                fired = True
                raise fault(label)
            return result

        def wrap(name):
            def action(path, *args, **kwargs):
                return invoke(name + " " + path.name, lambda: originals[name](path, *args, **kwargs))
            return action

        with monkeypatch.context() as failures:
            for name in originals:
                failures.setattr(Path, name, wrap(name))
            failures.setattr(qt, "_atomic_slot_file", lambda path, data:
                invoke("atomic " + path.name, lambda: atomic(path, data)))
            failures.setattr(os, "fsync", lambda fd: invoke("fsync", lambda: fsync(fd)))
            failures.setattr(session_frame, "write", lambda *args, **kwargs:
                invoke("event append", lambda: append(*args, **kwargs)))
            try:
                qt.used(folder)
            except (OSError, ProcessCrash):
                if cut is None:
                    raise
        return operations, fired

    folder, _ = seed("baseline")
    operations, _ = recover(folder, None)
    for index, label in enumerate(operations):
        folder, slot = seed("cut" + str(index))
        _, fired = recover(folder, index)
        assert fired, (index, label)
        assert [qt.used(folder) for _ in range(3)] == ([0] * 3 if absent else [1] * 3), (index, label)
        assert not slot.exists() if absent else slot.read_bytes() == OLD
        assert not slot.with_name(slot.name + ".intent").exists()
    cancellations = [row for row in sink[1] if row.kind == "question_dispatch_cancelled"]
    assert len({row.data["dispatch_event"] for row in cancellations}) == len(cancellations) == len(operations) + 1


# LEAD NOTE 2026-12-09 (w2b fu2 r2, ruling 4): Discover and cut real startup writes from public dispatch through intent clear.
@pytest.mark.parametrize("mode", ["present", "absent", "fallback"])
@pytest.mark.parametrize("fault", [OSError, ProcessCrash], ids=["io_error", "crash"])
def test_every_start_protocol_write_cut_recovers(tmp_path, monkeypatch, mode, fault):
    """A missing owner, early cleanup, or lost event acknowledgement must not spend a failed start's slot.

    Discover writes by observing actual writable opens, stream writes/flushes, fsyncs,
    replacements and removals in the question folder. Event publications use the real
    typed ledger, observed at its append boundary (its internal storage is a separate
    protocol). The step observer labels I/O; it does not supply the enumeration.
    """
    from g6.harness.workflow import record
    from g6.harness.workflow_boundary import EventBoundary

    original_open, original_replace, original_unlink = Path.open, Path.replace, Path.unlink
    original_fsync, original_event = os.fsync, session_frame.write
    original_advance, original_recover = qt._write_start, qt._recover_start

    def exercise(name, cut):
        folder = tmp_path / name
        folder.mkdir()
        monkeypatch.setenv("G6_HOME", str(tmp_path / (name + "-home")))
        monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
        held = record.ProjectRecord("b" * 64)
        run = held.start_run("c" * 64, "tool_calls", "start-write-cuts", baseline_sha256=H)
        boundary = EventBoundary(held, "c" * 64, run, "d" * 64, "repair")
        slot = folder / qt.SLOTS
        if mode != "absent":
            slot.write_bytes(OLD)
        respondent = Respondent(qt.Reply("not_stated"))
        qt.mount(respondent)
        operations, advances, descriptors = [], set(), {}
        fired = start_failed = False
        advancing = ""
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): fallback mode arms one transient primary restoration failure.
        transient = mode == "fallback"

        def point(label):
            nonlocal fired
            operations.append(label)
            if not fired and cut == len(operations) - 1:
                fired = True
                raise fault("start protocol cut: " + repr(label))

        def invoke(label, action, abandon=None):
            point(("before", advancing, label))
            result = action()
            try:
                point(("after", advancing, label))
            except BaseException:
                if abandon is not None:
                    abandon(result)  # An interrupted open must not leak its real handle.
                raise
            return result

        class Stream:
            def __init__(self, stream, path):
                self.stream, self.path = stream, path
                descriptors[stream.fileno()] = path.name

            def __enter__(self):
                self.stream.__enter__()
                return self

            def __exit__(self, *args):
                descriptors.pop(self.stream.fileno())
                return self.stream.__exit__(*args)

            def __getattr__(self, key):
                return getattr(self.stream, key)

            def write(self, data):
                return invoke("write " + self.path.name, lambda: self.stream.write(data))

            def flush(self):
                return invoke("flush " + self.path.name, self.stream.flush)

        def open_file(path, mode="r", *args, **kwargs):
            if path.parent != folder or not any(flag in mode for flag in "wax+"):
                return original_open(path, mode, *args, **kwargs)
            stream = invoke("open " + path.name + " " + mode,
                            lambda: original_open(path, mode, *args, **kwargs),
                            abandon=lambda opened: opened.close())
            return Stream(stream, path)

        def replace(path, target):
            if path.parent != folder and Path(target).parent != folder:
                return original_replace(path, target)

            def action():
                nonlocal transient
                # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the envelope can no longer replace the primary;
                # fail the primary's first fsynced restoration (question_slots.json.tmp -> question_slots.json,
                # armed only while that temporary holds the exact prior bytes) once, instead.
                if (transient and path == slot.with_name(slot.name + ".tmp") and Path(target) == slot
                        and path.read_bytes() == OLD):
                    transient = False
                    raise OSError("transient primary restoration failure")
                return original_replace(path, target)

            return invoke("replace " + path.name + " -> " + Path(target).name, action)

        def unlink(path, *args, **kwargs):
            if path.parent != folder or not path.exists():
                return original_unlink(path, *args, **kwargs)
            return invoke("unlink " + path.name, lambda: original_unlink(path, *args, **kwargs))

        def fsync(fd):
            if fd not in descriptors:
                return original_fsync(fd)
            return invoke("fsync " + descriptors[fd], lambda: original_fsync(fd))

        def publish(boundary, kind, data, **kwargs):
            if kind == "question_dispatch_cancelled":
                assert not slot.exists() if mode == "absent" else slot.read_bytes() == OLD
                # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling A): decode the owned envelope at the cancellation append
                # and bind it to this session's intent; exact-primary and step==restored controls are kept.
                envelope = json.loads(slot.with_name(slot.name + ".restore").read_bytes())
                own = json.loads(slot.with_name(slot.name + ".intent").read_bytes())
                assert bytes.fromhex(envelope["payload"]) == (b"" if mode == "absent" else OLD)
                assert (envelope["owner"], envelope["ledger_id"]) == (own["owner"], own["ledger_id"])
                assert json.loads(slot.with_name(slot.name + ".intent").read_bytes())["step"] == "restored"
            return invoke("event " + kind, lambda: original_event(boundary, kind, data, **kwargs))

        def advance(path, intent, step):
            nonlocal advancing
            previous, advancing = advancing, step
            advances.add(step)
            try:
                return original_advance(path, intent, step)
            finally:
                advancing = previous

        def recover(path):
            # A process exit cannot run dispatch's compensating finally body.
            if not (fired and fault is ProcessCrash):
                return original_recover(path)

        def start(worker):
            nonlocal start_failed
            start_failed = True
            raise RuntimeError("worker unavailable")

        with monkeypatch.context() as instrumentation:
            instrumentation.setattr(Path, "open", open_file)
            instrumentation.setattr(Path, "replace", replace)
            instrumentation.setattr(Path, "unlink", unlink)
            instrumentation.setattr(os, "fsync", fsync)
            instrumentation.setattr(session_frame, "write", publish)
            instrumentation.setattr(qt, "_write_start", advance)
            instrumentation.setattr(qt, "_recover_start", recover)
            instrumentation.setattr(threading.Thread, "start", start)
            try:
                result = send(boundary, folder)
                assert result.status == "unavailable"
            except (OSError, ProcessCrash) as error:
                # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): only the armed transient failure may surface uncut.
                if cut is None and error.args != ("transient primary restoration failure",):
                    raise
            if mode == "fallback" and not (fired and fault is ProcessCrash):
                # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the retry control. The next open retries the
                # restoration inside the same instrumentation, so its writes are enumerated and cut, too.
                try:
                    retried = qt.used(folder)
                except (OSError, ProcessCrash):
                    if cut is None:
                        raise
                else:
                    if cut is None:
                        assert not transient and retried == 1

        if cut is None:
            assert start_failed and not fired
        else:
            assert fired, (cut, operations)
        # Restore first; count corrections only after all three recovery opens.
        assert [qt.used(folder) for _ in range(3)] == ([0] * 3 if mode == "absent" else [1] * 3)
        assert not slot.exists() if mode == "absent" else slot.read_bytes() == OLD
        assert not slot.with_name(slot.name + ".intent").exists()
        assert not slot.with_name(slot.name + ".restore").exists()
        assert not slot.with_name(slot.name + ".restore.state").exists()
        assert not respondent.calls
        rows = held.events(task=boundary.task)
        sent = [row for row in rows if row.kind == "question_dispatched"]
        cancelled = [row for row in rows if row.kind == "question_dispatch_cancelled"]
        assert not [row for row in rows if row.kind == "question_received"]
        # Before request publication there is no event to cancel. Every actual
        # request, including one with a lost acknowledgement, needs exactly one.
        assert len(cancelled) == len(sent) <= 1
        if cut is None:
            assert len(sent) == len(cancelled) == 1
        if sent:
            assert cancelled[0].data["dispatch_event"] == sent[0].event_id
            assert cancelled[0].data["reason"] in ("decision_unrecorded", "worker_not_started")
        return operations, advances

    operations, advances = exercise("baseline", None)
    assert advances == {"intent", "reserved", "publishing", "published", "starting", "restored", "cancelled"}
    # Minimum semantic controls accompany discovery: removing an entire protocol
    # step must fail even when there would otherwise be fewer writes to enumerate.
    labels = {label for _, _, label in operations}
    assert {"event question_dispatched", "event question_dispatch_cancelled",
            "write " + qt.SLOTS, "write " + qt.SLOTS + ".restore.tmp",
            "unlink " + qt.SLOTS + ".intent"} <= labels
    for step in advances:
        assert ("before", step, "write " + qt.SLOTS + ".intent.tmp") in operations
        assert ("after", step, "replace " + qt.SLOTS + ".intent.tmp -> " + qt.SLOTS + ".intent") in operations
    if mode == "fallback":
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): replaces the removed direct-write fallback's
        # `open question_slots.json r+b` control: the first primary restoration replace fails (no "after")
        # and the retry's restoration completes before the terminal restoration.
        restoring = [phase for phase, _, label in operations if label == "replace " + qt.SLOTS + ".tmp -> " + qt.SLOTS]
        assert restoring == ["before", "before", "after", "before", "after"]
    covered = set()
    for index, label in enumerate(operations):
        trace, _ = exercise("cut" + str(index), index)
        assert trace[:index + 1] == operations[:index + 1], (index, label, trace)
        covered.add(index)
    assert covered == set(range(len(operations))), "a discovered durable-write boundary has no cut test"
    print(f"Exercised {len(covered)} start protocol write cuts: {mode}, {fault.__name__}")
