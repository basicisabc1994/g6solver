"""Review of follow-up 1, finding FU1-1: a line-only retry keeps an export that still shows the deleted task.

LC4-9 made a line-only retry keep an export whose ``written_at`` is later than the unfinished line's ``at``
(lifecycle.py:210-216, 648-649). That export is not known to be made after the scope was gone: a deletion left
unfinished before its scope files went (here: a busy bound feedback chain at ``_strip``) leaves the task in place, an
export made then shows it, and expiry then removes the task's old run without touching that export (still inside its
own 30 days). The retry is now admitted only by its line, keeps the export, and replies ``deleted`` while
``inspection.json`` still lists the task. The policy: deletion removes "the inspection file made from them".

Every step is a real request with its own clock (``now=``), in the order a person can make them: delete (busy lock
held by another G6 process: here a second handle in this process, which ``_locked`` treats the same way), export,
expire, delete again.
"""
import hashlib
import json
from datetime import UTC, datetime, timedelta

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.feedback import FeedbackStore
from g6.harness.workflow.record import ProjectRecord, format_time
from g6.workforce.receipt_store import _locked


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("fu1 line-only later export project")
TASK, OTHER = sha("fu1 line-only later export task"), sha("fu1 line-only later export other")
T0 = datetime(2025, 1, 1, tzinfo=UTC)


def day(n):
    return T0 + timedelta(days=n)


def setup():
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"), at=format_time(day(0)))
    record.start_run(OTHER, "loop_session", "origin-2", baseline_sha256=sha("b"), at=format_time(day(160)))
    FeedbackStore(PROJECT).opt("in", by="person", at=format_time(day(160)), via="test")   # a bound-entries chain
    return record


def shown(record):
    path = record.root / policy.INSPECTION
    return [t["task"] for t in json.loads(path.read_text(encoding="utf-8"))["tasks"]] if path.exists() else []


def run_timeline(record, *, busy_first_delete):
    if busy_first_delete:
        with _locked(record.root / policy.FEEDBACK):             # another G6 process is writing feedback
            first = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person", now=day(170))
        assert first["status"] == "incomplete", first
    else:
        first = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person", now=day(170))
        assert first["status"] == "deleted", first
    lifecycle.export(PROJECT, now=day(175))                       # the person looks at the record
    expired = lifecycle.expire(PROJECT, now=day(181))             # the task's only run is past 180 days
    return first, expired


def test_fu1_1_a_line_only_retry_does_not_keep_an_export_that_shows_the_deleted_task(home):
    record = setup()
    run_timeline(record, busy_first_delete=True)
    assert TASK in shown(record)                                  # the export made while the deletion was unfinished
    assert not (record.root / "tasks" / TASK).exists()            # expiry removed the task's files
    retry = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person", now=day(182))
    assert retry["status"] == "deleted", retry
    assert TASK not in shown(record), "after a retry that replied deleted, inspection.json still lists the task"


def test_fu1_1_control_the_same_timeline_with_a_deletion_that_finished_shows_nothing_of_the_task(home):
    record = setup()
    run_timeline(record, busy_first_delete=False)
    assert TASK not in shown(record) and OTHER in shown(record)
