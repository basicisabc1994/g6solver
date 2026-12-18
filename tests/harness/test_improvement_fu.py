# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Follow-up: stale disk heads refuse approval; receipt recovery spans projects.

Review execution is offline. Head mutations use the real approval surface and
stores; crash recovery uses the real typed writer and two ProjectRecords.
"""
from __future__ import annotations

import subprocess
import sys
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import pytest

from tests.harness import test_improvement as T
from tests.harness.test_improvement import session  # noqa: F401
from tests.harness.test_improvement_repair1 import Crash, approved
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401


def two_stage_workflow(imp):
    extra = "tests/test_other.py::test_other"
    cases = {f"h{i}": imp.ReviewCase(f"repo-{'bad' if i % 2 else 'ok'}-{i}", "addition", T.REQUIREMENTS)
             for i in range(40)}
    cases.update({f"d{i}": imp.ReviewCase(f"repo-ok-{i}", "addition", T.REQUIREMENTS) for i in range(4)})

    def review(repo, *, tests=(), **kwargs):
        index = int(repo.rsplit("-", 1)[1])
        caught = "-bad-" in repo and (index % 4 == 1 and T.EDGE in tests or index % 4 == 3 and extra in tests)
        return {"assessment": {"outcome": "defect_detected" if caught else "supported_within_scope"}}

    return imp.review_workflow(cases, dev={f"d{i}": "supported_within_scope" for i in range(4)},
        held_out={f"h{i}": "defect_detected" if i % 2 else "supported_within_scope" for i in range(40)},
        optional_tests={"edge": (T.EDGE,), "other": (extra,)}, review=review,
        provenance={"dev": "caller", "held_out": "independent"})


def move_in_process(base, mutation, decision):
    """Separate interpreter with the same offline fixture substitutions, no model."""
    with pytest.MonkeyPatch.context() as patch:
        memory = memory_writer.__wrapped__(patch)
        s = T.session.__wrapped__(memory, patch, Path(base))
        made = two_stage_workflow(s.imp)
        move(s.imp, made, mutation, decision)


def move(imp, made, mutation, decision):
    if mutation == "activation":
        assert T.person_approves(imp, made, decision)["code"] == "G6_E_META_ACTIVATED"
    else:
        assert T.surface(imp, made).rollback(imp.WORKFLOW, 0, answer="Ada")["code"] == "G6_E_META_ROLLED_BACK"


@pytest.mark.parametrize("mutation", ["activation", "rollback"])
@pytest.mark.parametrize("actor", ["handle", "process"])
def test_disk_head_changed_before_state_lock_refuses_approval(session, monkeypatch, mutation, actor):
    from g6.metaharness import adapt

    s = session
    made = two_stage_workflow(s.imp)
    harness = adapt(made["workflow"], made["factory"], clock=T.rig.Clock())
    assert harness.confirm("Ada")["code"] == "G6_E_META_CONFIRMED"
    _, first = T.drafted(s, harness, "first")
    assert first.status == "recommended"
    old = first.detail["decision_digest"]
    move(s.imp, made, "activation", old)
    _, second = T.drafted(s, harness, "second", delta={"extra_checks": ["edge", "other"]})
    assert second.status == "recommended"
    new = second.detail["decision_digest"]
    decision = old
    if mutation == "rollback":
        move(s.imp, made, "activation", new)
        decision = new
    operation = harness._operation
    writing = s.imp._State.writing
    held = s.imp._held
    locks = []

    @contextmanager
    def interleaved():
        assert "state" not in locks, "harness operation nested inside state lock"
        with operation():
            locks.append("harness")
            try:
                yield
            finally:
                locks.pop()
        if actor == "process":
            command = ("import sys, types; from pathlib import Path; "
                       "tests = types.ModuleType('tests'); tests.__path__ = [str(Path.cwd() / 'tests')]; "
                       "sys.modules['tests'] = tests; "
                       "from tests.harness.test_improvement_fu import move_in_process; "
                       "move_in_process(*sys.argv[1:])")
            child = subprocess.run([sys.executable, "-B", "-c", command, str(s.tmp), mutation, new],
                                   cwd=Path(__file__).resolve().parents[2],
                                   capture_output=True, text=True, timeout=25)
            assert child.returncode == 0, child.stdout + child.stderr
        else:
            move(s.imp, made, mutation, new)

    @contextmanager
    def state_lock(state):
        assert not locks, "state lock nested inside harness operation or state lock"
        with writing(state) as ledger:
            locks.append("state")
            try:
                yield ledger
            finally:
                locks.pop()

    def outside_held(*args, **kwargs):
        assert "state" not in locks, "_held called inside state lock"
        return held(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(harness, "_operation", interleaved)
        patch.setattr(s.imp._State, "writing", state_lock)
        patch.setattr(s.imp, "_held", outside_held)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    fresh = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with fresh._operation():
        assert fresh._ours()[-1]["version"] == (2 if mutation == "activation" else 3)
    assert got.status == "invalid"
    assert not s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert all(not row["consent"] for row in s.imp._of(s.imp._State().rows(), "approval"))
    assert T.typed(s, "candidate_approval")[-1].data["result"] == "invalid"
    assert not locks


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


@pytest.mark.parametrize("point", ["before_row", "after_append"])
def test_receipt_crash_retry_from_second_project_has_one_event(disk_session, monkeypatch, point):
    from g6.harness import session_frame as sf
    from g6.harness.workflow.record import ProjectRecord

    s = disk_session
    harness, made, decision = approved(s, record=False)
    first_record = s.frame.boundary.record
    append_row, append_event = s.imp._StateLedger.append, first_record.append

    def crash_row(ledger, kind, ident, body):
        if kind == "approval":
            raise Crash()
        return append_row(ledger, kind, ident, body)

    def crash_event(event):
        result = append_event(event)
        if event.kind == "candidate_approval":
            raise Crash()
        return result

    with monkeypatch.context() as patch:
        if point == "before_row":
            patch.setattr(s.imp._StateLedger, "append", crash_row)
        else:
            patch.setattr(first_record, "append", crash_event)
        with pytest.raises(Crash):
            s.imp.approve(decision, frame=s.frame, harness=harness)
    first = [e for e in first_record.events() if e.kind == "candidate_approval"]
    assert len(first) == 1 and first[0].data["result"] == "approved"
    assert not s.imp._of(s.imp._State().rows(), "approval", result="approved")
    second_record = ProjectRecord("f" * 64)
    run = second_record.start_run(T.H, "loop_session", "restart", baseline_sha256=T.H)
    boundary = replace(s.frame.boundary, record=second_record, run=run,
                       session_id="e" * 64, invocation_id="d" * 64)
    frame = sf.Frame(boundary, s.tmp, "task", client="claude_code", attachments=())
    monkeypatch.setattr(frame, "_scan", lambda: s.manifests[-1])
    assert frame.snapshot("before").snapshot.status == "written"
    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    got = s.imp.approve(decision, frame=frame, harness=harness)
    assert got.status == "approved"
    events = [e for record in (first_record, second_record) for e in record.events()
              if e.kind == "candidate_approval" and e.data["result"] == "approved"]
    assert len(events) == 1
    assert got.event.status == "duplicate" and got.event.event_id == first[0].event_id
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(rows) == 1 and rows[0]["event"] == first[0].event_id
    assert s.imp.approve(decision, frame=frame, harness=harness).status == "invalid"
    assert s.imp.activate(decision, frame=frame, harness=harness).status == "recorded"
