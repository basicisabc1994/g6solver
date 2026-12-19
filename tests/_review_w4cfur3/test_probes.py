"""Review 3: directory preflight is not evidence of the later ledger scan.

Real ProjectRecords, receipts, journal files, state and OS mutexes. Review execution
uses the existing offline kit. Inject filesystem errors or schedule real renames;
never replace the approval reader's return value or alter a recorded event.
"""
from dataclasses import replace
import errno
import json
import os
from pathlib import Path

import pytest

from g6.harness import session_frame as sf
from g6.harness.workflow.record import ProjectRecord
from tests.harness import test_improvement as T
from tests.harness.test_improvement_repair1 import Crash, approved
from tests.workflow.test_typed_writer_units import memory_writer


@pytest.fixture
def disk_session(monkeypatch, tmp_path):
    with pytest.MonkeyPatch.context() as memory_patch:
        memory = memory_writer.__wrapped__(memory_patch)
        s = T.session.__wrapped__(memory, monkeypatch, tmp_path)
        memory_patch.undo()
        record = ProjectRecord(s.frame.boundary.record.project)
        run = record.start_run(T.H, "loop_session", "review-3", baseline_sha256=T.H)
        s.frame._boundary = replace(s.frame.boundary, record=record, run=run)
        s.frame._baseline = s.frame._previous = None
        assert s.frame.snapshot("before").snapshot.status == "written"
        return s


def next_frame(s, monkeypatch):
    record = ProjectRecord("f" * 64)
    run = record.start_run(T.H, "loop_session", "retry", baseline_sha256=T.H)
    boundary = replace(s.frame.boundary, record=record, run=run,
                       session_id="e" * 64, invocation_id="d" * 64)
    frame = sf.Frame(boundary, s.tmp, "task", client="claude_code", attachments=())
    monkeypatch.setattr(frame, "_scan", lambda: s.manifests[-1])
    assert frame.snapshot("before").snapshot.status == "written"
    return frame


def approvals(record):
    return [e for e in record.events() if e.kind == "candidate_approval" and e.data["result"] == "approved"]


def pending(s, monkeypatch, point="pending_with_event", prepared=None):
    harness, made, decision = prepared or approved(s, record=False)
    append, write, row = s.frame.boundary.record.append, sf.write, s.imp._StateLedger.append

    def dying_append(event):
        result = append(event)
        if event.kind == "candidate_approval":
            raise Crash()
        return result

    def dying_write(boundary, kind, data, **kwargs):
        if kind == "candidate_approval":
            raise Crash()
        return write(boundary, kind, data, **kwargs)

    def dying_row(ledger, kind, ident, body):
        if kind == "approval":
            raise Crash()
        return row(ledger, kind, ident, body)

    with monkeypatch.context() as patch:
        if point == "completed":
            patch.setattr(s.imp._StateLedger, "append", dying_row)
        elif point == "pending_with_event":
            patch.setattr(s.frame.boundary.record, "append", dying_append)
        else:
            patch.setattr(sf, "write", dying_write)
        with pytest.raises(Crash):
            s.imp.approve(decision, frame=s.frame, harness=harness)
    with harness._operation():
        receipt = harness.ledger.rows("client_consent")[-1]["_id"]
    path = s.tmp / "home" / "improvement" / "approval_events" / (receipt + ".json")
    assert ("event" in json.loads(path.read_bytes())) == (point == "completed")
    assert not s.imp._of(s.imp._State().rows(), "approval")
    return made, decision, receipt, path


def assert_closed_then_recovers(s, frame, harness, decision, receipt, path, saved, before, got):
    events = approvals(s.frame.boundary.record) + approvals(frame.boundary.record)
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    summary = dict(status=got.status, approved_events=len(events), approved_rows=len(rows),
                   consent=receipt, journal_project=json.loads(path.read_bytes())["boundary"]["project"])
    assert len(events) == 1, ("one receipt has two approved events", summary)
    assert got.status == "blocked" and got.detail.get("code") == "G6_E_WORKFLOW_RECORD_UNREADABLE", summary
    assert got.event.status == "missing" and not got.event.event_id
    assert path.read_bytes() == saved, "refusal changed the pending journal"
    # A fresh read reacquires the real OS mutex; no new row means consent is unused.
    assert s.imp._State().rows() == before, "refusal consumed consent"
    retry = s.imp.approve(decision, frame=frame, harness=harness)
    assert retry.status == "approved" and retry.event.status == "duplicate"
    assert retry.event.event_id == events[0].event_id
    assert s.imp.approve(decision, frame=frame, harness=harness).status == "invalid"
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(rows) == 1 and rows[0]["consent"] == receipt
    assert len(approvals(s.frame.boundary.record) + approvals(frame.boundary.record)) == 1


@pytest.mark.parametrize("level", ["tasks", "task", "runs"])
@pytest.mark.parametrize("damage", ["file", "missing"])
def test_destination_changes_after_preflight(disk_session, monkeypatch, level, damage):
    """Rename after preflight's last list succeeds, before events() checks is_dir()."""
    s = disk_session
    made, decision, receipt, path = pending(s, monkeypatch)
    record = s.frame.boundary.record
    first, = approvals(record)
    frame = next_frame(s, monkeypatch)
    tasks = record.root / "tasks"
    runs = tasks / first.task / "runs"
    damaged = {"tasks": tasks, "task": tasks / first.task, "runs": runs}[level]
    backup = s.tmp / "saved-destination"
    saved, before = path.read_bytes(), s.imp._State().rows()
    original_iterdir = Path.iterdir
    changed = []

    def list_then_change(folder):
        yield from original_iterdir(folder)
        if folder == runs and not changed:
            damaged.rename(backup)
            if damage == "file":
                damaged.write_bytes(b"not a folder\n")
            changed.append(True)

    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "iterdir", list_then_change)
        try:
            got = s.imp.approve(decision, frame=frame, harness=harness)
        finally:
            if changed:
                if damage == "file":
                    damaged.unlink()
                backup.rename(damaged)
    assert changed, "did not reach the scheduled filesystem change"
    assert_closed_then_recovers(s, frame, harness, decision, receipt, path, saved, before, got)


@pytest.mark.parametrize("error", [PermissionError, OSError, FileNotFoundError])
def test_ledger_read_error_is_unknown(disk_session, monkeypatch, error):
    s = disk_session
    made, decision, receipt, path = pending(s, monkeypatch)
    record = s.frame.boundary.record
    first, = approvals(record)
    chain = record.run_chain(first.task, first.run).path
    frame = next_frame(s, monkeypatch)
    saved, before = path.read_bytes(), s.imp._State().rows()
    read_bytes = Path.read_bytes
    attempted = []

    def unreadable(file):
        if file == chain:
            attempted.append(True)
            raise error("injected run ledger read failure")
        return read_bytes(file)

    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", unreadable)
        got = s.imp.approve(decision, frame=frame, harness=harness)
    assert attempted
    assert_closed_then_recovers(s, frame, harness, decision, receipt, path, saved, before, got)


@pytest.mark.parametrize("error", [PermissionError, OSError, FileNotFoundError])
@pytest.mark.parametrize("point", ["pending_with_event", "completed"])
def test_run_ledger_stat_error_is_not_absence(disk_session, monkeypatch, error, point):
    """An OSError from the real reader's existence probe must not become empty history."""
    s = disk_session
    made, decision, receipt, path = pending(s, monkeypatch, point)
    record = s.frame.boundary.record
    first, = approvals(record)
    chain_path = record.run_chain(first.task, first.run).path
    history = chain_path.read_bytes()
    frame = next_frame(s, monkeypatch)
    saved, before = path.read_bytes(), s.imp._State().rows()
    read, lstat = ProjectRecord._read, os.lstat
    reading, attempted = [], []

    def real_read_with_stat_failure(project, chain):
        # Schedule failure after _run_ids validated this file, while _read is
        # actually reading it. Return the production reader's unmodified result.
        if chain.path != chain_path:
            return read(project, chain)
        reading.append(True)
        try:
            return read(project, chain)
        finally:
            reading.pop()

    def unreadable(file, *args, **kwargs):
        if reading and Path(file) == chain_path:
            attempted.append(True)
            code = errno.EACCES if error is PermissionError else errno.ENOENT if error is FileNotFoundError else errno.EIO
            raise error(code, "injected run ledger stat failure", str(file))
        return lstat(file, *args, **kwargs)

    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with monkeypatch.context() as patch:
        patch.setattr(ProjectRecord, "_read", real_read_with_stat_failure)
        patch.setattr(os, "lstat", unreadable)
        got = s.imp.approve(decision, frame=frame, harness=harness)
    assert attempted, "the production reader never attempted the failing stat"
    assert chain_path.read_bytes() == history, "the original ledger must stay byte-for-byte intact"
    assert_closed_then_recovers(s, frame, harness, decision, receipt, path, saved, before, got)


@pytest.mark.parametrize("point", ["pending_with_event", "completed"])
@pytest.mark.parametrize("damage", ["directory", "bad_json", "permission_error", "oserror"])
def test_run_file_damage_refuses_without_consumption(disk_session, monkeypatch, point, damage):
    s = disk_session
    made, decision, receipt, path = pending(s, monkeypatch, point)
    record = s.frame.boundary.record
    first, = approvals(record)
    chain = record.run_chain(first.task, first.run).path
    frame = next_frame(s, monkeypatch)
    saved, before, history = path.read_bytes(), s.imp._State().rows(), chain.read_bytes()
    backup = s.tmp / "saved-run"
    read_bytes = Path.read_bytes

    def unreadable(file):
        if file == chain:
            raise (PermissionError if damage == "permission_error" else OSError)("injected ledger failure")
        return read_bytes(file)

    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with monkeypatch.context() as patch:
        if damage == "directory":
            chain.rename(backup)
            chain.mkdir()
        elif damage == "bad_json":
            chain.write_bytes(b"not JSON\n")
        else:
            patch.setattr(Path, "read_bytes", unreadable)
        try:
            got = s.imp.approve(decision, frame=frame, harness=harness)
        finally:
            if damage == "directory":
                chain.rmdir()
                backup.rename(chain)
            elif damage == "bad_json":
                chain.write_bytes(history)
    assert_closed_then_recovers(s, frame, harness, decision, receipt, path, saved, before, got)


@pytest.mark.parametrize("point", ["pending_without_event", "pending_with_event", "completed"])
def test_readable_empty_closed_and_completed_destinations(disk_session, monkeypatch, point):
    s = disk_session
    made, decision, receipt, path = pending(s, monkeypatch, point)
    record = s.frame.boundary.record
    assert s.frame.close().status == "written"
    frame = next_frame(s, monkeypatch)
    # For an empty destination, leave all three folders listable but no run file.
    if point == "pending_without_event":
        runs = record.root / "tasks" / s.frame.boundary.task / "runs"
        for file in runs.iterdir():
            file.unlink()
    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    got = s.imp.approve(decision, frame=frame, harness=harness)
    assert got.status == "approved", got
    assert got.event.status == ("written" if point == "pending_without_event" else "duplicate")
    events = approvals(record) + approvals(frame.boundary.record)
    assert len(events) == 1 and events[0].data["approval_sha256"] == receipt
    assert json.loads(path.read_bytes())["event"] == events[0].event_id
    assert s.imp.approve(decision, frame=frame, harness=harness).status == "invalid"
    assert len(approvals(record) + approvals(frame.boundary.record)) == 1


@pytest.mark.parametrize("level", ["tasks", "task", "runs"])
@pytest.mark.parametrize("damage", ["file", "oserror"])
def test_unused_receipt_refuses_unknown_then_writes_once(disk_session, monkeypatch, level, damage):
    """No event yet is insufficient to void an unreadable pending destination."""
    s = disk_session
    made, decision, receipt, path = pending(s, monkeypatch, "pending_without_event")
    record = s.frame.boundary.record
    assert s.frame.close().status == "written"
    frame = next_frame(s, monkeypatch)
    tasks = record.root / "tasks"
    damaged = {"tasks": tasks, "task": tasks / s.frame.boundary.task,
               "runs": tasks / s.frame.boundary.task / "runs"}[level]
    backup = s.tmp / "saved-empty-destination"
    saved, before = path.read_bytes(), s.imp._State().rows()
    iterdir = Path.iterdir

    def unreadable(folder):
        if folder == damaged:
            raise OSError("injected pending destination scan failure")
        return iterdir(folder)

    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with monkeypatch.context() as patch:
        if damage == "file":
            damaged.rename(backup)
            damaged.write_bytes(b"not a directory\n")
        else:
            patch.setattr(Path, "iterdir", unreadable)
        try:
            got = s.imp.approve(decision, frame=frame, harness=harness)
        finally:
            if damage == "file":
                damaged.unlink()
                backup.rename(damaged)
    assert got.status == "blocked" and got.detail.get("code") == "G6_E_WORKFLOW_RECORD_UNREADABLE", got
    assert got.event.status == "missing" and not got.event.event_id
    assert path.read_bytes() == saved
    assert s.imp._State().rows() == before
    assert not approvals(record) and not approvals(frame.boundary.record)
    retry = s.imp.approve(decision, frame=frame, harness=harness)
    assert retry.status == "approved" and retry.event.status == "written"
    assert s.imp.approve(decision, frame=frame, harness=harness).status == "invalid"
    events = approvals(record) + approvals(frame.boundary.record)
    assert len(events) == 1 and events[0].data["approval_sha256"] == receipt
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(rows) == 1 and rows[0]["consent"] == receipt


def test_unknown_other_receipt_does_not_block_unrelated_project(disk_session, monkeypatch):
    from g6.metaharness import adapt
    from tests.harness.test_improvement_fu import two_stage_workflow

    s = disk_session
    made = two_stage_workflow(s.imp)
    harness = adapt(made["workflow"], made["factory"], clock=T.rig.Clock())
    assert harness.confirm("Ada")["code"] == "G6_E_META_CONFIRMED"
    _, first = T.drafted(s, harness, "first")
    assert first.status == "recommended"
    old = first.detail["decision_digest"]
    assert T.person_approves(s.imp, made, old)["code"] == "G6_E_META_ACTIVATED"
    _, _, old_receipt, path = pending(s, monkeypatch, prepared=(harness, made, old))
    saved = path.read_bytes()
    _, second = T.drafted(s, harness, "second", delta={"extra_checks": ["edge", "other"]})
    assert second.status == "recommended", second
    new = second.detail["decision_digest"]
    assert T.person_approves(s.imp, made, new)["code"] == "G6_E_META_ACTIVATED"
    frame = next_frame(s, monkeypatch)
    tasks = s.frame.boundary.record.root / "tasks"
    backup = s.tmp / "unreadable-unrelated-receipt"
    tasks.rename(backup)
    tasks.write_bytes(b"not a directory\n")
    try:
        got = s.imp.approve(new, frame=frame, harness=T.surface(s.imp, made).harness(s.imp.WORKFLOW))
    finally:
        tasks.unlink()
        backup.rename(tasks)
    assert got.status == "approved", got
    assert path.read_bytes() == saved
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(rows) == 1 and rows[0]["decision"] == new and rows[0]["consent"] != old_receipt
    assert len(approvals(s.frame.boundary.record)) == len(approvals(frame.boundary.record)) == 1
