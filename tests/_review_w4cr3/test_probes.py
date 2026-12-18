"""Review 3: offline fault injection against a named production snapshot."""
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
import os
import subprocess
import sys
import json
import time

import pytest

from tests.harness import test_improvement as T
from tests.harness.test_improvement import session
from tests.harness.test_improvement_repair1 import approved
from tests.workflow.test_typed_writer_units import memory_writer


class Crash(BaseException):
    pass


def test_named_revision():
    import g6
    assert Path(g6.__file__).resolve().is_relative_to(Path(os.environ["W4CR3_EXPORT"]) / "src")


def two_stage_workflow(s):
    extra = "tests/test_other.py::test_other"
    cases = {f"h{i}": s.imp.ReviewCase(f"repo-{'bad' if i % 2 else 'ok'}-{i}", "addition", T.REQUIREMENTS)
             for i in range(40)}
    cases.update({f"d{i}": s.imp.ReviewCase(f"repo-ok-{i}", "addition", T.REQUIREMENTS) for i in range(4)})
    def review(repo, *, tests=(), **kwargs):
        index = int(repo.rsplit("-", 1)[1])
        caught = "-bad-" in repo and (index % 4 == 1 and T.EDGE in tests or index % 4 == 3 and extra in tests)
        return {"assessment": {"outcome": "defect_detected" if caught else "supported_within_scope"}}
    return s.imp.review_workflow(cases, dev={f"d{i}": "supported_within_scope" for i in range(4)},
        held_out={f"h{i}": "defect_detected" if i % 2 else "supported_within_scope" for i in range(40)},
        optional_tests={"edge": (T.EDGE,), "other": (extra,)}, review=review,
        provenance={"dev": "caller", "held_out": "independent"})


def two_stage(s):
    from g6.metaharness import adapt
    made = two_stage_workflow(s)
    harness = adapt(made["workflow"], made["factory"], clock=T.rig.Clock())
    assert harness.confirm("Ada")["code"] == "G6_E_META_CONFIRMED"
    _, first = T.drafted(s, harness, "first")
    old = first.detail["decision_digest"]
    assert T.person_approves(s.imp, made, old)["code"] == "G6_E_META_ACTIVATED"
    _, second = T.drafted(s, harness, "second", delta={"extra_checks": ["edge", "other"]})
    assert second.status == "recommended"
    return harness, made, old, second.detail["decision_digest"]


@pytest.mark.parametrize("mutation", ["activation", "rollback"])
@pytest.mark.parametrize("actor", ["handle", "process"])
def test_changed_head_in_separate_handle_is_refused(session, monkeypatch, mutation, actor):
    s = session
    harness, made, old, new = two_stage(s)
    decision = old
    if mutation == "rollback":
        assert T.person_approves(s.imp, made, new)["code"] == "G6_E_META_ACTIVATED"
        decision = new
    operation = harness._operation
    @contextmanager
    def interleaved():
        with operation():
            yield
        # Surface constructs a separate MetaHarness, as another process does.
        if actor == "process":
            child = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("process_worker.py")),
                str(s.tmp), "move", mutation, new], capture_output=True, text=True, timeout=25)
            assert child.returncode == 0, child.stdout + child.stderr
        elif mutation == "activation":
            assert T.person_approves(s.imp, made, new)["code"] == "G6_E_META_ACTIVATED"
        else:
            assert T.surface(s.imp, made).rollback(s.imp.WORKFLOW, 0, answer="Ada")["code"] == "G6_E_META_ROLLED_BACK"
    with monkeypatch.context() as patch:
        patch.setattr(harness, "_operation", interleaved)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    fresh = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with fresh._operation():
        head = fresh._ours()[-1]
    assert head["version"] == (2 if mutation == "activation" else 3)
    assert got.status == "invalid", ("accepted obsolete cached head", got, head)


@pytest.mark.parametrize("point", ["before_event", "after_event", "before_row", "after_row"])
@pytest.mark.parametrize("restart", ["invocation", "run", "project"])
def test_crash_retry_one_approval_and_usable_activation(session, monkeypatch, point, restart):
    s = session
    harness, made, decision = approved(s, record=False)
    write, append = s.imp._write, s.imp._StateLedger.append
    def dying_write(frame, kind, data):
        if kind == "candidate_approval":
            if point == "before_event":
                raise Crash()
            event = write(frame, kind, data)
            if point == "after_event":
                raise Crash()
            return event
        return write(frame, kind, data)
    def dying_row(ledger, kind, ident, body):
        if kind == "approval" and point == "before_row":
            raise Crash()
        result = append(ledger, kind, ident, body)
        if kind == "approval" and point == "after_row":
            raise Crash()
        return result
    with monkeypatch.context() as patch:
        patch.setattr(s.imp, "_write", dying_write)
        patch.setattr(s.imp._StateLedger, "append", dying_row)
        with pytest.raises(Crash):
            s.imp.approve(decision, frame=s.frame, harness=harness)
    boundary = s.frame._boundary
    if restart == "run":
        s.frame._boundary = replace(boundary, run="e" * 32, session_id="e" * 64, invocation_id="d" * 64)
    elif restart == "project":
        # The workflow and improvement state are G6-home global; the event record is per project.
        from types import SimpleNamespace
        old_record = boundary.record
        # LEAD NOTE 2026-12-09 (w4c fu r1, ruling 1: a completed journal entry is checked against its ledger record):
        # the crashed approval was written to the in-memory writer only; the scenario implies the original project's
        # real record holds it, so the fixture writes that run (run_started first) to the on-disk ProjectRecord.
        from g6.harness.workflow.record import RUN_STARTED, Event, ProjectRecord
        from tests.workflow.kit import event as kit_event
        real_record = ProjectRecord(old_record.project)
        for entry in old_record.run_chain(boundary.task, boundary.run).entries():
            written = Event.from_body(entry["body"])
            if written.kind != RUN_STARTED and not real_record.run_chain(written.task, written.run).exists():
                real_record.append(kit_event(written.run, RUN_STARTED, project=written.project, task=written.task))
            real_record.append(written)
        own_events = []
        def append_event(event):
            own_events.append(event)
            s.events.append(event)
            return True
        # LEAD NOTE (fu4 repair 1 completion): the writer proves a run by os.stat of its chain path (the stat seam).
        from tests.workflow.test_typed_writer_units import chain_path
        record = SimpleNamespace(project="f" * 64, root=old_record.root, append=append_event,
            run_chain=lambda *args: SimpleNamespace(exists=lambda: True, path=chain_path(lambda: True), entries=lambda: [
                {"id": e.event_id, "body": e.to_body()} for e in [
                    __import__("tests.workflow.kit", fromlist=["event"]).event("f" * 32, "run_started"), *own_events]]))
        s.frame._boundary = replace(boundary, record=record, run="f" * 32, session_id="f" * 64, invocation_id="d" * 64)
    else:
        s.frame._boundary = replace(boundary, invocation_id="d" * 64)
    got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert got.status == ("invalid" if point == "after_row" else "approved"), got
    activated = s.imp.activate(decision, frame=s.frame, harness=harness)
    assert activated.status == "recorded", activated
    events = [e for e in T.typed(s, "candidate_approval") if e.data["result"] == "approved"]
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(events) == len(rows) == 1, ("one receipt yielded multiple approvals", events, rows)
    assert T.typed(s, "candidate_activated")[-1].data["approval_event"] == rows[0]["event"] == events[0].event_id


@pytest.mark.parametrize("failure", ["append_failed", "off", "unreadable", "after_append_error"])
def test_error_preserves_state_and_retry_can_activate(session, monkeypatch, failure):
    s = session
    harness, _, decision = approved(s, record=False)
    before = s.imp._State().rows()
    write, append = s.imp._write, s.frame.boundary.record.append
    with monkeypatch.context() as patch:
        if failure == "off":
            def off(frame, kind, data):
                with monkeypatch.context() as transient:
                    transient.setenv("G6_WORKFLOW_RECORD", "off")
                    return write(frame, kind, data)
            patch.setattr(s.imp, "_write", off)
        elif failure == "unreadable":
            def unreadable(**kwargs):
                raise OSError("injected unreadable history")
            patch.setattr(s.frame.boundary.record, "events", unreadable, raising=False)
        else:
            def fail(event):
                if failure == "after_append_error":
                    append(event)
                raise OSError("injected disk failure")
            patch.setattr(s.frame.boundary.record, "append", fail)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert got.status == "blocked", got
    assert s.imp._State().rows() == before, "error appended approval/consumption/pin state"
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "approved"
    assert s.imp.activate(decision, frame=s.frame, harness=harness).status == "recorded"
    assert len([e for e in T.typed(s, "candidate_approval") if e.data["result"] == "approved"]) == 1


@pytest.fixture
def disk_session(monkeypatch, tmp_path):
    """Real ProjectRecord, typed writer, sequence/accounting, chains and locks.

    The existing offline rig only substitutes review execution, protected scanning,
    frame-manifest persistence and the Windows G6-home snapshot copy.
    """
    from g6.harness.workflow.record import ProjectRecord
    with pytest.MonkeyPatch.context() as memory_patch:
        memory = memory_writer.__wrapped__(memory_patch)
        s = T.session.__wrapped__(memory, monkeypatch, tmp_path)
        memory_patch.undo()
        record = ProjectRecord(s.frame.boundary.record.project)
        run = record.start_run(T.H, "loop_session", "disk-session", baseline_sha256=T.H)
        s.frame._boundary = replace(s.frame._boundary, record=record, run=run)
        s.frame._baseline = s.frame._previous = None
        assert s.frame.snapshot("before").snapshot.status == "written"
        return s


@pytest.mark.parametrize("restart", ["run", "project"])
def test_real_record_crash_retry_is_globally_once(disk_session, monkeypatch, restart):
    from g6.harness.workflow.record import ProjectRecord
    from g6.harness import session_frame as sf
    s = disk_session
    harness, _, decision = approved(s, record=False)
    first_record = s.frame.boundary.record
    append = s.imp._StateLedger.append
    def die(ledger, kind, ident, body):
        if kind == "approval":
            raise Crash()
        return append(ledger, kind, ident, body)
    with monkeypatch.context() as patch:
        patch.setattr(s.imp._StateLedger, "append", die)
        with pytest.raises(Crash):
            s.imp.approve(decision, frame=s.frame, harness=harness)
    first = [e for e in first_record.events() if e.kind == "candidate_approval"]
    assert len(first) == 1
    other = ProjectRecord("f" * 64) if restart == "project" else first_record
    run = other.start_run(T.H, "loop_session", "restart", baseline_sha256=T.H)
    boundary = replace(s.frame.boundary, record=other, run=run, session_id="e" * 64, invocation_id="d" * 64)
    frame = sf.Frame(boundary, s.tmp, "task", client="claude_code", attachments=())
    monkeypatch.setattr(frame, "_scan", lambda: s.manifests[-1])
    assert frame.snapshot("before").snapshot.status == "written"
    got = s.imp.approve(decision, frame=frame, harness=harness)
    assert got.status == "approved", got
    assert s.imp.activate(decision, frame=frame, harness=harness).status == "recorded"
    records = [first_record, other] if restart == "project" else [first_record]
    events = [e for record in records for e in record.events()
              if e.kind == "candidate_approval" and e.data["result"] == "approved"]
    assert len(events) == 1, [(e.project, e.run, e.event_id, e.data["approval_sha256"]) for e in events]


@pytest.mark.parametrize("point", ["before_row", "after_row", "before_event", "after_event", "before_marker", "after_marker"])
def test_activation_row_first_crash_recovers_original_approval(disk_session, monkeypatch, point):
    from g6.harness import session_frame as sf
    s = disk_session
    harness, _, decision = approved(s)
    record = s.frame.boundary.record
    write, append = s.imp._write, s.imp._StateLedger.append
    def dying_write(frame, kind, data):
        if kind == "candidate_activated" and point == "before_event":
            raise Crash()
        result = write(frame, kind, data)
        if kind == "candidate_activated" and point == "after_event":
            raise Crash()
        return result
    def dying_row(ledger, kind, ident, body):
        if (kind, point) in (("activation", "before_row"), ("activated", "before_marker")):
            raise Crash()
        result = append(ledger, kind, ident, body)
        if (kind, point) in (("activation", "after_row"), ("activated", "after_marker")):
            raise Crash()
        return result
    with monkeypatch.context() as patch:
        patch.setattr(s.imp, "_write", dying_write)
        patch.setattr(s.imp._StateLedger, "append", dying_row)
        with pytest.raises(Crash):
            s.imp.activate(decision, frame=s.frame, harness=harness)
    run = record.start_run(T.H, "loop_session", "activation-restart", baseline_sha256=T.H)
    boundary = replace(s.frame.boundary, run=run, session_id="e" * 64, invocation_id="d" * 64)
    frame = sf.Frame(boundary, s.tmp, "task", client="claude_code", attachments=())
    monkeypatch.setattr(frame, "_scan", lambda: s.manifests[-1])
    assert frame.snapshot("before").snapshot.status == "written"
    assert s.imp.activate(decision, frame=frame, harness=harness).status == "recorded"
    events = [e for e in record.events() if e.kind == "candidate_activated"]
    approval = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(events) == len(approval) == 1
    assert events[0].data["approval_event"] == approval[0]["event"]


@pytest.mark.parametrize("case", ["different_decision", "different_receipt_generation", "missing_then_approved"])
def test_other_occurrences_do_not_suppress_genuine_approval(session, monkeypatch, case):
    s = session
    if case == "different_decision":
        harness, made, old, new = two_stage(s)
        assert s.imp.approve(old, frame=s.frame, harness=harness).status == "approved"
        assert T.person_approves(s.imp, made, new)["code"] == "G6_E_META_ACTIVATED"
        assert s.imp.approve(new, frame=s.frame, harness=harness).status == "approved"
    else:
        from g6.metaharness.api import MetaHarness
        harness, made = T.enrol(s.imp)
        _, gated = T.drafted(s, harness)
        decision = gated.detail["decision_digest"]
        if case == "missing_then_approved":
            assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "waiting_person"
        else:
            # A real surface receipt can survive a failed activation. Approval may record it at generation 0.
            with monkeypatch.context() as patch:
                patch.setattr(MetaHarness, "activate", lambda *a, **kw: {"code": "injected_activation_failure"})
                assert T.person_approves(s.imp, made, decision)["code"] == "injected_activation_failure"
            assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "approved"
        assert T.surface(s.imp, made).approve(s.imp.WORKFLOW, decision, session="second-dialog", answer="Ada")["code"] == "G6_E_META_ACTIVATED"
        assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "approved"
    events = [e for e in T.typed(s, "candidate_approval") if e.data["result"] == "approved"]
    expected = 1 if case == "missing_then_approved" else 2
    assert len(events) == expected
    assert len({e.data["approval_sha256"] for e in events}) == expected
    assert len({e.event_id for e in events}) == expected


def test_real_lock_order_including_pin_and_rollback(disk_session, monkeypatch):
    from g6.workspace._coordination import Coordination
    from g6.harness.protected_inventory import ProtectedManifest
    s = disk_session
    harness, made, decision = approved(s, record=False)
    real, stack = Coordination.mutex, []
    @contextmanager
    def audit(coord, *args, **kwargs):
        path = str(coord.folder)
        assert path not in stack, ("recursive mutex", stack, path)
        if path.endswith(".operation"):
            assert not any(p.endswith(".operation") for p in stack), ("nested operation mutexes", stack, path)
        with real(coord, *args, **kwargs):
            stack.append(path)
            try:
                yield
            finally:
                stack.pop()
    monkeypatch.setattr(Coordination, "mutex", audit)
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "approved"
    assert s.imp.activate(decision, frame=s.frame, harness=harness).status == "recorded"
    assert T.surface(s.imp, made).rollback(s.imp.WORKFLOW, 0, answer="Ada")["code"] == "G6_E_META_ROLLED_BACK"
    assert s.imp.rollback(frame=s.frame, harness=harness).status == "rolled_back"
    s.manifests.append(ProtectedManifest(T.H, (), "complete", ()))
    s.frame.snapshot("after")
    before = s.imp._State().rows()
    assert s.imp.approve(decision, frame=s.frame, harness=harness).reason == "protected"
    assert s.imp._State().rows() == before
    s.imp.check(s.frame)
    assert len(s.imp._of(s.imp._State().rows(), "stop")) == 1
    assert not stack


def test_two_processes_real_events_consume_once_without_deadlock(disk_session):
    s = disk_session
    harness, _, decision = approved(s, record=False)
    folder = s.tmp / "barrier"
    folder.mkdir()
    record, run = s.frame.boundary.record, s.frame.boundary.run
    worker = str(Path(__file__).with_name("process_worker.py"))
    children = [subprocess.Popen([sys.executable, "-B", worker, str(s.tmp), "approve",
        str(folder), decision, run, str(i)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for i in range(2)]
    try:
        deadline = time.monotonic() + 25
        while not all((folder / f"ready-{i}").exists() for i in range(2)):
            assert not any(c.poll() is not None for c in children), [
                c.communicate(timeout=2)[0] if c.poll() is not None else "running" for c in children]
            assert time.monotonic() < deadline, "approval processes failed to reach barrier"
            time.sleep(0.02)
        (folder / "go").write_text("go", encoding="ascii")
        outputs = [c.communicate(timeout=25)[0] for c in children]
        assert [c.returncode for c in children] == [0, 0], outputs
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
                child.wait()
    results = [json.loads((folder / f"result-{i}").read_text()) for i in range(2)]
    assert len({r["pid"] for r in results}) == 2
    assert sorted(r["status"] for r in results) == ["approved", "invalid"], results
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    events = [e for e in record.events() if e.kind == "candidate_approval"]
    assert len(rows) == 1
    assert sorted(e.data["result"] for e in events) == ["approved", "invalid"]
    assert s.imp.activate(decision, frame=s.frame, harness=harness).status == "recorded"


@pytest.mark.parametrize("failure", ["append_failed", "off", "unreadable", "after_append_error"])
def test_disk_error_has_no_partial_row_pin_or_consumption(disk_session, monkeypatch, failure):
    s = disk_session
    harness, _, decision = approved(s, record=False)
    before = s.imp._State().rows()
    record = s.frame.boundary.record
    write, append = s.imp._write, record.append
    with monkeypatch.context() as patch:
        if failure == "off":
            def off(frame, kind, data):
                with monkeypatch.context() as transient:
                    transient.setenv("G6_WORKFLOW_RECORD", "off")
                    return write(frame, kind, data)
            patch.setattr(s.imp, "_write", off)
        elif failure == "unreadable":
            def unreadable(**kwargs):
                raise OSError("injected unreadable history")
            patch.setattr(record, "events", unreadable)
        else:
            def fail(event):
                if failure == "after_append_error":
                    append(event)
                raise OSError("injected disk failure")
            patch.setattr(record, "append", fail)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert got.status == "blocked", got
    assert s.imp._State().rows() == before, "partial approval/consumption/pin row"
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "approved"
    assert s.imp.activate(decision, frame=s.frame, harness=harness).status == "recorded"
    events = [e for e in record.events() if e.kind == "candidate_approval" and e.data["result"] == "approved"]
    assert len(events) == 1


def test_interrupted_approval_checkpoint_stops_for_documented_maintenance(disk_session, monkeypatch):
    from g6.harness.workflow import _store
    s = disk_session
    harness, _, decision = approved(s, record=False)
    real = _store.write_whole
    def die(target, body):
        if target == s.imp._State().head:
            raise Crash()
        return real(target, body)
    with monkeypatch.context() as patch:
        patch.setattr(_store, "write_whole", die)
        with pytest.raises(Crash):
            s.imp.approve(decision, frame=s.frame, harness=harness)
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "stopped"
    assert s.imp.activate(decision, frame=s.frame, harness=harness).status == "stopped"
    events = [e for e in s.frame.boundary.record.events() if e.kind == "candidate_approval"]
    assert len(events) == 1
