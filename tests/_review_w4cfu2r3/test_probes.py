"""Review 3 of w4c-fu2: new probes. Production is imported only from the runner's git archive of REV.

Real ProjectRecords, typed writer, session files and OS locks. Faults are injected at an OS call (os.fsync on the
run's own chain file) or by really holding a lock from a second handle. No recorded event or reader is replaced.
"""
import errno
import os
from pathlib import Path

import pytest

from g6.core.storage import state_path
from g6.harness.workflow.record import EventRefused, ProjectRecord, RecordUnreadable
from g6.harness.workflow.session_store import load_accounting, load_session
from g6.harness.workflow.typed_writer import append_typed
from tests.workflow.kit import OTHER_TASK, PROJECT, TASK, event, started

RECEIPT, SESSION = "a" * 64, "d" * 64


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def typed_approval(record, run, task=TASK, session=SESSION):
    return append_typed(record, task, run, "candidate_approval", session_id=session, phase="unknown",
                        data=dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person",
                                  result="approved", generation=0, approval_sha256=RECEIPT))


def hook(record, run, task=TASK):
    return append_typed(record, task, run, "hook_observed", session_id=SESSION, phase="unknown",
                        data=dict(event="prompt", input_schema="valid"))


def close(record, run, count, task=TASK):
    return append_typed(record, task, run, "session_close", session_id=SESSION, phase="unknown",
                        data=dict(turn_count=0, entry_count=0, event_count=count, inventories_complete=True,
                                  meter_complete=True, end="normal"))


INCOMPLETE = {"sequence_gap", "count_mismatch", "storage_limit"}


def held_approvals(record):
    return [e for e in record.events() if e.kind == "candidate_approval" and e.data.get("session_id") == SESSION]


# -- (b) F2: a withdrawal must never take back a position an event already holds --------------------------------------

def test_fsync_failure_after_approval_line_is_written_does_not_withdraw_its_position(record, monkeypatch):
    """The approval's line reaches the run's file; fsync then reports EIO. Chain.open turns that OSError into
    RecordUnreadable, which repair 3 treats as a refusal and withdraws the reservation the stored event holds.
    The next typed event then sees a stored position at or past next_seq: the session is session_invalid."""
    run = started(record)
    chain_path = record.run_chain(TASK, run).path
    original = os.fsync
    fired = []

    def fsync(fd):
        if not fired and os.path.samestat(os.fstat(fd), os.stat(chain_path)):
            fired.append(True)
            raise OSError(errno.EIO, "injected fsync failure after the write")
        return original(fd)

    with monkeypatch.context() as patch:
        patch.setattr(os, "fsync", fsync)
        result = typed_approval(record, run)
    assert fired, "the approval never reached the chain's fsync"
    assert result.status == "missing" and result.missing == ("record_unreadable",)
    stored = held_approvals(record)
    assert len(stored) == 1 and stored[0].data["seq"] == 0, "the line is in the run's file at seq 0"
    # The stored event holds seq 0, so the session must go on from seq 1 and close.
    closed = close(record, run, 2)
    assert closed.status == "written", closed
    assert not INCOMPLETE & set(closed.missing), closed.missing
    assert load_session(record, SESSION, TASK)["next_seq"] == 2


# -- (b) F2: a refusal of the approval before anything is written, on the receipt lock ---------------------------------

def _hold(lock_path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path, "a+b")
    if os.name == "nt":
        import msvcrt
        handle.seek(0)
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


def test_busy_receipt_lock_refusal_leaves_no_session_gap(record):
    """Another process holds this receipt's approval lock past the 5 s wait: nothing is written, but the
    reservation stays (TimeoutError is an OSError, outside the withdrawn set), so close reads a sequence gap."""
    run = started(record)
    lock = state_path("improvement", "record_approvals", RECEIPT + ".json")
    handle = _hold(lock.with_name(lock.name + ".lock"))
    try:
        result = typed_approval(record, run)
    finally:
        _release(handle)
    assert result.status == "missing"
    assert held_approvals(record) == []
    closed = close(record, run, 1)
    assert closed.status == "written", closed
    assert not INCOMPLETE & set(closed.missing), "a refused approval left a position behind: %s" % (closed.missing,)


# -- (b) preservation: a refused approval in a second task restores the earlier task's state exactly -------------------

def test_refused_approval_in_second_task_restores_first_task_state(record):
    run = started(record)
    other = started(record, "session-b", task=OTHER_TASK)
    assert hook(record, run).status == "written"
    # The receipt is already used by this project (a raw approval in the second task).
    assert record.append(event(other, "candidate_approval", "raw", task=OTHER_TASK,
                               data=dict(result="approved", approval_sha256=RECEIPT)))
    state, usage = load_session(record, SESSION, TASK), load_accounting(record, SESSION)
    refused = typed_approval(record, other, task=OTHER_TASK)
    assert refused.missing == ("G6_E_WORKFLOW_APPROVAL_EXISTS",)
    assert load_session(record, SESSION, TASK) == state
    assert load_accounting(record, SESSION) == usage
    assert hook(record, run).seq == 1
    closed = close(record, run, 3)
    assert closed.status == "written" and not INCOMPLETE & set(closed.missing), closed


# -- (c) F3: an invalid receipt beside one other invalid value ----------------------------------------------------------

@pytest.mark.parametrize("typed_shape", [False, True])
@pytest.mark.parametrize("data", [
    {"result": "approved", "approval_sha256": "bad", "note": "x" * 201},
    {"note": "x" * 201, "result": "approved", "approval_sha256": "a" * 201},
], ids=["receipt_first", "receipt_last"])
def test_invalid_receipt_beside_another_long_value_keeps_its_code(record, typed_shape, data):
    """Two faults: the raw path's code depends on dict order, the typed shape's does not."""
    run = started(record)
    data = dict(data)
    if typed_shape:
        data.update(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", generation=0,
                    w_version=1, session_id=SESSION, seq=0, phase="unknown")
    with pytest.raises(EventRefused) as refused:
        record.append(event(run, "candidate_approval", "two-faults", data=data))
    assert getattr(refused.value, "code", None) == "field_type"
    assert not state_path("improvement", "record_approvals").exists()


# -- (a) F1: a torn first copy is never read as a stored identical approval ---------------------------------------------

def test_torn_first_copy_is_not_an_identical_retry(record):
    run = started(record)
    first = event(run, "candidate_approval", "first", data=dict(result="approved", approval_sha256=RECEIPT))
    chain_path = record.run_chain(TASK, run).path
    clean = chain_path.read_bytes()
    assert record.append(first) is True
    whole = chain_path.read_bytes()
    torn = whole[:len(clean) + (len(whole) - len(clean)) // 2]
    chain_path.write_bytes(torn)
    try:
        answer = record.append(first)
    except (RecordUnreadable, EventRefused):
        answer = "refused"
    # Either refused as unknown, or written whole once: never a False that claims it is stored.
    assert answer is not False
    if answer is True:
        assert len(record.approval_events(RECEIPT, task=TASK)) == 1


def test_identical_retry_is_byte_exact_after_reload(record):
    """A retry built again from its stored body (a new process) is still the identical event."""
    run = started(record)
    first = event(run, "candidate_approval", "first",
                  data=dict(result="approved", approval_sha256=RECEIPT, generation=0, ratio=0.1 + 0.2))
    assert record.append(first) is True
    again = ProjectRecord(PROJECT)
    rebuilt = type(first).from_body(first.to_body())
    before = Path(again.run_chain(TASK, run).path).read_bytes()
    assert again.append(rebuilt) is False
    assert again.run_chain(TASK, run).path.read_bytes() == before
