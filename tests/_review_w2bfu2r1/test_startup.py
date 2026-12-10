"""Startup ownership, request publication and correction recovery, on archived production."""
import hashlib  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling B): derives the expected record_id.
import json
import threading
from pathlib import Path

import pytest

from g6.harness import question_transport as qt, session_frame
from g6.harness import completion_loop as loop, control  # LEAD NOTE (w2b fu4 r1, 2026-12-10): Stop retry legs.
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_control_review import TASK  # LEAD NOTE (w2b fu4 r1, 2026-12-10): Stop retry legs.
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop  # LEAD NOTE (w2b fu4 r1, 2026-12-10): Stop retry legs.
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
OLD = (b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64
       + b'", "pre": "' + b"8" * 64 + b'"}, "extra": [7] }\n')


class ProcessCrash(BaseException):
    pass


def send(boundary, folder, before=None):
    return qt.dispatch(boundary, folder, "inert question", candidate_event=H,
                       pre_checkpoint_sha256=H, _before_dispatch=before)


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.mark.parametrize("suffix", ["restore.state", "restore"])
@pytest.mark.parametrize("armed", [False, True], ids=["original_injection", "after_worker_start"])
def test_cleanup_fault_is_armed_at_the_right_phase(tmp_path, sink, monkeypatch, suffix, armed):
    """Decide whether repair-1's DID NOT RAISE is a production bug or premature fault injection."""
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    worker_started = threading.Event()
    original_start, original_unlink = threading.Thread.start, Path.unlink
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    hit = []

    def start(worker):
        result = original_start(worker)
        worker_started.set()
        return result

    def unlink(path, *args, **kwargs):
        if path == slot.with_name(slot.name + "." + suffix) and (not armed or worker_started.is_set()):
            hit.append((worker_started.is_set(), path.exists()))
            raise OSError("injected cleanup failure")
        return original_unlink(path, *args, **kwargs)

    with monkeypatch.context() as faults:
        faults.setattr(threading.Thread, "start", start)
        faults.setattr(Path, "unlink", unlink)
        if armed:
            with pytest.raises(OSError, match="injected cleanup failure"):
                send(sink[0], tmp_path)
        else:
            # LEAD NOTE (w2b fu4 r1, 2026-12-10): the injected empty-cleanup OSError is retryable uncertainty
            # (RecoveryUnknown, stable code question_recovery_unknown), no longer a definitive cap_refused.
            with pytest.raises(qt.RecoveryUnknown, match="^question_recovery_unknown: injected cleanup failure$"):
                send(sink[0], tmp_path)
    if not armed:
        assert hit == [(False, False)] and not respondent.calls
        assert slot.read_bytes() == OLD
        # LEAD NOTE (w2b fu4 r1, 2026-12-10): nothing spent by the direct dispatch: no event, no slot.
        assert not sink[1]
        # LEAD NOTE (w2b fu4 r1, 2026-12-10): the same fault on a Stop's ask (the real Stop path, its
        # pending decision stood in) gives the unknown envelope, advances the durable retry count, spends nothing.
        pending_stop(tmp_path, sink[0], monkeypatch)
        with monkeypatch.context() as faults:
            faults.setattr(Path, "unlink", unlink)
            first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
        assert first.action == loop.STOP and first.code == "question_recovery_unknown"
        # LEAD NOTE 2026-12-10 (w2b fu5 r2, F3/Q4): this cleanup fault is a pre-spend transient (T15, not T9):
        # non-sticky and uncounted, so the durable retry count stays 0.
        assert control._load(tmp_path).get("recovery_failures", 0) == 0
        assert control._load(tmp_path).get("used", 0) == 0 and loop._load(tmp_path).get("check_repairs", 0) == 0
        assert not sink[1] and not respondent.calls and slot.read_bytes() == OLD
        # LEAD NOTE (w2b fu4 r1, 2026-12-10): the NEXT Stop retries; with the fault removed it asks once.
        second = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
        assert second.action == loop.CONTINUE and len(respondent.calls) == 1
        assert control._load(tmp_path).get("recovery_failures", 0) == 0 and control._load(tmp_path)["used"] == 1
        assert [r.data["action"] for r in sink[1] if r.kind == "control_decision"] == ["ask"]
        assert qt.used(tmp_path) == 2
    else:
        assert hit == [(True, True)]
        assert [qt.used(tmp_path) for _ in range(3)] == [2, 2, 2]
        ledger = json.loads(OLD)
        ledger["used"] = 2
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling B): the primary also records its record_id, the SHA-256 of
        # the initial legacy primary bytes; every original key and value is kept.
        ledger["record_id"] = hashlib.sha256(OLD).hexdigest()
        # LEAD NOTE 2026-12-09 (w2b fu3 r2, ruling 1): the primary records its transaction generation; exactly 1 here.
        ledger["generation"] = 1
        assert json.loads(slot.read_bytes()) == ledger
        assert not [r for r in sink[1] if r.kind == "question_dispatch_cancelled"]


@pytest.mark.parametrize("fault", [OSError, ProcessCrash], ids=["io_error", "crash"])
@pytest.mark.parametrize("cut", ["before_request", "after_temporary_copy", "before_request_rename"])
def test_failed_start_request_publication_cut_recovers(tmp_path, sink, monkeypatch, fault, cut):
    """The newly introduced rollback request itself is also a fallible atomic publication."""
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    original_open, original_replace, original_read = Path.open, Path.replace, Path.read_bytes
    failed_start = fired = False
    # LEAD NOTE 2026-12-09 (w2b fu2 r2, ruling 2): the cuts move to the new protocol's durable intent publication after the failed start (.intent.tmp write, temporary copy, intent rename).
    request_tmp = slot.with_name(slot.name + ".intent.tmp")

    def fail_start(worker):
        nonlocal failed_start
        failed_start = True
        raise RuntimeError("no worker capacity")

    def interrupt(point):
        nonlocal fired
        if failed_start and not fired and point == cut:
            fired = True
            raise fault("request publication cut: " + point)

    def open_file(path, mode="r", *args, **kwargs):
        if path == request_tmp and "w" in mode:
            interrupt("before_request")
        return original_open(path, mode, *args, **kwargs)

    def read(path):
        result = original_read(path)
        if path == request_tmp:
            interrupt("after_temporary_copy")
        return result

    def replace(path, target):
        if path == request_tmp:
            interrupt("before_request_rename")
        return original_replace(path, target)

    with monkeypatch.context() as faults:
        faults.setattr(threading.Thread, "start", fail_start)
        faults.setattr(Path, "open", open_file)
        faults.setattr(Path, "read_bytes", read)
        faults.setattr(Path, "replace", replace)
        try:
            send(sink[0], tmp_path)
        except (OSError, ProcessCrash):
            pass
    # LEAD NOTE 2026-12-09 (w2b fu2 r2, ruling 2): no skip path; a cut point never reached is a failure, and cancellation is checked after the three opens.
    assert fired, "cut point never reached: " + cut
    assert failed_start and not respondent.calls
    assert not [r for r in sink[1] if r.kind == "question_received"]
    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling A): the backup is an owned envelope; its decoded payload is
    # the same exact OLD bytes, bound to this session's own intent owner and ledger identity.
    envelope = json.loads(slot.with_name(slot.name + ".restore").read_bytes())
    own = json.loads(slot.with_name(slot.name + ".intent").read_bytes())
    assert bytes.fromhex(envelope["payload"]) == OLD
    assert (envelope["owner"], envelope["ledger_id"]) == (own["owner"], own["ledger_id"])
    observations = [qt.used(tmp_path) for _ in range(3)]
    assert observations == [1, 1, 1] and slot.read_bytes() == OLD, observations
    assert len([r for r in sink[1] if r.kind == "question_dispatch_cancelled"]) == 1


@pytest.mark.parametrize("fault", [OSError, ProcessCrash], ids=["io_error", "crash"])
def test_failed_start_first_ownership_publication_failure_recovers(tmp_path, sink, monkeypatch, fault):
    """Version-neutral: fault the first attempt to record failed-start ownership after cancellation."""
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    original_open = Path.open
    failed_start = fired = False

    def fail_start(worker):
        nonlocal failed_start
        failed_start = True
        raise RuntimeError("no worker capacity")

    def open_file(path, mode="r", *args, **kwargs):
        nonlocal fired
        if failed_start and not fired and path.name.endswith(".tmp") and "w" in mode:
            fired = True
            raise fault("first failed-start ownership publication failed")
        return original_open(path, mode, *args, **kwargs)

    with monkeypatch.context() as faults:
        faults.setattr(threading.Thread, "start", fail_start)
        faults.setattr(Path, "open", open_file)
        with pytest.raises(fault):
            send(sink[0], tmp_path)
    assert failed_start and fired and not respondent.calls
    assert not [r for r in sink[1] if r.kind == "question_received"]
    observations = [qt.used(tmp_path) for _ in range(3)]
    assert observations == [1, 1, 1] and slot.read_bytes() == OLD, observations
    # LEAD NOTE 2026-12-09 (w2b fu2 r2, ruling 1): restore before cancel; the cancellation count is checked after the three recovery opens.
    assert len([r for r in sink[1] if r.kind == "question_dispatch_cancelled"]) == 1


@pytest.mark.parametrize("failure", ["missing", "raise", "crash"], ids=["append_missing", "append_error", "crash_before_append"])
def test_failed_start_cancellation_is_retried_after_restore(tmp_path, sink, monkeypatch, failure):
    """A recorded ask succeeds; only its later cancellation fails (outside the double-append limit)."""
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    original_event, original_restore = session_frame.write, qt._restore_slots
    crashed = False
    asks = []

    def before(proceed):
        result = original_event(sink[0], "control_decision", {"action": "ask"})
        asks.append((proceed, result.status))
        return result.status == "written"

    def fail_start(worker):
        raise RuntimeError("no worker capacity")

    def event(boundary, kind, data, **kwargs):
        nonlocal crashed
        if kind == "question_dispatch_cancelled":
            if failure == "missing":
                return WriteResult("missing", missing=("append_failed",))
            if failure == "crash":
                crashed = True
                raise ProcessCrash("process stopped before cancellation append")
            raise OSError("cancellation append failed")
        return original_event(boundary, kind, data, **kwargs)

    def restore(path, previous):
        # A real process exit executes no finally body. Suppress the Python unwinder's
        # extra disk operations once the abrupt-exit cut has been reached.
        if not crashed:
            return original_restore(path, previous)

    with monkeypatch.context() as faults:
        faults.setattr(threading.Thread, "start", fail_start)
        faults.setattr(session_frame, "write", event)
        faults.setattr(qt, "_restore_slots", restore)
        with pytest.raises((OSError, ProcessCrash)):
            send(sink[0], tmp_path, before)
    assert asks == [(True, "written")] and not respondent.calls
    assert not [r for r in sink[1] if r.kind == "question_received"]
    observed = [qt.used(tmp_path) for _ in range(3)]
    assert observed == [1, 1, 1] and slot.read_bytes() == OLD, observed
    sent = [r for r in sink[1] if r.kind == "question_dispatched"]
    cancelled = [r for r in sink[1] if r.kind == "question_dispatch_cancelled"]
    assert len(cancelled) == 1 and cancelled[0].data == {
        "dispatch_event": sent[0].event_id, "reason": "worker_not_started"}, cancelled
