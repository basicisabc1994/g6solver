"""Adversarial approval persistence and interleaving checks; no model execution."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
import os
from pathlib import Path
import json
import subprocess
import sys
import time

import pytest

from tests.harness import test_improvement as T
from tests.harness.test_improvement import session  # noqa: F401
from tests.harness.test_improvement_repair1 import approved
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401


class Crash(BaseException):
    """A process ends between the two durable writes."""


def test_production_is_named_revision():
    import g6
    assert Path(g6.__file__).resolve().is_relative_to(Path(os.environ["W4CR2_EXPORT"]) / "src")


@pytest.mark.parametrize("failure", ["append_failed", "off"])
def test_missing_typed_approval_does_not_consume_receipt(session, monkeypatch, failure):
    s = session
    harness, _, decision = approved(s, record=False)
    before = s.imp._State().rows()
    with monkeypatch.context() as patch:
        if failure == "off":
            # Switch recording off AFTER the last hold check, at the writer boundary.
            real = s.imp._write
            def off(frame, kind, data):
                with monkeypatch.context() as transient:
                    transient.setenv("G6_WORKFLOW_RECORD", "off")
                    return real(frame, kind, data)
            patch.setattr(s.imp, "_write", off)
        else:
            def disk_full(event):
                raise OSError("synthetic disk full")
            patch.setattr(s.frame.boundary.record, "append", disk_full)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
        assert got.event.status in ("missing", "off"), got
    assert not T.typed(s, "candidate_approval")
    after = s.imp._State().rows()
    retry = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert after == before, f"unwritten approval consumed receipt; retry={retry}; new rows={after[len(before):]}"
    assert retry.status == "approved", retry
    assert len(T.typed(s, "candidate_approval")) == 1


def test_crash_after_approval_event_retry_records_only_one_approved_event(session, monkeypatch):
    s = session
    harness, _, decision = approved(s, record=False)
    real = s.imp._StateLedger.append
    def die_before_row(ledger, kind, ident, body):
        if kind == "approval":
            raise Crash()
        return real(ledger, kind, ident, body)
    with monkeypatch.context() as patch:
        patch.setattr(s.imp._StateLedger, "append", die_before_row)
        with pytest.raises(Crash):
            s.imp.approve(decision, frame=s.frame, harness=harness)
    assert len(T.typed(s, "candidate_approval")) == 1
    assert not s.imp._of(s.imp._State().rows(), "approval")
    # New hook invocation on restart; event storage survives (as in repair1 crash tests).
    s.frame._boundary = replace(s.frame._boundary, invocation_id="d" * 64)
    got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert got.status == "approved", got
    events = T.typed(s, "candidate_approval")
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(events) == len(rows) == 1, (
        "one receipt has two approved events after restart", [e.event_id for e in events], rows)


@pytest.mark.parametrize("hold", ["G6_STOP", "G6_LEARNING", "G6_PROTECTED_MONITOR", "unsaved", "breach"])
def test_hold_started_in_gap_preserves_receipt(session, monkeypatch, hold):
    from g6.harness.protected_inventory import ProtectedManifest
    s = session
    harness, _, decision = approved(s, record=False)
    operation = harness._operation
    before = s.imp._State().rows()
    @contextmanager
    def delayed():
        with operation():
            yield
        if hold == "unsaved":
            monkeypatch.setattr(s.frame, "_unsaved", True)
        elif hold == "breach":
            s.manifests.append(ProtectedManifest(T.H, (), "complete", ()))
            s.frame.snapshot("after")
        else:
            monkeypatch.setenv(hold, "on" if hold == "G6_STOP" else "off")
    with monkeypatch.context() as patch:
        patch.setattr(harness, "_operation", delayed)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert got.status in ("paused", "stopped"), got
    assert s.imp._State().rows() == before
    assert not T.typed(s, "candidate_approval")
    if hold == "breach":
        # Other steps still pin a recorded breach, even though approve observes it read-only.
        s.imp.check(s.frame)
        assert len(s.imp._of(s.imp._State().rows(), "stop")) == 1
        assert len(T.typed(s, "candidate_rollback")) == 1
    else:
        if hold == "unsaved":
            monkeypatch.setattr(s.frame, "_unsaved", False)
        else:
            monkeypatch.delenv(hold)
        assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "approved"


def test_two_real_processes_consume_receipt_once(session):
    s = session
    harness, _, decision = approved(s, record=False)
    folder = s.tmp / "processes"
    folder.mkdir()
    worker = Path(__file__).with_name("process_worker.py")
    children = [subprocess.Popen([sys.executable, "-B", str(worker), str(s.tmp), decision,
                                  str(folder), str(index)], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True) for index in range(2)]
    try:
        deadline = time.monotonic() + 25
        while not all((folder / f"ready-{i}").exists() for i in range(2)):
            if any(child.poll() is not None for child in children) or time.monotonic() > deadline:
                pytest.fail("worker did not reach barrier: " + repr(
                    [(child.poll(), child.communicate(timeout=2)[0] if child.poll() is not None else "running")
                     for child in children]))
            time.sleep(0.02)
        (folder / "release").write_text("go", encoding="ascii")
        outputs = [child.communicate(timeout=25) for child in children]
        assert [child.returncode for child in children] == [0, 0], outputs
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
                child.wait()
    results = [json.loads((folder / f"result-{i}.json").read_text()) for i in range(2)]
    assert len({r["pid"] for r in results}) == 2
    assert sorted(r["status"] for r in results) == ["approved", "invalid"], results
    assert sorted(e["result"] for r in results for e in r["events"]) == ["approved", "invalid"], results
    rows = s.imp._State().rows()
    assert len(s.imp._of(rows, "approval", result="approved")) == 1
    assert len(s.imp._of(rows, "approval", result="invalid")) == 1


def test_lock_order_approve_activate_rollback_and_pin(session, monkeypatch):
    from g6.workspace._coordination import Coordination
    from g6.harness.protected_inventory import ProtectedManifest
    s = session
    harness, made, decision = approved(s, record=False)
    real = Coordination.mutex
    stack, seen = [], []
    @contextmanager
    def audited(coordination, *args, **kwargs):
        path = str(coordination.folder)
        assert path not in stack, ("recursive OS mutex acquisition", stack, path)
        if path.endswith(".operation"):
            # Neither harness -> improvement nor improvement -> harness may nest.
            assert not any(other.endswith(".operation") for other in stack), (stack, path)
        with real(coordination, *args, **kwargs):
            stack.append(path)
            seen.append(tuple(stack))
            try:
                yield
            finally:
                stack.pop()
    monkeypatch.setattr(Coordination, "mutex", audited)
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "approved"
    assert s.imp.activate(decision, frame=s.frame, harness=harness).status == "recorded"
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "invalid"
    assert T.surface(s.imp, made).rollback(s.imp.WORKFLOW, 0, answer="Ada")["code"] == "G6_E_META_ROLLED_BACK"
    assert s.imp.rollback(frame=s.frame, harness=harness).status == "rolled_back"
    s.manifests.append(ProtectedManifest(T.H, (), "complete", ()))
    s.frame.snapshot("after")
    assert s.imp.approve(decision, frame=s.frame, harness=harness).reason == "protected"
    s.imp.check(s.frame)
    assert len(s.imp._of(s.imp._State().rows(), "stop")) == 1
    assert stack == [] and seen


@pytest.mark.parametrize("mutation", ["activation", "rollback", "reject", "stop_file", "unauthorized"])
def test_operation_gap_interleavings(session, monkeypatch, mutation):
    s = session
    harness, made, decision = approved(s, record=False)
    operation = harness._operation
    other = []
    @contextmanager
    def interleaved():
        with operation():
            yield
        # Finish a second actor's operation in the gap before this approval's state lock.
        if mutation == "activation":
            assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "approved"
            other.append(s.imp.activate(decision, frame=s.frame, harness=harness))
        elif mutation == "rollback":
            other.append(T.surface(s.imp, made).rollback(s.imp.WORKFLOW, 0, answer="Ada"))
        elif mutation == "reject":
            other.append(T.surface(s.imp, made).approve(s.imp.WORKFLOW, decision, session="later", answer=None))
        elif mutation == "stop_file":
            from g6.core import stop
            stop.stop_file().write_text("person stopped", encoding="utf-8")
        else:
            s.imp._State().add("unauthorized", {"reason": "budget"})
    # Do not wrap nested operations: only the outer approval pauses in this gap.
    @contextmanager
    def once():
        with monkeypatch.context() as inner:
            inner.setattr(harness, "_operation", operation)
            with interleaved():
                yield
    with monkeypatch.context() as patch:
        patch.setattr(harness, "_operation", once)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    if mutation == "activation":
        assert other[0].status == "recorded", other
        assert got.status == "invalid", got
        assert len(s.imp._of(s.imp._State().rows(), "approval", result="approved")) == 1
    elif mutation in ("stop_file", "unauthorized"):
        assert got.status == "stopped", got
        assert not s.imp._of(s.imp._State().rows(), "approval")
        assert not T.typed(s, "candidate_approval")
    else:
        # Rollback to the decision's base still meets the documented freshness rule.
        # A later declined dialog does not revoke the earlier person's bound receipt.
        assert got.status == "approved", (other, got)


def test_lifted_learning_hold_keeps_receipt_for_retry(session, monkeypatch):
    s = session
    harness, _, decision = approved(s, record=False)
    before = s.imp._State().rows()
    real = s.frame.learning_held
    def transient():
        # A hold lifted immediately after the outside read still gives a conservative pause.
        monkeypatch.setattr(s.frame, "learning_held", real)
        return True
    monkeypatch.setattr(s.frame, "learning_held", transient)
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "paused"
    assert s.imp._State().rows() == before
    assert not T.typed(s, "candidate_approval")
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "approved"


def two_stage_enrol(s):
    """Two real recommended improvements, so a later head can invalidate the older base."""
    from g6.metaharness import adapt
    extra = "tests/test_other.py::test_other"
    cases = {f"h{i}": s.imp.ReviewCase(f"repo-{'bad' if i % 2 else 'ok'}-{i}", "addition", T.REQUIREMENTS)
             for i in range(40)}
    cases |= {f"d{i}": s.imp.ReviewCase(f"repo-ok-{i}", "addition", T.REQUIREMENTS) for i in range(4)}
    def review(repo, *, tests=(), **kwargs):
        index = int(repo.rsplit("-", 1)[1])
        caught = "-bad-" in repo and ((index % 4 == 1 and T.EDGE in tests)
                                              or (index % 4 == 3 and extra in tests))
        return {"assessment": {"outcome": "defect_detected" if caught else "supported_within_scope"}}
    made = s.imp.review_workflow(cases, dev={f"d{i}": "supported_within_scope" for i in range(4)},
            held_out={f"h{i}": "defect_detected" if i % 2 else "supported_within_scope" for i in range(40)},
            optional_tests={"edge": (T.EDGE,), "other": (extra,)}, review=review,
            provenance={"dev": "caller", "held_out": "independent"})
    harness = adapt(made["workflow"], made["factory"], clock=T.rig.Clock())
    assert harness.confirm("Ada")["code"] == "G6_E_META_CONFIRMED"
    return harness, made


@pytest.mark.parametrize("mutation", ["activation", "rollback"])
def test_head_changed_after_harness_read_is_not_approved_as_current(session, monkeypatch, mutation):
    s = session
    harness, made = two_stage_enrol(s)
    _, first = T.drafted(s, harness, "first", delta={"extra_checks": ["edge"]})
    assert first.status == "recommended", first
    decision = first.detail["decision_digest"]
    assert T.person_approves(s.imp, made, decision)["code"] == "G6_E_META_ACTIVATED"
    _, second = T.drafted(s, harness, "second", delta={"extra_checks": ["edge", "other"]})
    assert second.status == "recommended", second
    newer = second.detail["decision_digest"]
    if mutation == "rollback":
        assert T.person_approves(s.imp, made, newer)["code"] == "G6_E_META_ACTIVATED"
        decision = newer
    operation = harness._operation
    @contextmanager
    def move_after_snapshot():
        with operation():
            yield
        if mutation == "activation":
            assert T.person_approves(s.imp, made, newer)["code"] == "G6_E_META_ACTIVATED"
        else:
            assert T.surface(s.imp, made).rollback(s.imp.WORKFLOW, 0, answer="Ada")["code"] == "G6_E_META_ROLLED_BACK"
    with monkeypatch.context() as patch:
        patch.setattr(harness, "_operation", move_after_snapshot)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    with operation():
        head = harness._ours()[-1]
    if mutation == "activation":
        assert head["decision_digest"] == newer and head["version"] == 2
    else:
        assert head["kind"] == "rollback" and head["target_version"] == 0 and head["version"] == 3
    assert got.status == "invalid", ("head changed before the locked check", mutation, got, head)
