# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Pending approval destinations are unknown until their folders can be scanned.

Keep real ProjectRecords, writer sessions, receipts and mutexes. Inject read errors
at directory enumeration, without changing permissions or replacing the temp fixture.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from g6.harness import session_frame as sf
from tests.harness import test_improvement as T
from tests.harness.test_improvement_fu import disk_session  # noqa: F401
from tests.harness.test_improvement_fu_repair1 import approvals, journal, next_frame
from tests.harness.test_improvement_repair1 import Crash, approved


def pending_approval(s, monkeypatch, *, with_event):
    harness, made, decision = approved(s, record=False)
    append, write = s.frame.boundary.record.append, sf.write

    def crash_after_event(event):
        result = append(event)
        if event.kind == "candidate_approval":
            raise Crash()
        return result

    def crash_before_event(boundary, kind, data, **kwargs):
        if kind == "candidate_approval":
            raise Crash()
        return write(boundary, kind, data, **kwargs)

    with monkeypatch.context() as patch:
        if with_event:
            patch.setattr(s.frame.boundary.record, "append", crash_after_event)
        else:
            patch.setattr(sf, "write", crash_before_event)
        with pytest.raises(Crash):
            s.imp.approve(decision, frame=s.frame, harness=harness)
    with harness._operation():
        receipt = harness.ledger.rows("client_consent")[-1]["_id"]
    path = journal(s, receipt)
    assert "event" not in json.loads(path.read_bytes())
    assert not s.imp._of(s.imp._State().rows(), "approval")
    return made, decision, receipt, path


@pytest.mark.parametrize("folder", ["tasks", "task", "runs"])
@pytest.mark.parametrize("damage", ["file", "missing", "oserror", "permission_error"])
def test_unknown_pending_destination_preserves_receipt(disk_session, monkeypatch, folder, damage):
    """Treating an unreadable scan as empty must never create another approved event."""
    s = disk_session
    made, decision, receipt, path = pending_approval(s, monkeypatch, with_event=True)
    record = s.frame.boundary.record
    first, = approvals(record)
    frame = next_frame(s, monkeypatch)
    tasks = record.root / "tasks"
    damaged = {"tasks": tasks, "task": tasks / first.task, "runs": tasks / first.task / "runs"}[folder]
    backup = s.tmp / "saved-approval-destination"
    saved = path.read_bytes()
    before = s.imp._State().rows()
    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    iterdir = Path.iterdir

    def unreadable(folder_path):
        if folder_path == damaged:
            error = PermissionError if damage == "permission_error" else OSError
            raise error("injected destination scan failure")
        return iterdir(folder_path)

    with monkeypatch.context() as patch:
        if damage in ("file", "missing"):
            damaged.rename(backup)
            if damage == "file":
                damaged.write_bytes(b"not a folder\n")
        else:
            patch.setattr(Path, "iterdir", unreadable)
        try:
            got = s.imp.approve(decision, frame=frame, harness=harness)
        finally:
            if damage in ("file", "missing"):
                if damage == "file":
                    damaged.unlink()
                backup.rename(damaged)

    assert got.status == "blocked"
    assert got.detail["code"] == "G6_E_WORKFLOW_RECORD_UNREADABLE"
    assert got.event.status == "missing" and not got.event.event_id
    assert path.read_bytes() == saved  # Still pending at the original destination.
    # Reading rows reacquires the real mutex; no approval row means consent is unused.
    assert s.imp._State().rows() == before
    assert len(approvals(record) + approvals(frame.boundary.record)) == 1
    assert first.data["approval_sha256"] == receipt
    retry = s.imp.approve(decision, frame=frame, harness=harness)
    assert retry.status == "approved" and retry.event.status == "duplicate"
    assert retry.event.event_id == first.event_id
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(rows) == 1 and rows[0]["consent"] == receipt
    assert len(approvals(record) + approvals(frame.boundary.record)) == 1


def test_readable_pending_destination_without_approval_is_voided(disk_session, monkeypatch):
    """Failing closed must still let a positively empty destination release the receipt."""
    s = disk_session
    made, decision, receipt, path = pending_approval(s, monkeypatch, with_event=False)
    record = s.frame.boundary.record
    assert not approvals(record)
    assert s.frame.close().status == "written"
    frame = next_frame(s, monkeypatch)
    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    got = s.imp.approve(decision, frame=frame, harness=harness)
    assert got.status == "approved" and got.event.status == "written"
    assert not approvals(record)
    event, = approvals(frame.boundary.record)
    assert event.data["approval_sha256"] == receipt
    completed = json.loads(path.read_bytes())
    assert completed["boundary"]["project"] == frame.boundary.record.project
    assert completed["event"] == event.event_id
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(rows) == 1 and rows[0]["consent"] == receipt
    assert s.imp.approve(decision, frame=frame, harness=harness).status == "invalid"
    assert len(approvals(record) + approvals(frame.boundary.record)) == 1
