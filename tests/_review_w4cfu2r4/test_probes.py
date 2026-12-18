"""Review 4 of w4c-fu2: new probes. Production is imported only from the runner's git archive of REV.

Real ProjectRecords, typed writer, session files and OS locks; the record switch is turned off through the real
environment switch. No recorded event or reader is replaced.
"""
from dataclasses import replace

import pytest

from g6.core.storage import state_path
from g6.harness.workflow.record import EventRefused, ProjectRecord
from g6.harness.workflow.session_store import bind_current_task, load_accounting, load_session
from g6.harness.workflow.typed_writer import append_typed
from tests.workflow.kit import OTHER_TASK, PROJECT, TASK, event, started

RECEIPT, SESSION = "a" * 64, "d" * 64
INCOMPLETE = {"sequence_gap", "count_mismatch", "storage_limit"}


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def typed_approval(record, run, task=TASK):
    return append_typed(record, task, run, "candidate_approval", session_id=SESSION, phase="unknown",
                        data=dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person",
                                  result="approved", generation=0, approval_sha256=RECEIPT))


def hook(record, run, task=TASK):
    return append_typed(record, task, run, "hook_observed", session_id=SESSION, phase="unknown",
                        data=dict(event="prompt", input_schema="valid"))


def close(record, run, count, task=TASK):
    return append_typed(record, task, run, "session_close", session_id=SESSION, phase="unknown",
                        data=dict(turn_count=0, entry_count=0, event_count=count, inventories_complete=True,
                                  meter_complete=True, end="normal"))


# -- (b) F2: a withdrawal restores exactly what this writer changed, never another writer's binding -------------------

def test_refused_approval_keeps_the_session_bound_current_task(record):
    """The session has accounted events in TASK; an accepted prompt then binds OTHER_TASK (bind_current_task, the
    completion hook's call). The approval, the first event of OTHER_TASK, is refused (receipt already used in that
    task). Its withdrawal must restore the index as it was: current_task stays OTHER_TASK. Repair 3 rewrites it
    to the first ACCOUNTED task (typed_writer.py:150-153), so session_frame's reuse (current_task == task) loses
    the bound frame."""
    run = started(record)
    assert hook(record, run).status == "written"
    other = started(record, "session-b", task=OTHER_TASK)
    assert record.append(event(other, "candidate_approval", "raw", task=OTHER_TASK,
                               data=dict(result="approved", approval_sha256=RECEIPT)))
    bind_current_task(record, SESSION, OTHER_TASK)
    state, usage = load_session(record, SESSION, OTHER_TASK), load_accounting(record, SESSION)
    assert state["current_task"] == OTHER_TASK
    refused = typed_approval(record, other, task=OTHER_TASK)
    assert refused.missing == ("G6_E_WORKFLOW_APPROVAL_EXISTS",)
    assert load_session(record, SESSION, OTHER_TASK)["current_task"] == OTHER_TASK, "a refused approval moved the bound current task"
    assert load_accounting(record, SESSION) == usage
    assert load_session(record, SESSION, OTHER_TASK) == state


# -- (b) F2 with the real switch: the record turned off between reservation and append --------------------------------

def test_record_switched_off_after_reservation_withdraws_and_closes_complete(record, monkeypatch):
    run = started(record)
    assert hook(record, run).status == "written"
    state, usage = load_session(record, SESSION, TASK), load_accounting(record, SESSION)
    real = ProjectRecord.append

    def switch_off_then_append(self, candidate):
        if candidate.kind == "candidate_approval":
            monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
        return real(self, candidate)

    with monkeypatch.context() as patch:
        patch.setattr(ProjectRecord, "append", switch_off_then_append)
        result = typed_approval(record, run)
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    # LEAD NOTE 2026-12-09 (w4c fu3 r1, ruling 1): a record switched off at recovery cannot prove absence, so the
    # reservation is kept and the outcome is unknown (missing/record_unreadable), never off/complete/closed. The kept
    # position reads as reserved and unrecorded: the chain still reads and verifies (a tamper raises), holds no entry
    # for this event, and the later close reports only sequence_gap (no count_mismatch: no event was lost).
    assert result.status == "missing" and result.missing == ("record_unreadable",), result
    after = load_session(record, SESSION, TASK)
    assert after["next_seq"] == state["next_seq"] + 1 and not after["closed"], after
    assert load_accounting(record, SESSION)["event_count"] == usage["event_count"] + 1
    assert not state_path("improvement", "record_approvals", RECEIPT + ".json").exists()
    entries = record.run_chain(TASK, run).entries()
    assert result.event_id and result.event_id not in {entry["id"] for entry in entries}
    assert not [entry for entry in entries if entry["kind"] == "candidate_approval"]
    closed = close(record, run, 2)
    assert closed.status == "written" and closed.seq == state["next_seq"] + 1, closed
    assert INCOMPLETE & set(closed.missing) == {"sequence_gap"}, closed.missing
    record.run_chain(TASK, run).entries()  # still reads and verifies after the close


# -- (a) F1: an identical retry is recognised only for identical bytes, in the typed path too ---------------------------

def test_typed_retry_after_record_level_write_is_duplicate_not_conflict(record):
    """The typed writer's own retry (same occurrence, writer-owned seq/at) still reads as duplicate; the record's
    new byte-exact conflict must not turn a legitimate typed retry into a refusal or a second row."""
    run = started(record)
    first = typed_approval(record, run)
    assert first.status == "written"
    again = append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown",
                         occurrence_id=first.occurrence_id,
                         data=dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person",
                                   result="approved", generation=0, approval_sha256=RECEIPT))
    assert again.status == "duplicate" and again.seq == first.seq, again
    assert len(record.approval_events(RECEIPT, task=TASK)) == 1
    closed = close(record, run, 2)
    assert closed.status == "written" and not INCOMPLETE & set(closed.missing), closed


def test_identical_retry_into_another_projects_used_receipt_is_still_a_no_op(record):
    """Another project used the same receipt (allowed: one per project). Our identical retry stays False."""
    run = started(record)
    other = ProjectRecord("f" * 64)
    other_run = other.start_run(TASK, "loop_session", "x", baseline_sha256="b" * 64)
    assert other.append(event(other_run, "candidate_approval", "o", project=other.project,
                              data=dict(result="approved", approval_sha256=RECEIPT)))
    first = event(run, "candidate_approval", "first", data=dict(result="approved", approval_sha256=RECEIPT))
    assert record.append(first) is True
    before = record.run_chain(TASK, run).path.read_bytes()
    assert record.append(first) is False
    assert record.run_chain(TASK, run).path.read_bytes() == before


# -- (c) F3: one code at construction, raw and typed, beside an envelope fault ----------------------------------------

@pytest.mark.parametrize("typed_shape", [False, True])
@pytest.mark.parametrize("fault", ["time", "too_many_items"])
def test_invalid_receipt_beside_an_envelope_fault_keeps_its_code(record, typed_shape, fault):
    """R3-3's family at other lines: an invalid receipt plus a bad envelope time (record.py:222-225) or a data
    mapping over MAX_ITEMS (record.py:235-236) is refused before the receipt is looked at."""
    run = started(record)
    data = dict(result="approved", approval_sha256="bad")
    if typed_shape:
        data.update(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", generation=0,
                    w_version=1, session_id=SESSION, seq=0, phase="unknown")
    with pytest.raises(EventRefused) as refused:
        if fault == "time":
            valid = event(run, "candidate_approval", "two-faults")
            record.append(replace(valid, at="not a time", data=data))
        else:
            data.update({f"k{i}": 0 for i in range(60)})
            record.append(event(run, "candidate_approval", "two-faults", data=data))
    assert getattr(refused.value, "code", None) == "field_type"
    assert not state_path("improvement", "record_approvals").exists()


def test_record_switched_off_after_the_approval_line_is_written_keeps_its_position(record, monkeypatch):
    """R3-1's class at another cause: the event is in the run's file, then the person switches the record off
    before the receipt locator is completed. write_whole's admit (record.py:523 -> _store.py:56) raises RecordOff,
    typed_writer.py:122-125 withdraws the reservation the stored event holds, and the session cannot go on."""
    run = started(record)
    real = ProjectRecord._write

    def write_then_switch_off(chain, candidate):
        written = real(chain, candidate)
        if candidate.kind == "candidate_approval":
            monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
        return written

    with monkeypatch.context() as patch:
        patch.setattr(ProjectRecord, "_write", staticmethod(write_then_switch_off))
        result = typed_approval(record, run)
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    stored = [e for e in record.events() if e.kind == "candidate_approval"]
    assert len(stored) == 1 and stored[0].data["seq"] == 0, "the approval is in the run's file at seq 0"
    # LEAD NOTE 2026-12-09 (w4c fu3 r1, ruling 2): the line is stored but the record is off afterwards; the outcome is
    # unknown (missing/record_unreadable), never off/written, and the stored event keeps its position.
    assert result.status == "missing" and result.missing == ("record_unreadable",), result
    assert not load_session(record, SESSION, TASK)["closed"]
    assert load_session(record, SESSION, TASK)["next_seq"] == 1, "the stored approval's position was withdrawn"
    closed = close(record, run, 2)
    assert closed.status == "written", closed
    assert not INCOMPLETE & set(closed.missing), closed.missing
