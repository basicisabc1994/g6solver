# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Follow-up repair 1: truthful cancelled dispatches, recoverable slots and cap deferrals."""
from __future__ import annotations

import json  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling A): decodes the owned backup envelope.
from pathlib import Path

import pytest

from g6.harness import completion_loop as loop, question_transport as qt, session_frame
from g6.harness import control  # LEAD NOTE (w2b fu4 r1, 2026-12-10): reads the durable Stop state.
from g6.harness.workflow.typed_writer import WriteResult
from g6.harness.workflow import typed_schema
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu import question_files  # LEAD NOTE 2026-12-10 (w2b fu4 r3, notes 1-2).
from tests.harness.test_stop_ask_fu import next_sidecar, slot_state, start_owners, unsent_sidecar  # LEAD NOTE 2026-12-10 (sidecar ruling)
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


@pytest.mark.parametrize("failure", ["missing", "raise"])
def test_unrecorded_decision_cancels_dispatch_without_sending(tmp_path, sink, monkeypatch, failure):
    """A failed ask append must leave no uncorrected claim of a send in the durable events."""
    boundary, rows = sink
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    original = boundary.write

    def fail_decision(kind, data, **kwargs):
        if kind == "control_decision":
            if failure == "raise":
                raise OSError(28, "injected decision append failure")
            return WriteResult("missing", missing=("append_failed",))
        return original(kind, data, **kwargs)

    monkeypatch.setattr(boundary, "write", fail_decision)
    # LEAD NOTE 2026-12-10 (w2b fu4 r3, notes 1-2: a pre-spend failure is unknown, nothing spent): the decision
    # append itself fails, so no decision is confirmed: STOP/question_recovery_unknown (was CONTINUE), nothing
    # spent, ledger bytes identical; the durable cancellation assertions below are kept.
    ledger, repairs = question_files(tmp_path), loop._load(tmp_path).get("check_repairs", 0)
    owners, before = start_owners(monkeypatch), slot_state(tmp_path)  # LEAD NOTE 2026-12-10 (sidecar ruling)
    step = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert step.action == loop.STOP and step.code == control.RECOVERY_UNKNOWN
    assert control._load(tmp_path).get("used", 0) == 0
    assert loop._load(tmp_path).get("check_repairs", 0) == repairs
    assert question_files(tmp_path) == ledger
    assert not respondent.calls
    assert qt.used(tmp_path) == 0
    assert not [row for row in rows if row.kind == "control_decision"]
    sent = [row for row in rows if row.kind == "question_dispatched" and row.data["status"] == "sent"]
    cancelled = [row for row in rows if row.kind == "question_dispatch_cancelled"]
    assert {row.data["dispatch_event"] for row in cancelled} == {row.event_id for row in sent}
    assert len(cancelled) == len(sent) == 1
    assert cancelled[0].data["reason"] == "decision_unrecorded"
    # LEAD FIX 2026-12-09 (builder test compared a tuple with []): validate returns a tuple of problems.
    assert list(typed_schema.validate("question_dispatch_cancelled", dict(
        cancelled[0].data, w_version=1, session_id="b" * 64, seq=0, phase="repair"))) == []
    assert rows.index(cancelled[0]) > rows.index(sent[0])
    assert not [row for row in rows if row.kind == "question_received"]
    # LEAD NOTE 2026-12-10 (w2b fu4 r3, notes 1-2): not sticky: the next Stop, fault removed, sends the ask.
    monkeypatch.setattr(boundary, "write", original)
    faulted = unsent_sidecar(tmp_path, owners, before)  # LEAD NOTE 2026-12-10 (w2b fu4 r3, sidecar ruling)
    again = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    next_sidecar(tmp_path, owners, faulted)  # LEAD NOTE 2026-12-10 (w2b fu4 r3, sidecar ruling)
    assert again.action == loop.CONTINUE and again.code not in (control.RECOVERY_UNKNOWN, control.RECOVERY_REFUSED)
    assert len(respondent.calls) == 1 and qt.used(tmp_path) == 1
    assert [row.data["action"] for row in rows if row.kind == "control_decision"] == ["ask"]


def test_repeated_restore_replacement_failure_preserves_exact_pending_ledger(tmp_path, sink, monkeypatch):
    """Both the initial restore and its exception recovery encounter the replacement fault."""
    boundary, rows = sink
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    slot = tmp_path / qt.SLOTS
    previous = b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64 + b'", "pre": "' + b"8" * 64 + b'"} }\n'
    slot.write_bytes(previous)
    original_event, original_replace = session_frame.write, Path.replace

    def fail_dispatch(boundary, kind, data, **kwargs):
        if kind == "question_dispatched":
            return WriteResult("missing", missing=("append_failed",))
        return original_event(boundary, kind, data, **kwargs)

    def fail_replace(path, target):
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the backup envelope can no longer replace the
        # primary; fault the primary's fsynced restoration (question_slots.json.tmp -> question_slots.json),
        # armed ONLY while that temporary holds the exact prior bytes being restored.
        if (path == slot.with_name(slot.name + ".tmp") and Path(target) == slot
                and path.read_bytes() == previous):
            fired.append(path)
            raise OSError(5, "injected repeated restore replacement failure")
        return original_replace(path, target)

    fired = []
    monkeypatch.setattr(session_frame, "write", fail_dispatch)
    monkeypatch.setattr(Path, "replace", fail_replace)
    # LEAD NOTE (w2b fu4 r1, 2026-12-10): a transient restoration failure is retryable uncertainty, not a deferral:
    # STOP with question_recovery_unknown, nothing spent, no control_decision, and the durable retry count advances.
    first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert first.action == loop.STOP and first.code == "question_recovery_unknown"
    assert control._load(tmp_path).get("recovery_failures", 0) == 0  # LEAD NOTE (w2b fu5 Q5): T15, non-sticky
    assert control._load(tmp_path)["status"] == "question_recovery_unknown"
    assert control._load(tmp_path).get("used", 0) == 0 and loop._load(tmp_path).get("check_repairs", 0) == 0
    assert not [row for row in rows if row.kind == "control_decision"]
    assert not respondent.calls
    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling :82/:83): fu3 makes ONE restoration attempt in dispatch; it fails,
    # nothing is sent, the read fails closed while the fault holds, and the NEXT open restores the EXACT prior
    # bytes and consumes the recovery evidence (replaces: primary == previous at once, then used == 1).
    # LEAD NOTE (w2b fu4 r1, 2026-12-10): repair 1 completion tries the checked primary bytes once more before
    # unknown, so the one restoration attempt meets the fault twice (primary, then fallback).
    # LEAD NOTE (w2b fu4 r1, 2026-12-10, ruling 2): bounded to two attempts, and both are recorded on the primary.
    assert len(fired) <= 2
    assert fired == [slot.with_name(slot.name + ".tmp")] * 2
    envelope = slot.with_name(slot.name + ".restore")
    assert bytes.fromhex(json.loads(envelope.read_bytes())["payload"]) == previous
    assert qt.used(tmp_path) == qt.MAX_QUESTIONS
    assert not respondent.calls
    monkeypatch.setattr(Path, "replace", original_replace)
    # LEAD NOTE (w2b fu4 r1, 2026-12-10): the NEXT Stop is the next open; with the fault removed it retries,
    # restores the EXACT prior bytes, succeeds (no code), resets the retry count and still spends nothing.
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))
    second = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert second.action == loop.STOP and second.code == ""
    assert control._load(tmp_path)["recovery_failures"] == 0
    assert control._load(tmp_path).get("used", 0) == 0 and loop._load(tmp_path).get("check_repairs", 0) == 0
    assert slot.read_bytes() == previous
    assert qt.used(tmp_path) == 1
    assert slot.read_bytes() == previous
    assert not envelope.exists() and not slot.with_name(slot.name + ".intent").exists()
    assert not respondent.calls
    # LEAD NOTE (w2b fu4 r1, 2026-12-10): the unknown Stop wrote no decision (was ["defer"]).
    assert [row.data["action"] for row in rows if row.kind == "control_decision"] == []


def test_failed_fallback_retains_recovery_copy(tmp_path, monkeypatch):
    """If replacement and the byte recovery both fail, the sole intact copy must survive."""
    slot = tmp_path / qt.SLOTS
    previous = b'{"used": 1, "pending": {"retained": "exact prior bytes"}}\n'
    # LEAD NOTE 2026-12-09 (w2b fu2 r3, ruling 2): the original unowned fixture (primary used=2 only,
    # no owner evidence) is refused, stays readable at used=2 and changes no bytes.
    unowned = tmp_path / "unowned"
    unowned.mkdir()
    (unowned / qt.SLOTS).write_bytes(b'{"used": 2}')
    before = {p.name: p.read_bytes() for p in unowned.iterdir()}
    with pytest.raises(OSError, match="^question_recovery_refused$"):
        qt._restore_slots(unowned / qt.SLOTS, previous)
    assert qt.used(unowned) == 2
    assert {p.name: p.read_bytes() for p in unowned.iterdir()} == before
    # LEAD NOTE 2026-12-09 (w2b fu2 r3, ruling 2): seed authentic owner evidence through the real
    # write path before replacing the primary with used=2 and arming the faults.
    slot.write_bytes(previous)
    qt._prepare_slots(slot, previous)
    slot.write_bytes(b'{"used": 2}')
    original_open, original_replace = Path.open, Path.replace
    temporary = slot.with_name(slot.name + ".tmp")

    def fail_replace(path, target):
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the envelope cannot replace the primary; fault the
        # primary's fsynced restoration replace (question_slots.json.tmp -> question_slots.json) instead.
        if path == temporary and Path(target) == slot and path.read_bytes() == previous:
            raise OSError(5, "injected restore replacement failure")
        return original_replace(path, target)

    class ShortStream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return self.stream.__exit__(*exc)

        def write(self, data):
            return self.stream.write(bytes(data)[:-1])

        def __getattr__(self, name):
            return getattr(self.stream, name)

    def fail_recovery(path, mode="r", *args, **kwargs):
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the direct-fallback write is gone; the byte recovery
        # now fails as a short write on the restoration's primary temporary stream (only _restore_slots runs).
        stream = original_open(path, mode, *args, **kwargs)
        return ShortStream(stream) if path == temporary and "w" in mode else stream

    monkeypatch.setattr(Path, "replace", fail_replace)
    monkeypatch.setattr(Path, "open", fail_recovery)
    with pytest.raises(OSError):
        qt._restore_slots(slot, previous)
    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling A): decode the owned envelope (same exact prior bytes) and bind
    # it to this ledger's own marker (no intent exists here: the rollback was prepared directly).
    envelope = json.loads(slot.with_name(slot.name + ".restore").read_bytes())
    own = json.loads(slot.with_name(slot.name + ".restore.state").read_bytes())
    assert bytes.fromhex(envelope["payload"]) == previous
    assert (envelope["owner"], envelope["ledger_id"]) == (own["owner"], own["ledger_id"])
    # Reads fail closed while recovery remains impossible, then restore the exact prior bytes on the next read.
    assert qt.used(tmp_path) == qt.MAX_QUESTIONS
    monkeypatch.setattr(Path, "replace", original_replace)
    monkeypatch.setattr(Path, "open", original_open)
    assert qt.used(tmp_path) == 1
    assert slot.read_bytes() == previous
    assert not slot.with_name(slot.name + ".restore").exists()


def test_cap_reached_via_dispatch_defers_stop_without_spending_slot(tmp_path, sink, monkeypatch):
    boundary, rows = sink
    respondent = Respondent(*(qt.Reply("not_stated") for _ in range(3)))
    qt.mount(respondent)
    for _ in range(3):
        assert qt.dispatch(boundary, tmp_path, "prior question", candidate_event="7" * 64,
                           pre_checkpoint_sha256="a" * 64).status == "sent"
    previous = (tmp_path / qt.SLOTS).read_bytes()
    pending_stop(tmp_path, boundary, monkeypatch)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).action == loop.CONTINUE
    assert len(respondent.calls) == qt.used(tmp_path) == 3
    assert (tmp_path / qt.SLOTS).read_bytes() == previous
    assert [row.data["action"] for row in rows if row.kind == "control_decision"] == ["defer"]
    assert [row.data["status"] for row in rows if row.kind == "question_dispatched"] == [
        "sent", "sent", "sent", "cap_refused"]
