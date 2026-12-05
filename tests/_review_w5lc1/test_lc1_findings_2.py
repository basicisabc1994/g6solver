"""Lifecycle follow-up review 1 (at c0e8ed2c), second file: receipts, refusals, corrections, locks."""
import json
import threading
from contextlib import contextmanager
from datetime import UTC, datetime

from g6.core.ledger import canonical
from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.feedback import FeedbackStore
from g6.harness.workflow.record import RecordUnreadable, now
from g6.workforce.receipt_store import _locked

from tests._review_w5lc1.lc1kit import (OTHER_TASK, PROJECT, TASK, index_path, new_record, send, start,
                                        unlink_refused)


def _delete(scope="task", ident=TASK, **kwargs):
    return lifecycle.delete(PROJECT, scope=scope, ident=ident, by="reviewer", **kwargs)


# -- L-5: a later, separate deletion of the same id rewrites the receipt of the earlier, completed one -----------------
def test_l5_a_second_deletion_of_the_same_task_leaves_the_first_deletions_receipt_as_it_was(home):
    record = new_record()
    start(record)
    january, june = datetime(2026, 1, 10, tzinfo=UTC), datetime(2026, 6, 10, tzinfo=UTC)
    first = _delete(now=january)
    assert first["status"] == "deleted" and first["removed"] == 1
    earlier, = lifecycle.receipts(PROJECT)
    start(record, "origin-later")                   # the same task text is reviewed again: the same task id
    second = _delete(now=june)
    assert second["status"] == "deleted" and second["removed"] == 1
    rows = lifecycle.receipts(PROJECT)
    assert earlier in rows and second["receipt"]["removed"] == second["removed"], (
        f"receipts now: {rows}; the January receipt was {earlier}; the June reply removed {second['removed']} "
        f"and its receipt says {second['receipt']['removed']}")


def test_l5_two_project_deletions_leave_two_receipts(home):
    record = new_record()
    start(record)
    assert _delete(scope="project", ident=PROJECT, now=datetime(2026, 1, 10, tzinfo=UTC))["status"] == "deleted"
    start(record, "origin-later")
    reply = _delete(scope="project", ident=PROJECT, now=datetime(2026, 6, 10, tzinfo=UTC))
    rows = lifecycle.receipts(PROJECT)
    assert [row["at"][:7] for row in rows] == ["2026-01", "2026-06"] and reply["receipt"]["removed"] == reply["removed"], (
        rows, reply)


# -- L-6: a refused request is not "writes nothing": it makes the project's folder and a lock file ---------------------
def test_l6_a_refused_deletion_creates_nothing_on_disk(home):
    record = new_record()
    reply = _delete(ident="9" * 64)
    assert reply["status"] == "refused"
    made = sorted(str(p.relative_to(home)) for p in home.rglob("*")) if home.exists() else []
    assert not record.root.exists(), f"a refused deletion for a project G6 holds nothing of created: {made}"


# -- L-7: through corrections.json an unfinished deletion is reported as "already applied" ----------------------------
def test_l7_an_unfinished_deletion_asked_for_in_corrections_is_not_reported_as_already_applied(home, monkeypatch):
    record = new_record()
    run = start(record)
    assert send(record, run).status == "written"                    # the task has a session index and accounting
    (record.root / policy.CORRECTIONS).write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
        {"action": "delete", "scope": "task", "id": TASK, "by": "person"}]}), encoding="utf-8")
    with unlink_refused(monkeypatch, index_path(record).name):      # the index is open elsewhere
        result = lifecycle.apply_corrections(PROJECT)
    task_gone, index_left = TASK not in record.tasks(), index_path(record).exists()
    assert task_gone and index_left                                 # the deletion started and did not finish
    assert result != {"status": "nothing", "applied": 0, "already": 1, "problems": []}, (
        "the task's files are gone and its session files are not, and the reply is the one a second application of "
        f"an already applied file gets: {result}")


# -- L-8: a task deletion holds one open lock file for every session the project has ----------------------------------
def test_l8_a_deletion_does_not_hold_an_open_lock_file_for_every_session_of_the_project(home, monkeypatch):
    record = new_record()
    start(record)
    folder = record.root / policy.SESSIONS
    folder.mkdir(parents=True)
    for number in range(300):                       # 300 coding sessions in 180 days, none of them about TASK
        session = f"{number:064x}"
        (folder / (session + policy.SESSION_SUFFIX)).write_text(canonical(dict(
            schema="workflow_session_v1", session_id=session, next_seq=1, current_task=OTHER_TASK, closed=False)) + "\n",
            encoding="utf-8")
    real, held, peak = lifecycle._locked, [0], [0]

    @contextmanager
    def counted(path):
        with real(path):
            held[0] += 1
            peak[0] = max(peak[0], held[0])
            try:
                yield
            finally:
                held[0] -= 1
    monkeypatch.setattr(lifecycle, "_locked", counted)
    reply = _delete()
    assert reply["status"] == "deleted"
    # macOS gives a process 256 open files by default and Linux 1024; each held lock is one open file.
    assert peak[0] < 200, f"{peak[0]} lock files were open at once for a project with 300 session indexes"


# -- L-9: a final receipt update that fails once and then succeeds is still reported as unfinished ---------------------
def test_l9_a_deletion_whose_receipt_was_written_on_the_second_try_is_not_reported_unfinished(home, monkeypatch):
    record = new_record()
    start(record)
    real, calls = lifecycle.write_whole, []

    def flaky(path, text):
        if path.name == policy.RECEIPTS:
            calls.append(text)
            if len(calls) == 2:                     # the update after the removals: the file is busy this once
                raise PermissionError("in use")
        return real(path, text)
    monkeypatch.setattr(lifecycle, "write_whole", flaky)
    reply = _delete()
    monkeypatch.setattr(lifecycle, "write_whole", real)
    receipt, = lifecycle.receipts(PROJECT)
    again = _delete()
    assert receipt["removed"] == 1 and again["status"] == "refused"       # all removed, counted, nothing to finish
    assert reply["status"] == "deleted", (
        f"the receipt holds the full count ({receipt['removed']}) and asking again is refused, yet the reply was: {reply}")


# -- L-10: a feedback store whose lock is only busy is removed whole by a task deletion --------------------------------
def test_l10_a_busy_feedback_lock_does_not_cost_the_person_their_opt_out(home, monkeypatch):
    monkeypatch.setenv("G6_FEEDBACK_QUESTION", "on")
    record = new_record()
    start(record)
    FeedbackStore(PROJECT).opt("out", by="person", at=now(), via="corrections")
    assert FeedbackStore(PROJECT).opted_in()[0] is False
    release, held = threading.Event(), threading.Event()

    def hold():                                     # another G6 server is in the feedback store for a few seconds
        with _locked(record.root / policy.FEEDBACK):
            held.set()
            release.wait(60)
    holder = threading.Thread(target=hold, daemon=True)
    holder.start()
    assert held.wait(5)
    try:
        reply = _delete()
    finally:
        release.set()
        holder.join(10)
    try:
        opted_in = FeedbackStore(PROJECT).opted_in()[0]
    except RecordUnreadable:                        # on Windows the head outlives the file: the store is unreadable
        opted_in = "the store can no longer be read"
    assert (record.root / policy.FEEDBACK).exists() and opted_in is False, (
        f"the deletion of one task removed the project's feedback file, opt-out included (opted in now: {opted_in}); "
        f"reply: {reply}")


# -- L-11: expiry writes receipts without the lock a deletion now takes, so it can drop a deletion's receipt -----------
def test_l11_an_expiry_in_another_server_does_not_drop_the_receipt_of_a_finished_deletion(home, monkeypatch):
    record = new_record()
    start(record, task=OTHER_TASK, at="2020-01-01T00:00:00Z")       # old enough to expire
    start(record)
    real, entered = lifecycle._write_receipts, []

    def interleaved(rec, rows):
        if not entered:                             # expiry has read the receipts and not yet written them back
            entered.append(1)
            # LEAD NOTE 2026-11-30 (ruling RL-J): the reviewer had a second server complete a deletion inside this
            # window. Expiry now holds the receipt lock over its read and write, so that deletion cannot happen
            # here: it waits for the lock, gives up, and must have removed nothing without a receipt. It is asked
            # again once expiry has returned, and both receipt lines must then be there.
            entered.append(_delete())
        return real(rec, rows)
    monkeypatch.setattr(lifecycle, "_write_receipts", interleaved)
    assert lifecycle.expire(PROJECT)["status"] == "expired"
    inside = entered[1]
    assert inside["status"] == "incomplete" and inside["removed"] == 0, inside
    assert TASK in record.tasks()
    assert _delete()["status"] == "deleted"
    reasons = [row["reason"] for row in lifecycle.receipts(PROJECT)]
    assert "deletion_requested" in reasons and "expired" in reasons, f"receipts: {reasons}"
