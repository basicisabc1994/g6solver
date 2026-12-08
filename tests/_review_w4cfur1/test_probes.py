"""Offline adversarial follow-up review; production comes from run.py's named archive.

Only review executors/scanning and the known Windows snapshot-copy issue are
substituted by the existing test kit. Storage, typed writers and mutexes are real.
"""
from contextlib import contextmanager
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

from tests.harness import test_improvement as T
from tests.harness.test_improvement_repair1 import Crash, approved
from tests.workflow.test_typed_writer_units import memory_writer


@pytest.fixture
def disk_session(monkeypatch, tmp_path):
    from g6.harness.workflow.record import ProjectRecord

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


def next_frame(s, monkeypatch, *, project="f" * 64):
    from g6.harness import session_frame as sf
    from g6.harness.workflow.record import ProjectRecord

    record = ProjectRecord(project)
    run = record.start_run(T.H, "loop_session", "restart", baseline_sha256=T.H)
    boundary = replace(s.frame.boundary, record=record, run=run,
                       session_id="e" * 64, invocation_id="d" * 64)
    frame = sf.Frame(boundary, s.tmp, "task", client="claude_code", attachments=())
    monkeypatch.setattr(frame, "_scan", lambda: s.manifests[-1])
    assert frame.snapshot("before").snapshot.status == "written"
    return frame


def crash_before_row(s, monkeypatch, harness, decision):
    append = s.imp._StateLedger.append

    def crash(ledger, kind, ident, body):
        if kind == "approval":
            raise Crash()
        return append(ledger, kind, ident, body)

    with monkeypatch.context() as patch:
        patch.setattr(s.imp._StateLedger, "append", crash)
        with pytest.raises(Crash):
            s.imp.approve(decision, frame=s.frame, harness=harness)
    events = [e for e in s.frame.boundary.record.events() if e.kind == "candidate_approval"]
    assert len(events) == 1 and events[0].data["result"] == "approved"
    assert not s.imp._of(s.imp._State().rows(), "approval")
    return events[0]


def journal(s, receipt):
    return s.tmp / "home" / "improvement" / "approval_events" / (receipt + ".json")


def test_named_revision():
    import g6

    assert Path(g6.__file__).resolve().is_relative_to(Path(os.environ["W4CFUR1_EXPORT"]) / "src")


@pytest.mark.parametrize("damage", ["unreadable_history", "wrong_project", "wrong_seq"])
def test_completed_journal_does_not_bypass_record_validation(disk_session, monkeypatch, damage):
    """A cached event reference is not evidence that its recorded event is readable/bound."""
    s = disk_session
    harness, made, decision = approved(s, record=False)
    first = crash_before_row(s, monkeypatch, harness, decision)
    record = s.frame.boundary.record
    frame = next_frame(s, monkeypatch)
    path = journal(s, first.data["approval_sha256"])
    if damage == "unreadable_history":
        # Ordinary disk corruption after a completed event, not a forged consent.
        record.run_chain(first.task, first.run).path.write_bytes(b"not JSON\n")
        with pytest.raises(Exception):
            record.events()
    elif path.exists():
        pending = json.loads(path.read_bytes())
        if damage == "wrong_project":
            # Event ids exclude project. This other project has no such event.
            pending["boundary"]["project"] = frame.boundary.record.project
        else:
            pending["seq"] += 100
        path.write_text(json.dumps(pending), encoding="utf-8")
    else:
        # Baseline has no journal: its original history is valid in these cases.
        pytest.skip("revision has no global journal to perturb")
    before = s.imp._State().rows()
    # Same-project retry makes baseline's unreadable-history guard observable.
    retry_frame = s.frame if damage == "unreadable_history" else frame
    got = s.imp.approve(decision, frame=retry_frame, harness=T.surface(s.imp, made).harness(s.imp.WORKFLOW))
    assert got.status == "blocked", ("journal trusted without validating recorded event", damage, got)
    assert s.imp._State().rows() == before, "bad history consumed receipt or appended approval"


def test_pending_journal_can_retry_after_original_session_closed(disk_session, monkeypatch):
    """A crash before ANY approval event must not bind unused consent to a dead session."""
    from g6.harness import session_frame as sf

    s = disk_session
    harness, made, decision = approved(s, record=False)
    write = sf.write

    def crash(boundary, kind, data, **kwargs):
        if kind == "candidate_approval":
            raise Crash()
        return write(boundary, kind, data, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(sf, "write", crash)
        with pytest.raises(Crash):
            s.imp.approve(decision, frame=s.frame, harness=harness)
    assert not [e for e in s.frame.boundary.record.events() if e.kind == "candidate_approval"]
    assert not s.imp._of(s.imp._State().rows(), "approval")
    # The old session ends normally; a new project has a healthy open session.
    closed = s.frame.close()
    assert closed.status == "written", closed
    frame = next_frame(s, monkeypatch)
    got = s.imp.approve(decision, frame=frame, harness=T.surface(s.imp, made).harness(s.imp.WORKFLOW))
    assert got.status == "approved", ("pending destination stranded an unused receipt", got)
    assert len(s.imp._of(s.imp._State().rows(), "approval", result="approved")) == 1


def test_failed_reload_is_closed_and_releases_mutex(disk_session, monkeypatch):
    """Disk damage during the harness/state lock gap must be a closed outcome."""
    s = disk_session
    harness, _, decision = approved(s, record=False)
    operation = harness._operation
    path = harness.store._chain.path
    original = path.read_bytes()

    @contextmanager
    def corrupt_after_read():
        with operation():
            yield
        path.write_bytes(original + b"not JSON\n")

    try:
        with monkeypatch.context() as patch:
            patch.setattr(harness, "_operation", corrupt_after_read)
            try:
                got = s.imp.approve(decision, frame=s.frame, harness=harness)
            except Exception as exc:
                assert not s.imp._of(s.imp._State().rows(), "approval")
                assert not [e for e in s.frame.boundary.record.events() if e.kind == "candidate_approval"]
                pytest.fail(f"approval leaked reload error rather than closed outcome: {type(exc).__name__}: {exc}")
        assert got.status in ("blocked", "invalid", "stopped"), got
        assert not s.imp._of(s.imp._State().rows(), "approval", result="approved")
    finally:
        path.write_bytes(original)
        # Acquiring the real state lock after an exception also checks release.
        with s.imp._State().writing() as ledger:
            assert ledger.entries()


@pytest.mark.parametrize("mutation", ["activation", "rollback"])
def test_head_move_after_reload_before_ours_is_not_cached(disk_session, monkeypatch, mutation):
    """Another process can move the harness while approval holds only the STATE mutex.

    The worker holds the harness mutex in its own interpreter. The test never
    nests harness._operation under the state lock in the approving interpreter.
    """
    from tests._review_w4cr3.test_probes import two_stage

    s = disk_session
    harness, made, old, new = two_stage(s)
    decision = old
    if mutation == "rollback":
        assert T.person_approves(s.imp, made, new)["code"] == "G6_E_META_ACTIVATED"
        decision = new
    writing, reload = s.imp._State.writing, harness.store._chain.reload
    locked, moved = [], []

    def move():
        worker = Path(os.environ["W4CFUR1_EXPORT"]) / "tests" / "_review_w4cr3" / "process_worker.py"
        child = subprocess.run([sys.executable, "-B", str(worker), str(s.tmp), "move", mutation, new],
                               capture_output=True, text=True, timeout=30)
        assert child.returncode == 0, child.stdout + child.stderr
        moved.append(True)

    @contextmanager
    def mark_lock(state):
        with writing(state) as ledger:
            locked.append(True)
            try:
                yield ledger
            finally:
                locked.pop()

    def refresh_then_move():
        reload()
        if locked and not moved:
            move()

    # On the baseline there is no state-locked reload. Inject at _ours entry
    # instead, the same point before its disk-backed recorded-versions read.
    ours = harness._ours

    def read_head():
        if locked and not moved:
            move()
        return ours()

    with monkeypatch.context() as patch:
        patch.setattr(s.imp._State, "writing", mark_lock)
        patch.setattr(harness.store._chain, "reload", refresh_then_move)
        patch.setattr(harness, "_ours", read_head)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert moved and not locked
    fresh = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with fresh._operation():
        head = fresh._ours()[-1]
    assert head["version"] == (2 if mutation == "activation" else 3)
    assert got.status == "invalid", ("_ours used store cache after completed head move", got, head)
    assert not s.imp._of(s.imp._State().rows(), "approval", result="approved")


@pytest.mark.parametrize("point", ["pending_replace", "completed_replace"])
def test_journal_atomic_replace_failure_is_recoverable(disk_session, monkeypatch, point):
    from g6.harness.workflow import _store

    s = disk_session
    harness, made, decision = approved(s, record=False)
    before = s.imp._State().rows()
    replace_file = _store.os.replace
    replacements = []

    def fail_once(source, destination):
        if Path(destination).parent.name == "approval_events":
            replacements.append(Path(destination))
            if len(replacements) == (1 if point == "pending_replace" else 2):
                assert Path(source).exists(), "fault must be after the whole .part write"
                raise OSError("injected replacement failure")
        return replace_file(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(_store.os, "replace", fail_once)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    # The baseline has no journal at all.
    if not replacements:
        assert got.status == "approved"
        return
    assert got.status == "blocked", got
    assert s.imp._State().rows() == before
    frame = next_frame(s, monkeypatch)
    got = s.imp.approve(decision, frame=frame, harness=T.surface(s.imp, made).harness(s.imp.WORKFLOW))
    assert got.status == "approved", got
    events = [e for record in (s.frame.boundary.record, frame.boundary.record) for e in record.events()
              if e.kind == "candidate_approval" and e.data["result"] == "approved"]
    assert len(events) == 1
    assert len(s.imp._of(s.imp._State().rows(), "approval", result="approved")) == 1


def test_unreadable_journal_is_closed_without_consumption(disk_session, monkeypatch):
    s = disk_session
    harness, _, decision = approved(s, record=False)
    with harness._operation():
        consent = harness.ledger.rows("client_consent")[-1]["_id"]
    path = journal(s, consent)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"{\"boundary\":")
    before = s.imp._State().rows()
    got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert got.status == "blocked", got
    assert s.imp._State().rows() == before


def test_two_projects_race_first_journal_write_once(disk_session, monkeypatch):
    from g6.harness.workflow.record import ProjectRecord

    s = disk_session
    harness, _, decision = approved(s, record=False)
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
    events = [e for r in records for e in r.events() if e.kind == "candidate_approval"
              and e.data["result"] == "approved"]
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(events) == len(rows) == 1
    assert events[0].event_id == rows[0]["event"]
