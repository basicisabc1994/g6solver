# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Receipt journal references need ledger evidence; pending destinations can be voided.

Real project records, writer sessions and mutexes; only the existing offline review
fixture substitutes review execution. No permission or temp-fixture substitutions.
"""
from __future__ import annotations

import json
from dataclasses import replace

import pytest

from g6.harness import session_frame as sf
from g6.harness.workflow.record import ProjectRecord
from tests.harness import test_improvement as T
from tests.harness.test_improvement_fu import disk_session  # noqa: F401
from tests.harness.test_improvement_repair1 import Crash, approved


def next_frame(s, monkeypatch):
    record = ProjectRecord("f" * 64)
    run = record.start_run(T.H, "loop_session", "restart", baseline_sha256=T.H)
    boundary = replace(s.frame.boundary, record=record, run=run,
                       session_id="e" * 64, invocation_id="d" * 64)
    frame = sf.Frame(boundary, s.tmp, "task", client="claude_code", attachments=())
    monkeypatch.setattr(frame, "_scan", lambda: s.manifests[-1])
    assert frame.snapshot("before").snapshot.status == "written"
    return frame


def journal(s, receipt):
    return s.tmp / "home" / "improvement" / "approval_events" / (receipt + ".json")


def approvals(record):
    return [e for e in record.events() if e.kind == "candidate_approval" and e.data["result"] == "approved"]


@pytest.mark.parametrize("damage", ["unreadable_history", "wrong_project", "wrong_seq", "wrong_request"])
def test_completed_reference_requires_bound_record(disk_session, monkeypatch, damage):
    """Removing ledger validation must not turn a bad reference into consumed consent."""
    s = disk_session
    harness, made, decision = approved(s, record=False)
    append = s.imp._StateLedger.append

    def crash_row(ledger, kind, ident, body):
        if kind == "approval":
            raise Crash()
        return append(ledger, kind, ident, body)

    with monkeypatch.context() as patch:
        patch.setattr(s.imp._StateLedger, "append", crash_row)
        with pytest.raises(Crash):
            s.imp.approve(decision, frame=s.frame, harness=harness)
    first, = approvals(s.frame.boundary.record)
    frame = next_frame(s, monkeypatch)
    path = journal(s, first.data["approval_sha256"])
    original = path.read_bytes()
    entry = json.loads(original)
    chain = s.frame.boundary.record.run_chain(first.task, first.run).path
    history = chain.read_bytes()
    if damage == "unreadable_history":
        chain.write_bytes(b"not JSON\n")
    else:
        if damage == "wrong_project":
            entry["boundary"]["project"] = frame.boundary.record.project
        elif damage == "wrong_seq":
            entry["seq"] += 100
        else:
            data = {k: v for k, v in first.data.items()
                    if k not in ("w_version", "session_id", "seq", "phase", "invocation_id")}
            data["approval_sha256"] = "9" * 64
            other = sf.write(s.frame.boundary, "candidate_approval", data, occurrence_id="8" * 64)
            assert other.status == "written"
            entry.update(event=other.event_id, seq=other.seq)
        path.write_text(json.dumps(entry), encoding="utf-8")
    before = s.imp._State().rows()
    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    got = s.imp.approve(decision, frame=frame, harness=harness)
    assert got.status == "blocked"
    assert got.detail["code"] == "G6_E_WORKFLOW_RECORD_UNREADABLE"
    assert got.event.status == "missing" and not got.event.event_id
    assert not approvals(frame.boundary.record)
    # This also reacquires the real mutex: refusal must not retain it or consume consent.
    assert s.imp._State().rows() == before
    if damage == "unreadable_history":
        chain.write_bytes(history)
    path.write_bytes(original)
    retry = s.imp.approve(decision, frame=frame, harness=harness)
    assert retry.status == "approved" and retry.event.status == "duplicate"
    assert retry.event.event_id == first.event_id
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(rows) == 1 and rows[0]["consent"] == first.data["approval_sha256"]


@pytest.mark.parametrize("record_exists", [False, True])
def test_closed_pending_destination_is_settled_from_ledger(disk_session, monkeypatch, record_exists):
    """Reusing a closed destination strands consent; ignoring an appended event duplicates it."""
    s = disk_session
    harness, made, decision = approved(s, record=False)
    append = s.frame.boundary.record.append
    write = sf.write

    def crash_before_event(boundary, kind, data, **kwargs):
        if kind == "candidate_approval":
            raise Crash()
        return write(boundary, kind, data, **kwargs)

    def crash_after_event(event):
        result = append(event)
        if event.kind == "candidate_approval":
            raise Crash()
        return result

    with monkeypatch.context() as patch:
        if record_exists:
            patch.setattr(s.frame.boundary.record, "append", crash_after_event)
        else:
            patch.setattr(sf, "write", crash_before_event)
        with pytest.raises(Crash):
            s.imp.approve(decision, frame=s.frame, harness=harness)
    with harness._operation():
        receipt = harness.ledger.rows("client_consent")[-1]["_id"]
    path = journal(s, receipt)
    assert not json.loads(path.read_bytes()).get("event")
    assert len(approvals(s.frame.boundary.record)) == int(record_exists)
    assert not s.imp._of(s.imp._State().rows(), "approval")
    assert s.frame.close().status == "written"
    frame = next_frame(s, monkeypatch)
    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    got = s.imp.approve(decision, frame=frame, harness=harness)
    assert got.status == "approved"
    assert got.event.status == ("duplicate" if record_exists else "written")
    first_events = approvals(s.frame.boundary.record)
    second_events = approvals(frame.boundary.record)
    assert len(first_events) == int(record_exists)
    assert len(second_events) == int(not record_exists)
    event, = first_events + second_events
    completed = json.loads(path.read_bytes())
    assert completed["boundary"]["project"] == event.project
    assert completed["event"] == event.event_id and completed["seq"] == event.data["seq"]
    rows = s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert len(rows) == 1 and rows[0]["event"] == event.event_id and rows[0]["consent"] == receipt
    assert s.imp.approve(decision, frame=frame, harness=harness).status == "invalid"
    assert len(approvals(s.frame.boundary.record) + approvals(frame.boundary.record)) == 1
