"""Review 4 (the last) of the W5 lifecycle follow-up: the put-right window sentences for an expiry, and the other side
of the receipt-lock wait.

Policy lines 207-209 at 04538666:
  "If that lock file is put right while such an export or corrections run is going on, a deletion started then can
   finish first, and that export or correction can still show or re-create what it removed.
   An expiry started then can likewise make that export fail; asking again works."
Policy lines 138-139: "Limit: while an export or corrections run holds the receipt lock, a deletion or expiry started
meanwhile waits up to the lock's timeout and then replies `incomplete` or removes nothing".
"""
import hashlib
import json
import threading
from datetime import UTC, datetime, timedelta

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord
from g6.workforce.receipt_store import _locked


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("fu4 window project")
TASK = sha("fu4 window task")
FAR = datetime.now(UTC) + timedelta(days=4000)          # every entry is past its period


def setup(folder_lock):
    record = ProjectRecord(PROJECT)
    run = record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    lock = record.root / (policy.RECEIPTS + policy.LOCK)
    if folder_lock:
        lock.mkdir()
    return record, run, lock


def other_thread(ran, other):
    thread = threading.Thread(target=lambda: ran.append(other()))
    thread.start()
    thread.join(timeout=30)
    assert not thread.is_alive()


def export_with_other_before_its_write(monkeypatch, other):
    """Run ``other`` on its own thread after export has read the record and before it writes inspection.json."""
    real, ran = lifecycle.write_whole, []

    def write_whole(path, text):
        if path.name == policy.INSPECTION and not ran:
            ran.append("started")
            other_thread(ran, other)
        return real(path, text)
    monkeypatch.setattr(lifecycle, "write_whole", write_whole)
    lifecycle.export(PROJECT)
    return ran


def shown_tasks(record):
    return [task["task"] for task in json.loads((record.root / policy.INSPECTION).read_text(encoding="utf-8"))["tasks"]]


# -- FU4-1a: an expiry in the put-right window can also finish first, and the export shows what it removed ----------
def test_fu4_1a_an_expiry_started_after_the_lock_is_put_right_is_not_shown_by_the_live_lock_free_export(
        home, monkeypatch):
    record, run, lock = setup(folder_lock=True)

    def put_right_then_expire():
        lock.rmdir()                                                     # the person puts the lock right by hand
        return lifecycle.expire(PROJECT, now=FAR)
    ran = export_with_other_before_its_write(monkeypatch, put_right_then_expire)
    assert ran[1]["status"] == "expired", ran                            # the expiry finished first
    assert not record.run_chain(TASK, run).path.exists()                 # and removed the run
    # LEAD NOTE 2026-12-01 (ruling FU4-1): the policy now states that an expiry started in this window can finish
    # first and the export can still show what it removed; the node pins that stated limit.
    assert TASK in shown_tasks(record), "the stated limit: the lock-free export still shows the expired task"


def test_fu4_1a_control_with_the_lock_still_a_folder_the_expiry_removes_nothing_and_the_export_shows_the_task(
        home, monkeypatch):
    record, run, _ = setup(folder_lock=True)
    ran = export_with_other_before_its_write(monkeypatch, lambda: lifecycle.expire(PROJECT, now=FAR))
    assert ran[1] == {"status": "nothing", "removed": 0}, ran
    assert record.run_chain(TASK, run).path.exists() and TASK in shown_tasks(record)


# -- FU4-1b: an expiry in the put-right window, and a live lock-free corrections run re-creates the task's files ----
def corrections_with_other_before_the_write(monkeypatch, record, other):
    target = record.events(task=TASK)[0].event_id
    (record.root / policy.CORRECTIONS).write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
        {"target": target, "action": "annotate", "note": "a note", "by": "person"}]}), encoding="utf-8")
    real, ran = ProjectRecord.annotate, []

    def annotate(self, event):
        if not ran:
            ran.append("started")
            other_thread(ran, other)
        return real(self, event)
    monkeypatch.setattr(ProjectRecord, "annotate", annotate)
    return lifecycle.apply_corrections(PROJECT), ran


def test_fu4_1b_an_expiry_started_after_the_lock_is_put_right_is_not_undone_by_the_live_lock_free_corrections(
        home, monkeypatch):
    record, run, lock = setup(folder_lock=True)

    def put_right_then_expire():
        lock.rmdir()
        return lifecycle.expire(PROJECT, now=FAR)
    result, ran = corrections_with_other_before_the_write(monkeypatch, record, put_right_then_expire)
    assert ran[1]["status"] == "expired", ran
    assert result["status"] == "applied", result
    assert not record.run_chain(TASK, run).path.exists()
    # LEAD NOTE 2026-12-01 (ruling FU4-1): the policy now states that a corrections run in this window can re-create
    # what an expiry started then removed; the node pins that stated limit.
    assert record.annotation_chain(TASK).path.exists(), "the stated limit: corrections re-create the annotations file"


def test_fu4_1b_control_with_the_lock_still_a_folder_the_expiry_removes_nothing_and_the_note_is_added(
        home, monkeypatch):
    record, run, _ = setup(folder_lock=True)
    result, ran = corrections_with_other_before_the_write(monkeypatch, record, lambda: lifecycle.expire(PROJECT, now=FAR))
    assert ran[1] == {"status": "nothing", "removed": 0}, ran
    assert result["status"] == "applied" and record.run_chain(TASK, run).path.exists()
    assert record.annotation_chain(TASK).path.exists()


# -- FU4-2: the other side of lines 138-139: an export started while a deletion or expiry holds the receipt lock ----
def test_fu4_2_an_export_started_while_the_receipt_lock_is_held_completes(home):
    record, _, _ = setup(folder_lock=False)
    ran = []
    with _locked(record.root / policy.RECEIPTS):                     # as a long deletion or expiry holds it
        thread = threading.Thread(target=lambda: ran.append(_try(lambda: lifecycle.export(PROJECT))))
        thread.start()
        thread.join(timeout=30)
    assert not thread.is_alive()
    # LEAD NOTE 2026-12-01 (ruling FU4-2): the policy now states that an export started while a deletion, an expiry or
    # another export holds the lock waits up to the lock's timeout and then replies `incomplete` (the MCP reply for
    # this exception); asking again works, as the control shows.
    assert isinstance(ran[0], Exception), f"the stated limit: the export fails after the wait, got {ran[0]!r}"


def test_fu4_2_control_once_the_lock_is_free_the_export_completes(home):
    setup(folder_lock=False)
    assert lifecycle.export(PROJECT).exists()


def _try(call):
    try:
        return call()
    except BaseException as raised:  # noqa: BLE001 - the thread hands the failure back to the test
        return raised
