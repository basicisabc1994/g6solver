"""Review 2 probes. Production and original fixture kit come from a named git archive.

No model executor is used. ProjectRecord, typed writes, state storage and locks are real.
"""
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import time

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
        run = record.start_run(T.H, "loop_session", "disk-session", baseline_sha256=T.H)
        s.frame._boundary = replace(s.frame.boundary, record=record, run=run)
        s.frame._baseline = s.frame._previous = None
        assert s.frame.snapshot("before").snapshot.status == "written"
        return s


def next_frame(s, monkeypatch, project="f" * 64):
    record = ProjectRecord(project)
    run = record.start_run(T.H, "loop_session", "restart", baseline_sha256=T.H)
    boundary = replace(s.frame.boundary, record=record, run=run,
                       session_id="e" * 64, invocation_id="d" * 64)
    frame = sf.Frame(boundary, s.tmp, "task", client="claude_code", attachments=())
    monkeypatch.setattr(frame, "_scan", lambda: s.manifests[-1])
    assert frame.snapshot("before").snapshot.status == "written"
    return frame


def approvals(record):
    return [e for e in record.events() if e.kind == "candidate_approval" and e.data["result"] == "approved"]


def journal(s, receipt):
    return s.tmp / "home" / "improvement" / "approval_events" / (receipt + ".json")


def crash(s, monkeypatch, harness, decision, point):
    append_row = s.imp._StateLedger.append
    append_event = s.frame.boundary.record.append
    write = sf.write

    def dying_row(ledger, kind, ident, body):
        if kind == "approval":
            raise Crash()
        return append_row(ledger, kind, ident, body)

    def dying_append(event):
        result = append_event(event)
        if event.kind == "candidate_approval":
            raise Crash()
        return result

    def dying_write(boundary, kind, data, **kwargs):
        if kind == "candidate_approval":
            raise Crash()
        return write(boundary, kind, data, **kwargs)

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
    assert not s.imp._of(s.imp._State().rows(), "approval")
    return receipt


def refused_without_consumption(s, got, before):
    # Reading state reacquires the actual OS mutex after the refusal.
    assert s.imp._State().rows() == before, "refusal consumed consent or wrote a row"
    assert got.status == "blocked", got
    assert got.detail.get("code") == "G6_E_WORKFLOW_RECORD_UNREADABLE", got
    assert got.event.status == "missing" and not got.event.event_id


@pytest.mark.parametrize("damage", ["task", "run", "event", "seq", "other_receipt", "other_project"])
def test_completed_locator_checks_each_binding(disk_session, monkeypatch, damage):
    s = disk_session
    harness, made, decision = approved(s, record=False)
    receipt = crash(s, monkeypatch, harness, decision, "completed")
    path = journal(s, receipt)
    saved = path.read_bytes()
    entry = json.loads(saved)
    first, = approvals(s.frame.boundary.record)
    frame = next_frame(s, monkeypatch)
    if damage in ("task", "run"):
        entry["boundary"][damage] = "9" * (64 if damage == "task" else 32)
    elif damage == "event":
        entry["event"] = "9" * 64
    elif damage == "seq":
        entry["seq"] += 1
    else:
        target = s.frame if damage == "other_receipt" else frame
        payload = {k: v for k, v in first.data.items()
                   if k not in ("w_version", "session_id", "seq", "phase", "invocation_id")}
        if damage == "other_receipt":
            payload["approval_sha256"] = "9" * 64
        other = sf.write(target.boundary, "candidate_approval", payload, occurrence_id="8" * 64)
        assert other.status == "written"
        entry.update(event=other.event_id, seq=other.seq)
    path.write_text(json.dumps(entry), encoding="utf-8")
    before = s.imp._State().rows()
    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    got = s.imp.approve(decision, frame=frame, harness=harness)
    refused_without_consumption(s, got, before)
    path.write_bytes(saved)
    retry = s.imp.approve(decision, frame=frame, harness=harness)
    assert retry.status == "approved" and retry.event.event_id == first.event_id


@pytest.mark.parametrize("point", ["completed", "pending_with_event"])
@pytest.mark.parametrize("error", [OSError, RuntimeError, RecursionError, MemoryError])
def test_reader_errors_are_closed_and_retryable(disk_session, monkeypatch, point, error):
    s = disk_session
    harness, made, decision = approved(s, record=False)
    crash(s, monkeypatch, harness, decision, point)
    frame = next_frame(s, monkeypatch)
    before = s.imp._State().rows()
    original_events = ProjectRecord.events

    def bad_reader(record, **kwargs):
        if record.project == s.frame.boundary.record.project:
            raise error("injected original ledger read failure")
        return original_events(record, **kwargs)

    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with monkeypatch.context() as patch:
        patch.setattr(ProjectRecord, "events", bad_reader)
        got = s.imp.approve(decision, frame=frame, harness=harness)
    refused_without_consumption(s, got, before)
    retry = s.imp.approve(decision, frame=frame, harness=harness)
    assert retry.status == "approved" and retry.event.status == "duplicate"
    assert len(approvals(s.frame.boundary.record) + approvals(frame.boundary.record)) == 1


@pytest.mark.parametrize("shape", ["tasks_file", "runs_file"])
def test_pending_unreadable_destination_is_not_void(disk_session, monkeypatch, shape):
    """A durable approved event must not disappear behind an unreadable path/empty chain."""
    s = disk_session
    harness, made, decision = approved(s, record=False)
    receipt = crash(s, monkeypatch, harness, decision, "pending_with_event")
    first, = approvals(s.frame.boundary.record)
    assert "event" not in json.loads(journal(s, receipt).read_bytes())
    frame = next_frame(s, monkeypatch)
    record = s.frame.boundary.record
    chain = record.run_chain(first.task, first.run).path
    damaged = record.root / "tasks" if shape == "tasks_file" else chain.parent if shape == "runs_file" else chain
    backup = s.tmp / "original-history"
    damaged.rename(backup)
    damaged.write_bytes(b"not a directory\n" if shape != "empty_run" else b"")
    before = s.imp._State().rows()
    try:
        got = s.imp.approve(decision, frame=frame, harness=T.surface(s.imp, made).harness(s.imp.WORKFLOW))
    finally:
        damaged.unlink()
        backup.rename(damaged)
    events = approvals(record) + approvals(frame.boundary.record)
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    summary = dict(status=got.status, approved_events=len(events), approved_rows=len(rows),
                   consumed=[r["consent"] for r in rows], receipt=receipt,
                   projects=[e.project for e in events],
                   journal_project=json.loads(journal(s, receipt).read_bytes())["boundary"]["project"])
    assert len(events) == 1, ("unreadable original was voided, creating a second approved event", summary)
    assert got.status == "blocked" and got.event.status == "missing", got
    assert s.imp._State().rows() == before
    retry = s.imp.approve(decision, frame=frame, harness=T.surface(s.imp, made).harness(s.imp.WORKFLOW))
    assert retry.status == "approved" and retry.event.event_id == first.event_id


@pytest.mark.parametrize("point", ["completed", "pending_with_event", "pending_without_event"])
def test_real_crash_cross_project_retry_exactly_once(disk_session, monkeypatch, point):
    s = disk_session
    harness, made, decision = approved(s, record=False)
    receipt = crash(s, monkeypatch, harness, decision, point)
    assert s.frame.close().status == "written"
    frame = next_frame(s, monkeypatch)
    got = s.imp.approve(decision, frame=frame, harness=T.surface(s.imp, made).harness(s.imp.WORKFLOW))
    assert got.status == "approved", got
    events = approvals(s.frame.boundary.record) + approvals(frame.boundary.record)
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(events) == len(rows) == 1
    assert rows[0]["consent"] == receipt and rows[0]["event"] == events[0].event_id == got.event.event_id
    assert s.imp.activate(decision, frame=frame, harness=T.surface(s.imp, made).harness(s.imp.WORKFLOW)).status == "recorded"


@pytest.mark.parametrize("point", ["pending_without_event", "pending_with_event"])
def test_two_project_retries_race_pending_replacement(disk_session, monkeypatch, point):
    s = disk_session
    harness, _, decision = approved(s, record=False)
    crash(s, monkeypatch, harness, decision, point)
    assert s.frame.close().status == "written"
    folder = s.tmp / "barrier"
    folder.mkdir()
    worker = str(Path(__file__).with_name("process_worker.py"))
    records = [ProjectRecord(str(i + 1) * 64) for i in range(2)]
    runs = [r.start_run(T.H, "loop_session", "race", baseline_sha256=T.H) for r in records]
    children = [subprocess.Popen([sys.executable, "-B", worker, str(s.tmp), str(folder), decision,
                r.project, run, str(i + 3) * 64, str(i)], stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True) for i, (r, run) in enumerate(zip(records, runs))]
    try:
        deadline = time.monotonic() + 30
        while not all((folder / f"ready-{i}").exists() for i in range(2)):
            assert not any(c.poll() is not None for c in children), [
                c.communicate(timeout=2)[0] if c.poll() is not None else "running" for c in children]
            assert time.monotonic() < deadline, "approval processes failed to reach barrier"
            time.sleep(0.02)
        (folder / "go").write_text("go", encoding="ascii")
        outputs = [c.communicate(timeout=30)[0] for c in children]
        assert [c.returncode for c in children] == [0, 0], outputs
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
                child.wait()
    results = [json.loads((folder / f"result-{i}").read_text()) for i in range(2)]
    assert len({r["pid"] for r in results}) == 2
    assert sorted(r["status"] for r in results) == ["approved", "invalid"], results
    events = [e for record in [s.frame.boundary.record, *records] for e in approvals(record)]
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(events) == len(rows) == 1
    assert events[0].event_id == rows[0]["event"]


@pytest.mark.parametrize("source", ["older_run", "foreign_project_file"])
def test_fallback_scan_respects_project_and_reuses_older_run(disk_session, monkeypatch, source):
    s = disk_session
    harness, made, decision = approved(s, record=False)
    receipt = crash(s, monkeypatch, harness, decision, "completed")
    original = s.frame.boundary.record
    first, = approvals(original)
    path = journal(s, receipt)
    saved = path.read_bytes()
    path.unlink()  # Exercise the pre-journal compatibility scan.
    frame = next_frame(s, monkeypatch, project=original.project if source == "older_run" else "f" * 64)
    before = s.imp._State().rows()
    target = frame.boundary.record.run_chain(frame.boundary.task, frame.boundary.run).path
    target_saved = target.read_bytes()
    if source == "foreign_project_file":
        target.write_bytes(original.run_chain(first.task, first.run).path.read_bytes())
    try:
        got = s.imp.approve(decision, frame=frame, harness=T.surface(s.imp, made).harness(s.imp.WORKFLOW))
        if source == "older_run":
            assert got.status == "approved" and got.event.status == "duplicate"
            assert got.event.event_id == first.event_id
            assert len(approvals(original)) == 1
        else:
            refused_without_consumption(s, got, before)
    finally:
        if source == "foreign_project_file":
            target.write_bytes(target_saved)
            path.write_bytes(saved)


@pytest.mark.parametrize("point", ["completed", "pending_with_event"])
def test_interpreter_exit_after_event_cross_project_retry(disk_session, monkeypatch, point):
    s = disk_session
    harness, made, decision = approved(s, record=False)
    boundary = s.frame.boundary
    worker = str(Path(__file__).with_name("crash_worker.py"))
    child = subprocess.run([sys.executable, "-B", worker, str(s.tmp), decision,
                            boundary.record.project, boundary.run, boundary.session_id, point],
                           capture_output=True, text=True, timeout=30)
    assert child.returncode == 73, child.stdout + child.stderr
    first, = approvals(boundary.record)
    assert not s.imp._of(s.imp._State().rows(), "approval")
    frame = next_frame(s, monkeypatch)
    got = s.imp.approve(decision, frame=frame, harness=T.surface(s.imp, made).harness(s.imp.WORKFLOW))
    assert got.status == "approved" and got.event.status == "duplicate", got
    events = approvals(boundary.record) + approvals(frame.boundary.record)
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(events) == len(rows) == 1
    assert rows[0]["event"] == first.event_id == got.event.event_id
    assert s.imp.activate(decision, frame=frame, harness=T.surface(s.imp, made).harness(s.imp.WORKFLOW)).status == "recorded"


