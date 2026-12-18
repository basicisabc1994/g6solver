# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Settlement uncertainty preserves consent; record approvals are keyed by project and receipt."""
from dataclasses import replace
import errno
import json
import os
from pathlib import Path

import pytest

from g6.core.ledger import ChainLedger
from g6.core.storage import state_path
from g6.harness.workflow._store import RecordUnreadable
from g6.harness.workflow.record import EventRefused, ProjectRecord, workflow_source
from g6.harness.workflow.typed_writer import append_typed
from tests.harness import test_improvement as T
from tests.harness.test_improvement_fu import disk_session  # noqa: F401
from tests.harness.test_improvement_fu_repair1 import approvals, next_frame
from tests.harness.test_improvement_fu_repair2 import pending_approval
from tests.harness.test_improvement_repair1 import Crash
from tests.workflow.kit import OTHER_PROJECT, OTHER_TASK, PROJECT, TASK, event, started


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


@pytest.mark.parametrize("target", ["ledger", "journal"])
def test_present_then_missing_is_unknown_and_retryable(disk_session, monkeypatch, target):
    """A late exists() must not erase evidence already seen by this settlement."""
    s = disk_session
    made, decision, receipt, path = pending_approval(s, monkeypatch, with_event=True)
    original = s.frame.boundary.record
    first, = approvals(original)
    ledger_path = original.run_chain(first.task, first.run).path
    frame = next_frame(s, monkeypatch)
    saved, history, before = path.read_bytes(), ledger_path.read_bytes(), s.imp._State().rows()
    stat, init = Path.stat, ChainLedger.__init__
    reading, attempted = [], []

    def scheduled_init(ledger, file=None, **kwargs):
        reading.append(file is not None and Path(file) == ledger_path)
        try:
            return init(ledger, file, **kwargs)
        finally:
            reading.pop()

    def missing(file, *args, **kwargs):
        if (target == "journal" and file == path or target == "ledger" and file == ledger_path
                and reading and reading[-1]):
            attempted.append(True)
            raise FileNotFoundError(errno.ENOENT, "injected late stat failure", str(file))
        return stat(file, *args, **kwargs)

    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with monkeypatch.context() as patch:
        patch.setattr(ChainLedger, "__init__", scheduled_init)
        patch.setattr(Path, "stat", missing)
        got = s.imp.approve(decision, frame=frame, harness=harness)
    assert attempted
    assert got.status == "blocked" and got.detail.get("code") == "G6_E_WORKFLOW_RECORD_UNREADABLE"
    assert got.event.status == "missing" and not got.event.event_id
    assert path.read_bytes() == saved
    assert ledger_path.read_bytes() == history
    assert s.imp._State().rows() == before
    retry = s.imp.approve(decision, frame=frame, harness=harness)
    assert retry.status == "approved" and retry.event.status == "duplicate"
    assert retry.event.event_id == first.event_id
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(rows) == 1 and rows[0]["consent"] == receipt
    assert len(approvals(original) + approvals(frame.boundary.record)) == 1


def test_consistently_absent_destination_settles_void(disk_session, monkeypatch):
    s = disk_session
    made, decision, receipt, path = pending_approval(s, monkeypatch, with_event=False)
    original = s.frame.boundary.record
    # Retain the readable destination directories, with no run file from the first scan onward.
    original.run_chain(s.frame.boundary.task, s.frame.boundary.run).path.unlink()
    frame = next_frame(s, monkeypatch)
    got = s.imp.approve(decision, frame=frame, harness=T.surface(s.imp, made).harness(s.imp.WORKFLOW))
    assert got.status == "approved" and got.event.status == "written"
    assert not approvals(original)
    one, = approvals(frame.boundary.record)
    assert one.data["approval_sha256"] == receipt
    assert json.loads(path.read_bytes())["boundary"]["project"] == frame.boundary.record.project


def test_present_run_removed_before_read_is_unknown(disk_session, monkeypatch):
    """A second, empty directory listing cannot undo the scan's positive observation."""
    s = disk_session
    made, decision, _, path = pending_approval(s, monkeypatch, with_event=True)
    original = s.frame.boundary.record
    first, = approvals(original)
    ledger_path = original.run_chain(first.task, first.run).path
    backup = s.tmp / "saved-run"
    frame = next_frame(s, monkeypatch)
    saved, before = path.read_bytes(), s.imp._State().rows()
    read = ProjectRecord._read

    def remove_before_read(record, chain):
        if chain.path != ledger_path:
            return read(record, chain)
        ledger_path.rename(backup)
        try:
            return read(record, chain)
        finally:
            backup.rename(ledger_path)

    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with monkeypatch.context() as patch:
        patch.setattr(ProjectRecord, "_read", remove_before_read)
        got = s.imp.approve(decision, frame=frame, harness=harness)
    assert got.status == "blocked" and got.detail.get("code") == "G6_E_WORKFLOW_RECORD_UNREADABLE"
    assert path.read_bytes() == saved
    assert s.imp._State().rows() == before
    retry = s.imp.approve(decision, frame=frame, harness=harness)
    assert retry.status == "approved" and retry.event.event_id == first.event_id


@pytest.mark.parametrize("value", ["", None, 0, False, [], 1, True, 1.5, (), "bad", "A" * 64, "a" * 63, "a" * 65])
def test_raw_invalid_receipt_is_refused_before_store_access(record, monkeypatch, value):
    run = started(record)
    candidate = event(run, "candidate_approval", "invalid", data={"result": "approved", "approval_sha256": value})
    chain = record.run_chain(TASK, run)
    before = chain.path.read_bytes()

    def no_store_access(*args):
        pytest.fail("receipt validation must precede run lookup")

    with monkeypatch.context() as patch:
        patch.setattr(record, "run_chain", no_store_access)
        with pytest.raises(EventRefused) as refused:
            record.append(candidate)
    assert refused.value.code == "field_type"
    assert chain.path.read_bytes() == before
    assert not state_path("improvement", "record_approvals").exists()


def write_approval(record, task, run):
    return append_typed(record, task, run, "candidate_approval", session_id="d" * 64, phase="unknown",
        data=dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result="approved",
                  generation=0, approval_sha256="a" * 64))


@pytest.mark.parametrize("writer", ["raw", "typed"])
@pytest.mark.parametrize("point", ["pending", "completed"])
@pytest.mark.parametrize("target", ["locator", "record"])
@pytest.mark.parametrize("error", [PermissionError, OSError, FileNotFoundError])
def test_unknown_receipt_guard_preserves_single_approval(record, tmp_path, monkeypatch, writer, point, target, error):
    run = started(record)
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
                write_approval(record, TASK, run)
        else:
            assert write_approval(record, TASK, run).status == "written"
    first, = approvals(record)
    locator = state_path("improvement", "record_approvals", "a" * 64 + ".json")
    saved = locator.read_bytes()
    original = record.root / "tasks" / TASK
    backup = tmp_path / "saved-original-task"
    if target == "locator":
        original.rename(backup)
    new_run = started(record, "second", task=OTHER_TASK)
    chain = record.run_chain(OTHER_TASK, new_run)
    before = chain.path.read_bytes()
    lstat = os.lstat

    def unreadable(file, *args, **kwargs):
        damaged = locator if target == "locator" else record.run_chain(TASK, run).path
        if Path(file) == damaged:
            raise error(errno.ENOENT if error is FileNotFoundError else errno.EACCES, "injected guard read failure")
        return lstat(file, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", unreadable)
        try:
            if writer == "raw":
                second = replace(first, task=OTHER_TASK, run=new_run, event_id="e" * 64)
                with pytest.raises(RecordUnreadable) as refused:
                    record.append(second)
                assert refused.value.code == "G6_E_WORKFLOW_RECORD_UNREADABLE"
            else:
                result = write_approval(record, OTHER_TASK, new_run)
                assert result.status == "missing" and result.missing == ("record_unreadable",)
        finally:
            if target == "locator":
                backup.rename(original)
    assert chain.path.read_bytes() == before
    assert locator.read_bytes() == saved
    assert len(approvals(record)) == 1
    # The refused writer released its mutex and retained the original task's guard.
    retry = write_approval(record, OTHER_TASK, new_run)
    assert retry.status == "missing" and retry.missing == ("G6_E_WORKFLOW_APPROVAL_EXISTS",)
    assert len(approvals(record)) == 1


@pytest.mark.parametrize("legacy", [False, True])
def test_each_project_can_approve_receipt_once_and_retains_its_guard(record, legacy):
    run = started(record)
    assert write_approval(record, TASK, run).status == "written"
    first, = approvals(record)
    if legacy:
        path = state_path("improvement", "record_approvals", "a" * 64 + ".json")
        path.write_text(json.dumps(dict(project=record.project, task=TASK, run=run, event=first.event_id)),
                        encoding="utf-8")
    other = ProjectRecord(OTHER_PROJECT)
    other_run = started(other)
    second = replace(first, project=other.project, run=other_run, event_id="e" * 64,
                     sources=(workflow_source(other.project),))
    assert other.append(second)
    for target in (record, other):
        new_run = started(target, "second", task=OTHER_TASK)
        before = target.run_chain(OTHER_TASK, new_run).path.read_bytes()
        result = write_approval(target, OTHER_TASK, new_run)
        assert result.status == "missing" and result.missing == ("G6_E_WORKFLOW_APPROVAL_EXISTS",)
        assert target.run_chain(OTHER_TASK, new_run).path.read_bytes() == before
        assert len(approvals(target)) == 1
