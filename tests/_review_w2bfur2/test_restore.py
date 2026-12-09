"""Exact recovery and concurrency of the question-slot recovery sidecar."""
from pathlib import Path
import json
import threading

import pytest

from g6.harness import question_transport as qt, session_frame
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401
from tests.harness.test_stop_ask import Respondent

H = "a" * 64


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "question", candidate_event=H, pre_checkpoint_sha256=H)


class RestorationStream:
    """LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the direct-fallback write of used=1 is gone; restoring
    used=1 now faults the primary's restoration temporary stream (question_slots.json.tmp) instead."""

    def __init__(self, stream, fault):
        self.stream, self.fault = stream, fault

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return self.stream.__exit__(*exc)

    def write(self, data):
        return self.fault(self.stream, bytes(data))

    def __getattr__(self, name):
        return getattr(self.stream, name)


def test_partial_recovery_copy_does_not_destroy_the_previous_ledger(tmp_path, sink, monkeypatch):
    slot = tmp_path / qt.SLOTS
    restore = slot.with_name(slot.name + ".restore")
    previous = b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64 + b'", "pre": "' + b"8" * 64 + b'"} }\n'
    slot.write_bytes(previous)
    # LEAD NOTE 2026-12-09 (w2b fu r2, rulings 2-3): ruling (2) publishes the recovery copy through an atomic
    # temporary file, so the injected short write now faults that temporary copy (was: a direct write_bytes of
    # the .restore file). Every assertion below is unchanged.
    original_open = Path.open
    restore_copy = restore.with_name(restore.name + ".tmp")
    original_event = session_frame.write

    def no_dispatch(boundary, kind, data, **kwargs):
        if kind == "question_dispatched":
            return WriteResult("missing", missing=("append_failed",))
        return original_event(boundary, kind, data, **kwargs)

    class ShortCopy:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return self.stream.__exit__(*exc)

        def write(self, data):
            self.stream.write(data[:12])
            raise OSError(28, "injected short recovery-copy write")

        def __getattr__(self, name):
            return getattr(self.stream, name)

    def partial_copy(path, mode="r", *args, **kwargs):
        stream = original_open(path, mode, *args, **kwargs)
        return ShortCopy(stream) if path == restore_copy and "w" in mode else stream

    monkeypatch.setattr(session_frame, "write", no_dispatch)
    monkeypatch.setattr(Path, "open", partial_copy)
    with pytest.raises(OSError):
        send(sink[0], tmp_path)
    monkeypatch.setattr(Path, "open", original_open)
    # I/O works again: the next open must recover the exact old bytes, including pending.
    qt.used(tmp_path)
    assert slot.read_bytes() == previous, f"next open retained {slot.read_bytes()!r} instead of prior ledger"


def test_stale_restore_does_not_erase_a_real_answer_checkpoint(tmp_path, sink, monkeypatch):
    """An earlier accepted dispatch can publish after a second dispatch's failed rollback."""
    boundary, rows = sink
    slot = tmp_path / qt.SLOTS
    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the .restore path is no longer faulted here (see fail_replace).
    entered, release = threading.Event(), threading.Event()
    results, errors = [], []
    # Ordinary fixture-owned directory avoids Windows sandbox private-directory ACLs.
    (tmp_path / qt.ANSWERS).mkdir()

    class SlowAnswer:
        def ask(self, *args):
            entered.set()
            assert release.wait(4)
            return qt.Reply("answered", b"a real inert answer")

    qt.mount(SlowAnswer())
    original_event, original_open, original_replace = session_frame.write, Path.open, Path.replace
    temporary = slot.with_name(slot.name + ".tmp")
    refusing = False

    def fail_dispatch(boundary, kind, data, **kwargs):
        if refusing and kind == "question_dispatched":
            return WriteResult("missing", missing=("append_failed",))
        return original_event(boundary, kind, data, **kwargs)

    def fail_replace(path, target):
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the envelope cannot replace the primary; fault the
        # primary's fsynced restoration replace (question_slots.json.tmp -> question_slots.json) of used=1.
        if path == temporary and Path(target) == slot and json.loads(path.read_bytes()).get("used") == 1:
            raise OSError(5, "injected replacement failure")
        return original_replace(path, target)

    def partial(stream, data):
        # The new reservation is allowed. Only recovery of used=1 fails.
        if refusing and json.loads(data).get("used") == 1:
            return stream.write(data[:3])
        return stream.write(data)

    def fail_fallback(path, mode="r", *args, **kwargs):
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): short write on the restoration temporary stream.
        stream = original_open(path, mode, *args, **kwargs)
        return RestorationStream(stream, partial) if path == temporary and "w" in mode else stream

    def first():
        try:
            results.append(send(boundary, tmp_path))
        except BaseException as exc:
            errors.append(exc)

    worker = threading.Thread(target=first)
    monkeypatch.setattr(session_frame, "write", fail_dispatch)
    monkeypatch.setattr(Path, "replace", fail_replace)
    monkeypatch.setattr(Path, "open", fail_fallback)  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C).
    try:
        worker.start()
        assert entered.wait(2)
        refusing = True
        with pytest.raises(OSError):
            send(boundary, tmp_path)
        refusing = False
        monkeypatch.setattr(Path, "replace", original_replace)
        release.set()
        worker.join(3)
        assert not worker.is_alive() and not errors
        assert results[0].result == "answered" and results[0].answer_event
        legitimate = slot.read_bytes()
        assert json.loads(legitimate)["pending"]["answer_event"] == results[0].answer_event
        qt.used(tmp_path)
        assert slot.read_bytes() == legitimate, "stale .restore overwrote a newer real answer's pending checkpoint"
        assert qt.checkpoint(boundary, tmp_path, "b" * 64) == "changed"
    finally:
        release.set()
        worker.join(4)
        qt.mount(None)


def test_status_recovery_cannot_roll_back_a_newer_sent_slot(tmp_path, sink, monkeypatch):
    """A status reader caches the sidecar; a dispatch then recovers it and sends before that reader resumes."""
    boundary, rows = sink
    slot = tmp_path / qt.SLOTS
    restore = slot.with_name(slot.name + ".restore")
    respondent = Respondent(*(qt.Reply("not_stated") for _ in range(8)))
    qt.mount(respondent)
    original_event, original_open, original_replace, original_read = (
        session_frame.write, Path.open, Path.replace, Path.read_bytes)
    temporary = slot.with_name(slot.name + ".tmp")  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C).
    progressed, release = threading.Event(), threading.Event()
    observations, errors = [], []

    def read(path):
        content = original_read(path)
        if path == restore and threading.current_thread().name == "status-reader":
            progressed.set()
            assert release.wait(4)
        return content

    def status():
        try:
            observations.append(qt.used(tmp_path))
        except BaseException as exc:
            errors.append(exc)
        finally:
            progressed.set()  # The base has no recovery; it can finish without reading a sidecar.

    reader = threading.Thread(target=status, name="status-reader")
    try:
        assert send(boundary, tmp_path).status == "sent"

        def fail_dispatch(boundary, kind, data, **kwargs):
            if kind == "question_dispatched":
                return WriteResult("missing", missing=("append_failed",))
            return original_event(boundary, kind, data, **kwargs)

        def fail_replace(path, target):
            # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the envelope cannot replace the primary; fault the
            # primary's fsynced restoration replace (question_slots.json.tmp -> question_slots.json) of used=1.
            if path == temporary and Path(target) == slot and json.loads(original_read(path))["used"] == 1:
                raise OSError(5, "injected replacement failure")
            return original_replace(path, target)

        def failure(stream, data):
            if json.loads(data)["used"] == 1:
                raise OSError(28, "injected fallback failure")
            return stream.write(data)

        def fail_fallback(path, mode="r", *args, **kwargs):
            # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): failure on the restoration temporary stream.
            stream = original_open(path, mode, *args, **kwargs)
            return RestorationStream(stream, failure) if path == temporary and "w" in mode else stream

        # Leave the crash-recoverable state through the real failed dispatch path.
        with monkeypatch.context() as faults:
            faults.setattr(session_frame, "write", fail_dispatch)
            faults.setattr(Path, "replace", fail_replace)
            faults.setattr(Path, "open", fail_fallback)  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C).
            with pytest.raises(OSError):
                send(boundary, tmp_path)

        monkeypatch.setattr(Path, "read_bytes", read)
        reader.start()
        assert progressed.wait(2)
        # Dispatch has the mount lock; the status reader has already cached the old recovery bytes.
        assert send(boundary, tmp_path).status == "sent"
        release.set()
        reader.join(3)
        assert not reader.is_alive() and not errors
        for _ in range(3):
            send(boundary, tmp_path)
        assert len(respondent.calls) <= qt.MAX_QUESTIONS, (
            f"recovery reader reset a newer spent slot: {len(respondent.calls)} sends, "
            f"cap={qt.MAX_QUESTIONS}, reader={observations}, ledger={slot.read_bytes()!r}")
    finally:
        release.set()
        if reader.ident is not None:
            reader.join(4)
        qt.mount(None)
