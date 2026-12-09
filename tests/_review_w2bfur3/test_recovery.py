"""Crash cuts in the real dispatch rollback; production is loaded by run.py."""
import json
import threading
from pathlib import Path

import pytest

from g6.harness import question_transport as qt, session_frame
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "inert question", candidate_event=H, pre_checkpoint_sha256=H)


class ProcessCrash(BaseException):
    """Bypass exception cleanup to model abrupt process loss at a filesystem boundary."""


@pytest.mark.parametrize("fault", ["crash", "io_error"])
def test_recovery_remains_reopenable_after_backup_replaces_primary(tmp_path, sink, monkeypatch, fault):
    slot = tmp_path / qt.SLOTS
    restore = slot.with_name(slot.name + ".restore")
    previous = b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64 + b'", "pre": "' + b"8" * 64 + b'"} }\n'
    slot.write_bytes(previous)
    qt.mount(Respondent(qt.Reply("not_stated")))
    original_replace = Path.replace
    restored = False

    def replace(path, target):
        nonlocal restored
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the envelope cannot replace the primary; cut immediately
        # after the primary's fsynced restoration (question_slots.json.tmp -> question_slots.json) has replaced
        # the primary with the prior bytes, before its completed state is written.
        restoring = (path == slot.with_name(slot.name + ".tmp") and Path(target) == slot
                     and path.read_bytes() == previous)
        result = original_replace(path, target)
        if restoring:
            restored = True
            if fault == "crash":
                raise ProcessCrash("power lost after recovery rename, before completion marker")
        return result

    original_open = Path.open

    def open_file(path, mode="r", *args, **kwargs):
        if restored and path.name == qt.SLOTS + ".state.tmp" and "w" in mode:
            raise OSError(28, "completion-marker publication failed after recovery rename")
        return original_open(path, mode, *args, **kwargs)

    try:
        with monkeypatch.context() as faults:
            faults.setattr(session_frame, "write", lambda *a, **kw: WriteResult("missing", missing=("append_failed",)))
            faults.setattr(Path, "replace", replace)
            if fault == "io_error":
                faults.setattr(Path, "open", open_file)
            if fault == "crash":
                with pytest.raises(ProcessCrash):
                    send(sink[0], tmp_path)
            else:
                # The earlier revision has no separate marker to fail.
                try:
                    send(sink[0], tmp_path)
                except OSError:
                    pass
        assert restored and slot.read_bytes() == previous
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the owned backup envelope survives that cut (decoded and
        # bound to this session's own intent, as in ruling A).
        envelope = json.loads(restore.read_bytes())
        own = json.loads(slot.with_name(slot.name + ".intent").read_bytes())
        assert bytes.fromhex(envelope["payload"]) == previous
        assert (envelope["owner"], envelope["ledger_id"]) == (own["owner"], own["ledger_id"])
        observations = [qt.used(tmp_path) for _ in range(3)]
        assert observations == [1, 1, 1], f"intact restored ledger is permanently refused: {observations}"
        assert qt.checkpoint(sink[0], tmp_path, H) == "changed"
    finally:
        qt.mount(None)


def test_successful_reservation_preserves_published_pending_answer(tmp_path, sink):
    # A public dispatch actually publishes the answer; no synthetic recovery metadata.
    (tmp_path / qt.ANSWERS).mkdir()
    qt.mount(Respondent(qt.Reply("answered", b"inert answer"), qt.Reply("not_stated")))
    try:
        answered = send(sink[0], tmp_path)
        assert answered.result == "answered" and answered.answer_event
        slot = tmp_path / qt.SLOTS
        assert json.loads(slot.read_bytes())["pending"]["answer_event"] == answered.answer_event
        assert send(sink[0], tmp_path).status == "sent"
        assert qt.used(tmp_path) == 2
        assert qt.checkpoint(sink[0], tmp_path, "b" * 64) == "changed", "next successful reservation erased a committed pending answer"
        checkpoints = [r for r in sink[1] if r.kind == "answer_checkpoint"]
        assert checkpoints[-1].data["answer_event"] == answered.answer_event
    finally:
        qt.mount(None)


def test_unstarted_worker_survives_interrupted_rollback_backup(tmp_path, sink, monkeypatch):
    """A failed worker's compensating transaction must retain the original recovery evidence.

    Initial backup publication succeeds. Only the fresh backup made *after* the
    worker fails to start is interrupted; afterward all filesystem I/O works.
    """
    slot = tmp_path / qt.SLOTS
    previous = b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64 + b'", "pre": "' + b"8" * 64 + b'"} }\n'
    slot.write_bytes(previous)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    original_open = Path.open
    start_failed, copy_faulted = False, False

    def fail_start(self):
        nonlocal start_failed
        start_failed = True
        raise RuntimeError("no worker capacity")

    class ShortCopy:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def write(self, data):
            self.stream.write(data[:12])
            raise OSError(28, "interrupted recovery copy after worker start failed")

        def __getattr__(self, name):
            return getattr(self.stream, name)

    def open_file(path, mode="r", *args, **kwargs):
        nonlocal copy_faulted
        stream = original_open(path, mode, *args, **kwargs)
        if start_failed and path.name == qt.SLOTS + ".restore.tmp" and "w" in mode:
            copy_faulted = True
            return ShortCopy(stream)
        return stream

    try:
        with monkeypatch.context() as faults:
            faults.setattr(threading.Thread, "start", fail_start)
            faults.setattr(Path, "open", open_file)
            try:
                send(sink[0], tmp_path)
            except OSError:
                pass
        assert start_failed and not respondent.calls
        # LEAD NOTE 2026-12-09 (w2b fu2 r2, ruling 1): restore before cancel; the pre-open cancellation check moves to the existing check after the three recovery opens.
        if copy_faulted:  # Repair 2; the earlier revision never attempts this rollback.
            assert not [r for r in sink[1] if r.kind == "question_received"]
        observations = [qt.used(tmp_path) for _ in range(3)]
        assert observations == [1, 1, 1] and slot.read_bytes() == previous, (
            f"unstarted worker spent a slot after rollback I/O recovered: used={observations}, "
            f"copy_faulted={copy_faulted}, primary={slot.read_bytes()!r}")
        cancelled = [r for r in sink[1] if r.kind == "question_dispatch_cancelled"]
        assert len(cancelled) == 1 and cancelled[0].data["reason"] == "worker_not_started"
        assert not [r for r in sink[1] if r.kind == "question_received"]
    finally:
        qt.mount(None)
