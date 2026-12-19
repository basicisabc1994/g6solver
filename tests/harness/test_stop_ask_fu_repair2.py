# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair 2: recovery generations, complete backups, and unsent workers."""
import json
import threading
from pathlib import Path

import pytest

from g6.harness import question_transport as qt, session_frame
from g6.harness.workflow import typed_schema
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "question", candidate_event=H, pre_checkpoint_sha256=H)


def failed_rollback(folder, boundary, monkeypatch):
    """Leave the real recovery copy after both replacement and fallback fail."""
    slot = folder / qt.SLOTS
    original_replace, original_open, original_event = Path.replace, Path.open, session_frame.write
    temporary = slot.with_name(slot.name + ".tmp")

    def replace(path, target):
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the envelope cannot replace the primary; fault the
        # primary's fsynced restoration replace (question_slots.json.tmp -> question_slots.json) of used=1.
        if path == temporary and Path(target) == slot and json.loads(path.read_bytes())["used"] == 1:
            raise OSError("injected replacement failure")
        return original_replace(path, target)

    class PartialStream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return self.stream.__exit__(*exc)

        def write(self, data):
            if json.loads(data)["used"] == 1:
                return self.stream.write(bytes(data)[:3])
            return self.stream.write(data)

        def __getattr__(self, name):
            return getattr(self.stream, name)

    def write(path, mode="r", *args, **kwargs):
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the direct-fallback partial write is gone; the
        # restoration of used=1 is now a short write on the primary's restoration temporary stream.
        stream = original_open(path, mode, *args, **kwargs)
        return PartialStream(stream) if path == temporary and "w" in mode else stream

    def event(boundary, kind, data, **kw):
        if kind == "question_dispatched":
            return WriteResult("missing", missing=("append_failed",))
        return original_event(boundary, kind, data, **kw)

    with monkeypatch.context() as faults:
        faults.setattr(Path, "replace", replace)
        faults.setattr(Path, "open", write)  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): see write above.
        faults.setattr(session_frame, "write", event)
        with pytest.raises(OSError):
            send(boundary, folder)


def test_new_answer_wins_over_old_recovery(tmp_path, sink, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    results, errors = [], []
    (tmp_path / qt.ANSWERS).mkdir()

    class Answer:
        def ask(self, *args):
            entered.set()
            assert release.wait(4)
            return qt.Reply("answered", b"inert answer")

    def dispatch():
        try:
            results.append(send(sink[0], tmp_path))
        except BaseException as exc:
            errors.append(exc)

    qt.mount(Answer())
    worker = threading.Thread(target=dispatch)
    try:
        worker.start()
        assert entered.wait(2)
        failed_rollback(tmp_path, sink[0], monkeypatch)
        release.set()
        worker.join(3)
        assert not worker.is_alive() and not errors
        slot = tmp_path / qt.SLOTS
        legitimate = slot.read_bytes()
        assert json.loads(legitimate)["pending"]["answer_event"] == results[0].answer_event
        assert qt.used(tmp_path) == 1
        assert slot.read_bytes() == legitimate
        assert qt.checkpoint(sink[0], tmp_path, "b" * 64) == "changed"
    finally:
        release.set()
        worker.join(4)
        qt.mount(None)


def test_reader_cannot_reset_newer_spent_slots(tmp_path, sink, monkeypatch):
    respondent = Respondent(*(qt.Reply("not_stated") for _ in range(6)))
    qt.mount(respondent)
    progressed, release = threading.Event(), threading.Event()
    errors = []
    original_read = Path.read_bytes

    def read(path):
        data = original_read(path)
        if path.name == qt.SLOTS + ".restore" and threading.current_thread().name == "old-reader":
            progressed.set()
            assert release.wait(4)
        return data

    def status():
        try:
            qt.used(tmp_path)
        except BaseException as exc:
            errors.append(exc)

    reader = threading.Thread(target=status, name="old-reader")
    try:
        assert send(sink[0], tmp_path).status == "sent"
        failed_rollback(tmp_path, sink[0], monkeypatch)
        monkeypatch.setattr(Path, "read_bytes", read)
        reader.start()
        assert progressed.wait(2)
        assert send(sink[0], tmp_path).status == "sent"
        release.set()
        reader.join(3)
        assert not reader.is_alive() and not errors
        for _ in range(3):
            send(sink[0], tmp_path)
        assert len(respondent.calls) == 3
        assert qt.used(tmp_path) == 3
    finally:
        release.set()
        if reader.ident is not None:
            reader.join(4)
        qt.mount(None)


@pytest.mark.parametrize("bad", [b'{ "used": 1,', b'{"used": 0}', b'[]'])
def test_invalid_or_unbound_restore_keeps_primary(tmp_path, bad):
    slot = tmp_path / qt.SLOTS
    previous = b'{ "used": 2, "pending": {"retained": true} }\n'
    slot.write_bytes(previous)
    slot.with_name(slot.name + ".restore").write_bytes(bad)
    assert qt.used(tmp_path) == 2
    assert slot.read_bytes() == previous


def test_partial_backup_is_rejected_before_primary_changes(tmp_path, sink, monkeypatch):
    slot = tmp_path / qt.SLOTS
    restore = slot.with_name(slot.name + ".restore")
    previous = b'{ "used": 1, "pending": {"retained": true} }\n'
    slot.write_bytes(previous)
    original_write, original_replace = Path.write_bytes, Path.replace

    def write(path, data):
        if path == restore:
            original_write(path, data[:12])
            raise OSError("injected partial backup")
        return original_write(path, data)

    def replace(path, target):
        if Path(target) == restore:
            original_write(path, b'{ "used": 1,')
            raise OSError("injected incomplete temporary backup")
        return original_replace(path, target)

    def refuse(*args, **kw):
        return WriteResult("missing", missing=("append_failed",))

    with monkeypatch.context() as faults:
        faults.setattr(Path, "write_bytes", write)
        faults.setattr(Path, "replace", replace)
        faults.setattr(session_frame, "write", refuse)
        with pytest.raises(OSError):
            send(sink[0], tmp_path)
    assert qt.used(tmp_path) == 1
    assert slot.read_bytes() == previous


def test_worker_not_started_is_cancelled_and_slot_restored(tmp_path, sink, monkeypatch):
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)

    def exhausted(self):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(threading.Thread, "start", exhausted)
    try:
        result = send(sink[0], tmp_path)
        assert not respondent.calls
        sent = [r for r in sink[1] if r.kind == "question_dispatched"]
        cancelled = [r for r in sink[1] if r.kind == "question_dispatch_cancelled"]
        assert len(sent) == len(cancelled) == 1
        assert cancelled[0].data == {"dispatch_event": sent[0].event_id, "reason": "worker_not_started"}
        assert typed_schema.validate(cancelled[0].kind, dict(cancelled[0].data, w_version=1,
                                     session_id="b" * 64, seq=1, phase="repair")) == ()
        assert result.status == "unavailable"
        assert qt.used(tmp_path) == 0
        assert not [r for r in sink[1] if r.kind == "question_received"]
    finally:
        qt.mount(None)
