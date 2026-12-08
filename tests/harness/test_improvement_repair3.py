# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Approval write failures, crash retries, and head changes before the state lock."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace

import pytest

from tests.harness import test_improvement as T
from tests.harness.test_improvement import session  # noqa: F401
from tests.harness.test_improvement_repair1 import Crash, approved
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401


@pytest.mark.parametrize("failure", ["append_failed", "off"])
def test_failed_approval_write_preserves_receipt(session, monkeypatch, failure):
    s = session
    harness, _, decision = approved(s, record=False)
    before = s.imp._State().rows()
    with monkeypatch.context() as patch:
        if failure == "off":
            write = s.imp._write

            def off(frame, kind, data):
                with monkeypatch.context() as transient:
                    transient.setenv("G6_WORKFLOW_RECORD", "off")
                    return write(frame, kind, data)

            patch.setattr(s.imp, "_write", off)
        else:
            def disk_full(event):
                raise OSError("injected append failure")

            patch.setattr(s.frame.boundary.record, "append", disk_full)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert got.status == "blocked"
    assert got.event.status in ("missing", "off")
    assert s.imp._State().rows() == before
    assert not T.typed(s, "candidate_approval")
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "approved"
    assert len(T.typed(s, "candidate_approval")) == 1


def test_crash_between_approval_event_and_row_is_idempotent(session, monkeypatch):
    s = session
    harness, _, decision = approved(s, record=False)
    append = s.imp._StateLedger.append

    def crash(ledger, kind, ident, body):
        if kind == "approval":
            raise Crash()
        return append(ledger, kind, ident, body)

    with monkeypatch.context() as patch:
        patch.setattr(s.imp._StateLedger, "append", crash)
        with pytest.raises(Crash):
            s.imp.approve(decision, frame=s.frame, harness=harness)
    first = T.typed(s, "candidate_approval")
    assert len(first) == 1 and first[0].data["result"] == "approved"
    assert not s.imp._of(s.imp._State().rows(), "approval")
    # A new host invocation must recover the event, rather than write a second one.
    s.frame._boundary = replace(s.frame.boundary, invocation_id="d" * 64)
    got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert got.status == "approved"
    assert got.event.status == "duplicate"
    assert got.event.event_id == first[0].event_id
    assert len(T.typed(s, "candidate_approval")) == 1
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(rows) == 1 and rows[0]["event"] == first[0].event_id
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "invalid"
    assert len([e for e in T.typed(s, "candidate_approval") if e.data["result"] == "approved"]) == 1


@pytest.mark.parametrize("mutation", ["activation", "rollback"])
def test_head_change_before_state_lock_refuses_stale_approval(session, monkeypatch, mutation):
    from g6.metaharness import adapt

    s = session
    other = "tests/test_other.py::test_other"
    cases = {f"h{i}": s.imp.ReviewCase(f"repo-{'bad' if i % 2 else 'ok'}-{i}", "addition", T.REQUIREMENTS)
             for i in range(40)}
    cases.update({f"d{i}": s.imp.ReviewCase(f"repo-ok-{i}", "addition", T.REQUIREMENTS) for i in range(4)})

    def review(repo, *, tests=(), **kwargs):
        index = int(repo.rsplit("-", 1)[1])
        caught = "-bad-" in repo and (index % 4 == 1 and T.EDGE in tests or index % 4 == 3 and other in tests)
        return {"assessment": {"outcome": "defect_detected" if caught else "supported_within_scope"}}

    made = s.imp.review_workflow(cases, dev={f"d{i}": "supported_within_scope" for i in range(4)},
        held_out={f"h{i}": "defect_detected" if i % 2 else "supported_within_scope" for i in range(40)},
        optional_tests={"edge": (T.EDGE,), "other": (other,)}, review=review,
        provenance={"dev": "caller", "held_out": "independent"})
    harness = adapt(made["workflow"], made["factory"], clock=T.rig.Clock())
    assert harness.confirm("Ada")["code"] == "G6_E_META_CONFIRMED"
    _, first = T.drafted(s, harness, "first")
    assert first.status == "recommended"
    decision = first.detail["decision_digest"]
    assert T.person_approves(s.imp, made, decision)["code"] == "G6_E_META_ACTIVATED"
    _, second = T.drafted(s, harness, "second", delta={"extra_checks": ["edge", "other"]})
    assert second.status == "recommended"
    newer = second.detail["decision_digest"]
    if mutation == "rollback":
        assert T.person_approves(s.imp, made, newer)["code"] == "G6_E_META_ACTIVATED"
        decision = newer
    operation = harness._operation

    @contextmanager
    def move_after_read():
        with operation():
            yield
        if mutation == "rollback":
            assert T.surface(s.imp, made).rollback(s.imp.WORKFLOW, 0, answer="Ada")["code"] == "G6_E_META_ROLLED_BACK"
        else:
            assert T.person_approves(s.imp, made, newer)["code"] == "G6_E_META_ACTIVATED"

    with monkeypatch.context() as patch:
        patch.setattr(harness, "_operation", move_after_read)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert got.status == "invalid"
    assert not s.imp._of(s.imp._State().rows(), "approval", decision=decision, result="approved")
    assert T.typed(s, "candidate_approval")[-1].data["result"] == "invalid"
