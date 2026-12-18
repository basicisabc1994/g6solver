"""Exploratory stronger-policy probes, not automatic findings.

These rewrite a valid ledger event through ProjectRecord.append. They test stricter
request/actor/typed-marker binding than the stated receipt-and-result recovery rule.
Run explicitly with run.py REV --exploratory; interpret failures with that limitation.
"""
from dataclasses import replace
import json
import pytest
from g6.harness import session_frame as sf
from g6.harness.workflow.record import ProjectRecord
from tests.harness import test_improvement as T
from tests.harness.test_improvement_repair1 import approved
from tests._review_w4cfur2.test_probes import (
    disk_session, next_frame, approvals, journal, crash, refused_without_consumption,
)


@pytest.mark.parametrize("point", ["completed", "pending_with_event", "no_journal"])
@pytest.mark.parametrize("damage", ["wrong_occurrence", "actor_none", "untyped"])
def test_recovery_does_not_adopt_nonmatching_request(disk_session, monkeypatch, point, damage):
    """The named event should be an approved typed occurrence of the receipt's request."""
    from g6.harness.workflow.record import event_id

    s = disk_session
    harness, made, decision = approved(s, record=False)
    receipt = crash(s, monkeypatch, harness, decision, "completed" if point == "no_journal" else point)
    record = s.frame.boundary.record
    first, = approvals(record)
    chain = record.run_chain(first.task, first.run)
    entries = chain.entries()
    # Replace via the real chain append path, preserving hash validity and record rules.
    chain.path.unlink()
    changed = first
    if damage == "wrong_occurrence":
        changed = replace(first, event_id=event_id(first.run, first.kind, "9" * 64),
                          data={**first.data, "invocation_id": "9" * 64})
    elif damage == "actor_none":
        changed = replace(first, data={**first.data, "actor": "none"})
    else:
        changed = replace(first, data={k: v for k, v in first.data.items() if k != "w_version"})
    from g6.harness.workflow.record import Event
    for entry in entries:
        event = changed if entry["id"] == first.event_id else Event.from_body(entry["body"])
        assert record.append(event)
    assert record.events()  # a valid, readable ProjectRecord, not broken JSON or a bad hash
    path = journal(s, receipt)
    pending = json.loads(path.read_bytes())
    if point == "completed":
        pending.update(event=changed.event_id, seq=changed.data["seq"])
        path.write_text(json.dumps(pending), encoding="utf-8")
    elif point == "no_journal":
        path.unlink()
    frame = next_frame(s, monkeypatch)
    before = s.imp._State().rows()
    # Fallback scan is intentionally run on the original project's new run.
    if point == "no_journal":
        frame = next_frame(s, monkeypatch, project=record.project)
    got = s.imp.approve(decision, frame=frame, harness=T.surface(s.imp, made).harness(s.imp.WORKFLOW))
    refused_without_consumption(s, got, before)
