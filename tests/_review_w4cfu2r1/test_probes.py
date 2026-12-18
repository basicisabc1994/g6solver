"""New review probes; production is imported only from the runner's git archive."""
from dataclasses import replace
import errno
import json
import os
from pathlib import Path

import pytest

from g6.core.ledger import ChainLedger
from g6.harness.workflow._store import Chain, RecordUnreadable
from g6.harness.workflow.record import EventRefused, ProjectRecord
from g6.harness.workflow.typed_writer import append_typed
from tests._review_w4cfur3.test_probes import (
    disk_session, next_frame, pending, approvals, assert_closed_then_recovers,
)
from tests.harness import test_improvement as T
from tests.workflow.kit import PROJECT, TASK, event, started
from tests.workflow.kit import OTHER_TASK
from tests.harness.test_improvement_repair1 import Crash


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


@pytest.mark.parametrize("error", [PermissionError, OSError, FileNotFoundError])
def test_late_ledger_stat_failure_is_unknown(disk_session, monkeypatch, error):
    """The core ledger's exists() runs after Chain's successful strict checks."""
    s = disk_session
    made, decision, receipt, path = pending(s, monkeypatch)
    record = s.frame.boundary.record
    first, = approvals(record)
    ledger_path = record.run_chain(first.task, first.run).path
    history = ledger_path.read_bytes()
    frame = next_frame(s, monkeypatch)
    saved, before = path.read_bytes(), s.imp._State().rows()
    init, stat = ChainLedger.__init__, Path.stat
    reading, attempted = [], []

    def scheduled_init(ledger, file=None, **kwargs):
        if file is None or Path(file) != ledger_path:
            return init(ledger, file, **kwargs)
        reading.append(True)
        try:
            return init(ledger, file, **kwargs)
        finally:
            reading.pop()

    def unreadable(file, *args, **kwargs):
        if reading and file == ledger_path:
            attempted.append(True)
            code = errno.EACCES if error is PermissionError else errno.ENOENT if error is FileNotFoundError else errno.EIO
            raise error(code, "injected late ledger stat failure", str(file))
        return stat(file, *args, **kwargs)

    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with monkeypatch.context() as patch:
        patch.setattr(ChainLedger, "__init__", scheduled_init)
        patch.setattr(Path, "stat", unreadable)
        got = s.imp.approve(decision, frame=frame, harness=harness)
    assert attempted, "the core ledger never attempted the scheduled stat"
    assert ledger_path.read_bytes() == history
    after = path.read_bytes()
    # Exercise recovery before making assertions: both real mutexes must be free.
    retry = s.imp.approve(decision, frame=frame, harness=harness)
    assert after == saved, ("unknown ledger changed the pending journal", got, retry)
    assert got.status == "blocked" and got.detail.get("code") == "G6_E_WORKFLOW_RECORD_UNREADABLE"
    assert retry.status == "approved" and retry.event.status == "duplicate", retry
    assert retry.event.event_id == first.event_id
    assert len(approvals(record) + approvals(frame.boundary.record)) == 1


@pytest.mark.parametrize("error", [PermissionError, OSError, FileNotFoundError])
def test_pending_journal_stat_error_does_not_consume(disk_session, monkeypatch, error):
    s = disk_session
    made, decision, receipt, path = pending(s, monkeypatch)
    saved, before = path.read_bytes(), s.imp._State().rows()
    stat, attempted = Path.stat, []

    def unreadable(file, *args, **kwargs):
        if file == path:
            attempted.append(True)
            code = errno.EACCES if error is PermissionError else errno.ENOENT if error is FileNotFoundError else errno.EIO
            raise error(code, "injected pending journal stat failure", str(file))
        return stat(file, *args, **kwargs)

    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "stat", unreadable)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert attempted
    assert got.status == "blocked", ("unreadable journal consumed receipt", got)
    assert got.detail.get("code") == "G6_E_WORKFLOW_RECORD_UNREADABLE"
    assert path.read_bytes() == saved
    assert s.imp._State().rows() == before
    retry = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert retry.status == "approved" and retry.event.status == "duplicate"


@pytest.mark.parametrize("value", ["", None, 0, False, []])
def test_raw_present_invalid_receipt_is_refused(record, value):
    """An explicit malformed receipt must not silently become a receipt-less observation."""
    run = started(record)
    candidate = event(run, "candidate_approval", "invalid-receipt", data={
        "result": "approved", "approval_sha256": value})
    before = record.run_chain(TASK, run).path.read_bytes()
    with pytest.raises(EventRefused):
        record.append(candidate)
    assert record.run_chain(TASK, run).path.read_bytes() == before


@pytest.mark.parametrize("value", ["", None, 0, False, []])
def test_typed_invalid_receipt_is_refused(record, value):
    run = started(record)
    result = append_typed(record, TASK, run, "candidate_approval", session_id="d" * 64,
        phase="unknown", data=dict(gate_event="b" * 64, candidate_sha256="c" * 64,
        actor="person", result="approved", generation=0, approval_sha256=value))
    assert result.status == "missing" and result.missing == ("field_type",)


def test_ordinary_missing_parent_stays_empty(record):
    assert Chain(record.root / "unstarted" / "run.jsonl").entries() == []


@pytest.mark.parametrize("error", [PermissionError, OSError, FileNotFoundError])
@pytest.mark.parametrize("point", ["pending", "completed"])
@pytest.mark.parametrize("writer", ["raw", "typed"])
def test_unreadable_record_locator_cannot_approve_twice(record, tmp_path, monkeypatch, error, point, writer):
    """An unreadable locator must still protect its now-unknown original task."""
    from g6.core.storage import state_path

    run = started(record)
    data = dict(gate_event="b" * 64, candidate_sha256="c" * 64,
                actor="person", result="approved", generation=0, approval_sha256="a" * 64)
    write = record._write

    def crash_after_event(chain, candidate):
        result = write(chain, candidate)
        if candidate.kind == "candidate_approval":
            raise Crash()
        return result

    with monkeypatch.context() as patch:
        if point == "pending":
            patch.setattr(record, "_write", crash_after_event)
            with pytest.raises(Crash):
                append_typed(record, TASK, run, "candidate_approval", session_id="d" * 64,
                             phase="unknown", data=data)
        else:
            first_result = append_typed(record, TASK, run, "candidate_approval", session_id="d" * 64,
                                        phase="unknown", data=data)
            assert first_result.status == "written", first_result
    first, = approvals(record)
    locator = state_path("improvement", "record_approvals", data["approval_sha256"] + ".json")
    saved_locator = locator.read_bytes() if locator.exists() else None
    original = record.root / "tasks" / TASK
    backup = tmp_path / "unknown-original-task"
    original.rename(backup)
    new_run = started(record, "second-task", task=OTHER_TASK)
    before = record.run_chain(OTHER_TASK, new_run).path.read_bytes()
    lstat, attempted, refused = os.lstat, [], []

    def unreadable(file, *args, **kwargs):
        if Path(file) == locator:
            attempted.append(True)
            code = errno.EACCES if error is PermissionError else errno.ENOENT if error is FileNotFoundError else errno.EIO
            raise error(code, "injected approval locator metadata failure", str(file))
        return lstat(file, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", unreadable)
        try:
            if writer == "raw":
                second = replace(first, task=OTHER_TASK, run=new_run, event_id="e" * 64)
                try:
                    record.append(second)
                except (EventRefused, RecordUnreadable) as exc:
                    refused.append(exc)
            else:
                result = append_typed(record, OTHER_TASK, new_run, "candidate_approval", session_id="e" * 64,
                                      phase="unknown", data=data)
                refused.append(result)
        finally:
            backup.rename(original)
    if saved_locator is not None:
        assert attempted, "the receipt guard never attempted the failing locator stat"
    events = approvals(record)
    assert len(events) == 1, ("one project approved the same receipt twice", writer, refused,
                              [(e.task, e.event_id, e.data["approval_sha256"]) for e in events])
    assert record.run_chain(OTHER_TASK, new_run).path.read_bytes() == before
    assert locator.read_bytes() == saved_locator
