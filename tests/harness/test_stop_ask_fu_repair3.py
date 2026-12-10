# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair 3: recovery cuts, retained rollback evidence, and pending checkpoints."""
import hashlib  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling B): derives the expected record_id.
import json
import threading
from pathlib import Path

import pytest

from g6.harness import question_transport as qt, session_frame
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
OLD = b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64 + b'", "pre": "' + b"8" * 64 + b'"}, "extra": [7] }\n'


class ProcessCrash(BaseException):
    """An abrupt exit bypasses ordinary exception cleanup."""


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "question", candidate_event=H, pre_checkpoint_sha256=H)


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.mark.parametrize("fault", [ProcessCrash, OSError], ids=["crash", "io_error"])
@pytest.mark.parametrize("cut", ["before_primary", "after_primary", "before_marker", "after_marker",
                                "before_consume", "after_consume"])
def test_recovery_cuts_preserve_exact_reopenable_ledger(tmp_path, sink, monkeypatch, cut, fault):
    """Consuming the backup early or completing before restoring loses recovery at these cuts."""
    slot = tmp_path / qt.SLOTS
    restore = slot.with_name(slot.name + ".restore")
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))  # LEAD NOTE 2026-12-10: kept to assert nothing was sent.
    qt.mount(respondent)
    original_replace, original_mark = Path.replace, qt._mark_slots
    original_clean = qt._clean_start  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): see clean below.
    recovering = fired = consuming = False
    consume_state = None

    def interrupt(point):
        nonlocal fired
        if recovering and cut == point and not fired:
            fired = True
            raise fault("injected recovery cut: " + point)

    def refuse(*args, **kwargs):
        nonlocal recovering
        recovering = True
        return WriteResult("missing", missing=("append_failed",))

    def mark(path, state):
        if not state["mid_write"]:
            interrupt("before_marker")
        result = original_mark(path, state)
        if not state["mid_write"]:
            interrupt("after_marker")
        return result

    def clean(path, intent):
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the terminal (consuming) restoration of the primary
        # from the retained envelope runs here, before the envelope is discarded.
        nonlocal consuming
        consuming = True
        try:
            return original_clean(path, intent)
        finally:
            consuming = False

    def replace(path, target):
        nonlocal consume_state
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the envelope cannot replace the primary, so the
        # historical consume cuts (source == .restore) move to the primary's fsynced terminal restoration
        # replace (question_slots.json.tmp -> question_slots.json) during the consuming cleanup.
        restoring = path == slot.with_name(slot.name + ".tmp") and Path(target) == slot
        if path == slot.with_name(slot.name + ".tmp"):
            interrupt("before_primary")
        if restoring and consuming:
            consume_state = qt._slot_state(slot)
            interrupt("before_consume")
        result = original_replace(path, target)
        if path == slot.with_name(slot.name + ".tmp"):
            interrupt("after_primary")
        if restoring and consuming:
            interrupt("after_consume")
        return result

    with monkeypatch.context() as faults:
        faults.setattr(session_frame, "write", refuse)
        faults.setattr(Path, "replace", replace)
        faults.setattr(qt, "_mark_slots", mark)
        faults.setattr(qt, "_clean_start", clean)  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): see clean.
        try:
            send(sink[0], tmp_path)
        except (ProcessCrash, OSError):
            pass
    assert fired, "the recovery cut must be exercised"
    fallback_done = fault is OSError and cut in ("before_primary", "after_primary")
    if fallback_done:
        # LEAD NOTE 2026-12-10 (w2b fu4 r1 completion, fallback first): an OSError primary cut now completes
        # recovery through the fallback in the same call, which consumes the envelope; the outcome is checked.
        assert not restore.exists()
        assert not respondent.calls
    if cut != "after_consume" and not (fault is OSError and cut == "before_consume") and not fallback_done:
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling A): decode the owned envelope (same exact OLD bytes) and
        # bind it to this session's own intent.
        envelope = json.loads(restore.read_bytes())
        own = json.loads(slot.with_name(slot.name + ".intent").read_bytes())
        assert bytes.fromhex(envelope["payload"]) == OLD
        assert (envelope["owner"], envelope["ledger_id"]) == (own["owner"], own["ledger_id"])
    if cut in ("before_consume", "after_consume"):
        assert consume_state["mid_write"] is False
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert slot.read_bytes() == OLD
    assert qt.checkpoint(sink[0], tmp_path, H) == "changed"


@pytest.mark.parametrize("fault", [ProcessCrash, OSError], ids=["crash", "io_error"])
def test_failed_worker_retains_backup_during_rollback_copy(tmp_path, sink, monkeypatch, fault):
    """Deleting the reservation backup before startup strands used=2 on a failed refresh."""
    slot = tmp_path / qt.SLOTS
    restore = slot.with_name(slot.name + ".restore")
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    original_open = Path.open
    start_failed = copy_failed = False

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
            nonlocal copy_failed
            if bytes(data) != OLD:  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): armed only for the restoration.
                return self.stream.write(data)
            copy_failed = True
            self.stream.write(data[:12])
            raise fault("interrupted rollback backup refresh")

        def __getattr__(self, name):
            return getattr(self.stream, name)

    def open_file(path, mode="r", *args, **kwargs):
        stream = original_open(path, mode, *args, **kwargs)
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the redundant backup refresh (.restore.tmp) was removed;
        # fault the primary's restoration temporary stream (question_slots.json.tmp) after the failed start.
        if start_failed and path.name == qt.SLOTS + ".tmp" and "w" in mode:
            return ShortCopy(stream)
        return stream

    with monkeypatch.context() as faults:
        faults.setattr(threading.Thread, "start", fail_start)
        faults.setattr(Path, "open", open_file)
        with pytest.raises(fault):
            send(sink[0], tmp_path)
    assert start_failed and copy_failed
    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling A): decode the owned envelope (same exact OLD bytes) and bind it
    # to this session's own intent.
    envelope = json.loads(restore.read_bytes())
    own = json.loads(slot.with_name(slot.name + ".intent").read_bytes())
    assert bytes.fromhex(envelope["payload"]) == OLD
    assert (envelope["owner"], envelope["ledger_id"]) == (own["owner"], own["ledger_id"])
    assert not respondent.calls
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert slot.read_bytes() == OLD
    sent = [row for row in sink[1] if row.kind == "question_dispatched"]
    cancelled = [row for row in sink[1] if row.kind == "question_dispatch_cancelled"]
    assert len(sent) == len(cancelled) == 1
    assert cancelled[0].data == {"dispatch_event": sent[0].event_id, "reason": "worker_not_started"}
    assert not [row for row in sink[1] if row.kind == "question_received"]
    assert qt.checkpoint(sink[0], tmp_path, H) == "changed"


def test_successful_reservations_retain_pending_answer_and_other_fields(tmp_path, sink):
    """Writing only used on reservation silently discards a published checkpoint and extension fields."""
    slot = tmp_path / qt.SLOTS
    initial = b'{"used": 0, "extra": {"retained": [7]}}'
    slot.write_bytes(initial)
    (tmp_path / qt.ANSWERS).mkdir()
    qt.mount(Respondent(qt.Reply("answered", b"inert answer"), qt.Reply("not_stated")))
    first = send(sink[0], tmp_path)
    assert first.result == "answered" and first.answer_event
    assert send(sink[0], tmp_path).status == "sent"
    ledger = json.loads(slot.read_bytes())
    assert ledger == {"used": 2, "extra": {"retained": [7]},
                      "pending": {"answer_event": first.answer_event, "pre": H},
                      # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling B): SHA-256 of the initial legacy primary bytes.
                      "record_id": hashlib.sha256(initial).hexdigest(),
                      # LEAD NOTE 2026-12-09 (w2b fu3 r2, ruling 1): primary transaction generation, exactly 3 here.
                      "generation": 3}
    assert qt.checkpoint(sink[0], tmp_path, "b" * 64) == "changed"
    checkpoints = [row for row in sink[1] if row.kind == "answer_checkpoint"]
    assert len(checkpoints) == 1 and checkpoints[0].data["answer_event"] == first.answer_event
