# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Approval scans fail closed across directory changes and ledger stat errors.

Keep real journals, ProjectRecords, receipts and mutexes. Only inject filesystem
failures; never change permissions or substitute approval history.
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import pytest

from g6.harness.workflow._store import Chain, RecordUnreadable, _settling
from g6.harness.workflow.record import EventRefused, ProjectRecord, workflow_source
from tests.harness import test_improvement as T
from tests.harness.test_improvement_fu import disk_session  # noqa: F401
from tests.harness.test_improvement_fu_repair1 import approvals, next_frame
from tests.harness.test_improvement_fu_repair2 import pending_approval


def assert_refusal_and_recovery(s, frame, harness, decision, receipt, path, saved, before, got):
    first, = approvals(s.frame.boundary.record) + approvals(frame.boundary.record)
    assert got.status == "blocked"
    assert got.detail["code"] == "G6_E_WORKFLOW_RECORD_UNREADABLE"
    assert got.event.status == "missing" and not got.event.event_id
    assert path.read_bytes() == saved
    # Both calls reacquire real mutexes: refusal must leave consent unused.
    assert s.imp._State().rows() == before
    with harness._operation():
        assert harness.ledger.rows("client_consent")[-1]["_id"] == receipt
    retry = s.imp.approve(decision, frame=frame, harness=harness)
    assert retry.status == "approved" and retry.event.status == "duplicate"
    assert retry.event.event_id == first.event_id
    assert s.imp.approve(decision, frame=frame, harness=harness).status == "invalid"
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(rows) == 1 and rows[0]["consent"] == receipt
    assert len(approvals(s.frame.boundary.record) + approvals(frame.boundary.record)) == 1


@pytest.mark.parametrize("level", ["tasks", "task", "runs"])
@pytest.mark.parametrize("damage", ["file", "missing", "directory", "unreadable"])
def test_destination_changes_during_scan_are_unknown(disk_session, monkeypatch, level, damage):
    """A scan without final directory checks can void an existing approval."""
    s = disk_session
    made, decision, receipt, path = pending_approval(s, monkeypatch, with_event=True)
    record = s.frame.boundary.record
    first, = approvals(record)
    frame = next_frame(s, monkeypatch)
    tasks = record.root / "tasks"
    runs = tasks / first.task / "runs"
    target = {"tasks": tasks, "task": tasks / first.task, "runs": runs}[level]
    backup = s.tmp / "saved-scan-destination"
    saved, before = path.read_bytes(), s.imp._State().rows()
    iterdir, stat = Path.iterdir, Path.stat
    changed = []

    def list_then_change(folder):
        yield from iterdir(folder)
        if folder == runs and not changed:
            changed.append(True)
            if damage != "unreadable":
                target.rename(backup)
                if damage == "file":
                    target.write_bytes(b"not a folder\n")
                elif damage == "directory":
                    target.mkdir()

    def unreadable_after_listing(folder, *args, **kwargs):
        if changed and folder == target and damage == "unreadable":
            raise PermissionError("injected directory re-stat failure")
        return stat(folder, *args, **kwargs)

    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "iterdir", list_then_change)
        patch.setattr(Path, "stat", unreadable_after_listing)
        try:
            got = s.imp.approve(decision, frame=frame, harness=harness)
        finally:
            if changed and damage != "unreadable":
                if damage == "file":
                    target.unlink()
                elif damage == "directory":
                    target.rmdir()
                backup.rename(target)
    assert changed, "the real scan must reach the scheduled directory change"
    assert_refusal_and_recovery(s, frame, harness, decision, receipt, path, saved, before, got)


@pytest.mark.parametrize("error", [PermissionError, OSError, FileNotFoundError])
def test_pending_run_ledger_stat_error_is_unknown(disk_session, monkeypatch, error):
    """Suppressing lstat errors must not turn intact approval bytes into absence."""
    s = disk_session
    made, decision, receipt, path = pending_approval(s, monkeypatch, with_event=True)
    record = s.frame.boundary.record
    first, = approvals(record)
    ledger_path = record.run_chain(first.task, first.run).path
    history = ledger_path.read_bytes()
    frame = next_frame(s, monkeypatch)
    saved, before = path.read_bytes(), s.imp._State().rows()
    read, lstat = ProjectRecord._read, os.lstat
    reading, attempted = [], []

    def scheduled_read(project, chain):
        if chain.path != ledger_path:
            return read(project, chain)
        reading.append(True)
        try:
            return read(project, chain)
        finally:
            reading.pop()

    def failing_stat(file, *args, **kwargs):
        if reading and Path(file) == ledger_path:
            attempted.append(True)
            raise error("injected run ledger metadata failure")
        return lstat(file, *args, **kwargs)

    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with monkeypatch.context() as patch:
        patch.setattr(ProjectRecord, "_read", scheduled_read)
        patch.setattr(os, "lstat", failing_stat)
        got = s.imp.approve(decision, frame=frame, harness=harness)
    assert attempted
    assert ledger_path.read_bytes() == history
    assert_refusal_and_recovery(s, frame, harness, decision, receipt, path, saved, before, got)


@pytest.mark.parametrize("destination", ["same_event", "same_run", "other_run", "other_task", "other_project"])
def test_record_refuses_second_approval_of_receipt(disk_session, monkeypatch, destination):
    """Different event identities and runs cannot approve the same receipt twice."""
    # LEAD NOTE 2026-12-09 (w4c fu2 r2, ruling 3: one approval per (project, receipt))
    s = disk_session
    pending_approval(s, monkeypatch, with_event=True)
    record = s.frame.boundary.record
    first, = approvals(record)
    task, run = first.task, first.run
    if destination == "other_project":
        record = ProjectRecord("f" * 64)
    if destination in ("other_run", "other_task", "other_project"):
        task = "c" * 64 if destination == "other_task" else task
        run = record.start_run(task, "loop_session", "second-approval", baseline_sha256=T.H)
    second = first if destination == "same_event" else replace(
        first, project=record.project, task=task, run=run, event_id="b" * 64,
        sources=(workflow_source(record.project),))
    if destination == "other_project":
        assert record.append(second)
        run = record.start_run(task, "loop_session", "third-approval", baseline_sha256=T.H)
        second = replace(second, run=run, event_id="d" * 64)
    before = record.run_chain(task, run).path.read_bytes()
    if destination == "same_event":
        # LEAD NOTE 2026-12-09 (w4c fu2 r3, ruling 1: an identical approval retried after a crash is a no-op False)
        assert record.append(second) is False
    else:
        with pytest.raises(EventRefused) as refused:
            record.append(second)
        assert refused.value.code == "G6_E_WORKFLOW_APPROVAL_EXISTS"
    assert record.run_chain(task, run).path.read_bytes() == before
    records = [record] if record is s.frame.boundary.record else [s.frame.boundary.record, record]
    assert all(len(approvals(one)) == 1 for one in records)


@pytest.mark.parametrize("error", [PermissionError, OSError])
def test_chain_stat_error_is_unknown_even_when_name_is_missing(tmp_path, monkeypatch, error):
    """An unreadable stat cannot be declared absent just because no name was listed."""
    path = tmp_path / "missing.jsonl"
    lstat = os.lstat

    def failing_stat(file, *args, **kwargs):
        if Path(file) == path:
            raise error("injected ledger metadata failure")
        return lstat(file, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", failing_stat)
        with pytest.raises(RecordUnreadable) as refused, _settlement():
            Chain(path).entries()
    assert refused.value.code == "G6_E_WORKFLOW_RECORD_UNREADABLE"


def test_missing_ledger_under_readable_parent_is_empty(tmp_path):
    path = tmp_path / "missing.jsonl"
    assert Chain(path).entries() == []
    assert not path.exists()


def test_missing_ledger_under_missing_parent_is_unknown(tmp_path):
    with pytest.raises(RecordUnreadable), _settlement():
        Chain(tmp_path / "missing-parent" / "run.jsonl").entries()


# LEAD NOTE 2026-12-09 (w4c fu2 repair 1, lead note 2): the strict "unknown, not absent" rule applies only
# on the pending-settlement path; ordinary reads keep their fab1d726 behaviour. The two tests above now read
# inside that settlement scope; their intent is unchanged: a stat error or a missing parent there is unknown.
@contextmanager
def _settlement():
    token = _settling.set(True)
    try:
        yield
    finally:
        _settling.reset(token)
