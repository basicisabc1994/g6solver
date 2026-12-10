# SPDX-License-Identifier: Apache-2.0
"""Approval failures follow checked run evidence and restore only their own reservation.

LEAD NOTE 2026-12-09 (w4c fu3 r1, ruling 4): the four test_pre_write_refusal_with_checked_absence_withdraws
cases are PRESERVATION CONTROLS, not repair evidence: they pass at the base (2a026ad0) by design and guard that a
pre-write withdrawal still works. The repair's evidence is the other nine cases, which fail at the base.
"""
import errno
import os
from pathlib import Path

import pytest

from g6.core.storage import state_path
from g6.harness.workflow import policy
from g6.harness.workflow._store import RecordOff, RecordUnreadable
from g6.harness.workflow.record import ApprovalExists, EventRefused, ProjectRecord
from g6.harness.workflow.session_store import (bind_current_task, load_accounting, load_session,
                                               reserve_sequence, session_path)
from g6.harness.workflow.typed_writer import append_typed
from tests.workflow.kit import OTHER_TASK, PROJECT, TASK, event, started

RECEIPT, SESSION, OTHER_SESSION = "a" * 64, "d" * 64, "e" * 64
INCOMPLETE = {"sequence_gap", "count_mismatch", "storage_limit", "session_invalid"}


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def approval(record, run, task=TASK):
    return append_typed(record, task, run, "candidate_approval", session_id=SESSION, phase="unknown",
                        data=dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person",
                                  result="approved", generation=0, approval_sha256=RECEIPT))


def hook(record, run):
    return append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                        data=dict(event="prompt", input_schema="valid"))


def close(record, run, count):
    result = append_typed(record, TASK, run, "session_close", session_id=SESSION, phase="unknown",
                          data=dict(turn_count=0, entry_count=0, event_count=count, inventories_complete=True,
                                    meter_complete=True, end="normal"))
    assert result.status == "written", result
    assert not INCOMPLETE.intersection(result.missing), result
    return result


def files(record, session=SESSION):
    index = session_path(record, session)
    return index, index.with_name(session + policy.SESSION_ACCOUNTING)


def snapshot(record, session=SESSION):
    return tuple(path.read_bytes() if path.exists() else None for path in files(record, session))


def test_post_write_fsync_fault_keeps_position_and_reports_unknown(record, monkeypatch):
    run = started(record)
    chain = record.run_chain(TASK, run).path
    fsync = os.fsync
    fired = []

    def fault(fd):
        if not fired and os.path.samestat(os.fstat(fd), chain.stat()):
            fired.append(True)
            raise OSError(errno.EIO, "post-write fsync fault")
        return fsync(fd)

    with monkeypatch.context() as patch:
        patch.setattr(os, "fsync", fault)
        result = approval(record, run)
    assert fired
    assert result.status == "missing" and result.missing == ("record_unreadable",)
    assert len(record.approval_events(RECEIPT, task=TASK)) == 1
    assert load_session(record, SESSION, TASK)["next_seq"] == 1
    assert load_accounting(record, SESSION)["event_count"] == 1
    assert close(record, run, 2).seq == 1


def test_switch_off_after_write_keeps_position_and_reports_unknown(record, monkeypatch):
    run = started(record)
    write = ProjectRecord._write

    def switch(chain, candidate):
        written = write(chain, candidate)
        monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
        return written

    with monkeypatch.context() as patch:
        patch.setattr(ProjectRecord, "_write", staticmethod(switch))
        result = approval(record, run)
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    assert result.status == "missing" and result.missing == ("record_unreadable",)
    assert len(record.approval_events(RECEIPT, task=TASK)) == 1
    assert load_session(record, SESSION, TASK)["next_seq"] == 1
    assert close(record, run, 2).seq == 1


@pytest.mark.parametrize("damage", ["corrupt", "removed", "off"])
def test_unknown_chain_at_withdrawal_keeps_reservation(record, monkeypatch, damage):
    run = started(record)
    chain = record.run_chain(TASK, run).path
    original = chain.read_bytes()

    def refuse(candidate):
        if damage == "corrupt":
            chain.write_bytes(original + b"torn")
        elif damage == "removed":
            chain.unlink()
        else:
            monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
        raise EventRefused("injected refusal with uncertain chain")

    with monkeypatch.context() as patch:
        patch.setattr(record, "append", refuse)
        result = approval(record, run)
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    assert result.status == "missing" and result.missing == ("record_unreadable",)
    assert load_session(record, SESSION, TASK)["next_seq"] == 1
    assert load_accounting(record, SESSION)["event_count"] == 1
    if damage != "off":
        chain.write_bytes(original)


@pytest.mark.parametrize("error,code,status", [
    (ApprovalExists, "G6_E_WORKFLOW_APPROVAL_EXISTS", "missing"),
    (EventRefused, "envelope_invalid", "missing"),
    (RecordUnreadable, "record_unreadable", "missing"),
    (RecordOff, "G6_E_WORKFLOW_RECORD_OFF", "off"),
])
def test_pre_write_refusal_with_checked_absence_withdraws(record, monkeypatch, error, code, status):
    run = started(record)
    assert hook(record, run).status == "written"
    before = snapshot(record)
    chain = record.run_chain(TASK, run).path.read_bytes()

    def refuse(candidate):
        raise error() if error is ApprovalExists else error("injected before-write refusal")

    with monkeypatch.context() as patch:
        patch.setattr(record, "append", refuse)
        result = approval(record, run)
    assert result.status == status and result.missing == (code,)
    assert snapshot(record) == before
    assert record.run_chain(TASK, run).path.read_bytes() == chain
    # LEAD NOTE 2026-12-09 (w4c fu3 r1, ruling 3): a pre-write refusal withdraws only because nothing was written.
    assert not [entry for entry in record.run_chain(TASK, run).entries() if entry["kind"] == "candidate_approval"]
    assert close(record, run, 2).seq == 1


def _hold(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    return handle


def _release(handle):
    if os.name == "nt":
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    handle.close()


@pytest.mark.parametrize("failure", ["busy", "failed"])
def test_receipt_lock_failure_leaves_no_gap_or_other_writer_changes(record, monkeypatch, failure):
    run = started(record)
    assert hook(record, run).status == "written"
    reserve_sequence(record, OTHER_SESSION, OTHER_TASK)
    before, peer = snapshot(record), snapshot(record, OTHER_SESSION)
    lock = state_path("improvement", "record_approvals", RECEIPT + ".json.lock")
    handle = _hold(lock) if failure == "busy" else None
    ordinary = Path.open

    def failed_open(path, *args, **kwargs):
        if path == lock:
            raise OSError(errno.EIO, "injected receipt-lock open failure")
        return ordinary(path, *args, **kwargs)

    try:
        with monkeypatch.context() as patch:
            if failure == "failed":
                patch.setattr(Path, "open", failed_open)
            result = approval(record, run)
    finally:
        if handle is not None:
            _release(handle)
    assert result.status == "missing"
    assert record.approval_events(RECEIPT, task=TASK) == ()
    assert snapshot(record) == before
    assert snapshot(record, OTHER_SESSION) == peer
    assert close(record, run, 2).seq == 1


def test_refused_approval_restores_bound_task_and_exact_index_bytes(record):
    run = started(record)
    assert hook(record, run).status == "written"
    other = started(record, "second-task", task=OTHER_TASK)
    assert record.append(event(other, "candidate_approval", "used", task=OTHER_TASK,
                               data=dict(result="approved", approval_sha256=RECEIPT)))
    bind_current_task(record, SESSION, OTHER_TASK)
    # A valid noncanonical index must also be restored byte for byte, without reserialization.
    # LEAD NOTE (fu4, one atomic session state): index and accounting are one <session>.state.json, so the
    # noncanonical bytes are applied once to that file; there is no separate accounting file to write.
    index, _ = files(record)
    index.write_bytes(b" \n" + index.read_bytes() + b" \n")
    before = snapshot(record)
    result = approval(record, other, task=OTHER_TASK)
    assert result.missing == ("G6_E_WORKFLOW_APPROVAL_EXISTS",)
    assert load_session(record, SESSION, OTHER_TASK)["current_task"] == OTHER_TASK
    assert snapshot(record) == before


def test_receipt_lock_refusal_preserves_existing_bare_reservation(record, monkeypatch):
    run = started(record)
    assert reserve_sequence(record, SESSION, OTHER_TASK) == 0
    before = snapshot(record)
    lock = state_path("improvement", "record_approvals", RECEIPT + ".json.lock")
    ordinary = Path.open

    def failed_open(path, *args, **kwargs):
        if path == lock:
            raise OSError(errno.EIO, "injected receipt-lock open failure")
        return ordinary(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", failed_open)
        result = approval(record, run)
    assert result.status == "missing"
    assert snapshot(record) == before
