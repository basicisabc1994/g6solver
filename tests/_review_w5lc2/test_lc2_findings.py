"""Lifecycle follow-up review 2 (at b3b6bbed): each finding is one failing test, with a passing control beside it."""
import os
import pathlib
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from g6.harness.workflow import _store, lifecycle, policy, typed_writer
from g6.harness.workflow.feedback import FeedbackStore
from g6.harness.workflow.record import format_time, now
from g6.workforce.receipt_store import _locked

from tests._review_w5lc1.lc1kit import (OTHER_TASK, PROJECT, SESSION, TASK, index_path, new_record, read, send, start,
                                        unlink_refused, usage_path)

LONG_AGO = datetime.now(UTC) - timedelta(days=200)
STAMP = format_time(LONG_AGO)


def _delete(scope="task", ident=TASK, **kwargs):
    return lifecycle.delete(PROJECT, scope=scope, ident=ident, by="reviewer", **kwargs)


def _reasons():
    return [row["reason"] for row in lifecycle.receipts(PROJECT)]


def _age(*paths):
    """As if these files were last written 200 days ago (which is when their events say they were)."""
    for path in paths:
        os.utime(path, (LONG_AGO.timestamp(), LONG_AGO.timestamp()))


def _old_session(record, *tasks):
    """One session with one typed event, 200 days old, in a run of each task; its files as old as its events."""
    runs = []
    for number, task in enumerate(tasks):
        run = start(record, f"origin-{number}", task=task, at=STAMP)
        assert send(record, run, task=task, at=STAMP).status == "written"
        runs.append(run)
    _age(index_path(record), usage_path(record))
    return runs


# -- F-1: an unrelated busy lock at the pruning step leaves a finished deletion "incomplete", and it can never finish ----
STRAY_LOCK = "ab" * 16 + policy.RUN_SUFFIX + policy.LOCK


def _stray_lock_folder(record):
    """Another task's folder that holds only a lock (a run of it is being started or written by another server)."""
    folder = record.root / "tasks" / OTHER_TASK / "runs"
    folder.mkdir(parents=True)
    (folder / STRAY_LOCK).write_bytes(b"")


def test_f1_a_busy_lock_in_another_tasks_folder_does_not_leave_the_deletion_unfinishable(home, monkeypatch):
    record = new_record()
    start(record)
    _stray_lock_folder(record)
    with unlink_refused(monkeypatch, STRAY_LOCK):   # as a lock file open in another process is on Windows
        first = _delete()
    assert not (record.root / "tasks" / TASK).exists()          # everything the scope names is already gone
    again = _delete()                                            # the reply said: ask again to finish the deletion
    assert "deletion_requested" in _reasons(), (
        f"first reply: {first['status']} ({first.get('why')}); asking again: {again}; receipts: {_reasons()}")


def test_f1_control_the_same_deletion_with_no_busy_lock_finishes_and_prunes(home):
    record = new_record()
    start(record)
    _stray_lock_folder(record)
    assert _delete()["status"] == "deleted" and _reasons() == ["deletion_requested"]
    assert not (record.root / "tasks" / OTHER_TASK).exists()


# -- F-2: an expiry that removed files and then met a file it could not remove leaves no receipt -------------------------
def _two_old_runs(record):
    first, second = sorted([TASK, OTHER_TASK])
    for number, task in enumerate((first, second)):
        start(record, f"origin-{number}", task=task, at=STAMP)
    run_file, = (record.root / "tasks" / second / "runs").glob("*" + policy.RUN_SUFFIX)
    return record.root / "tasks" / first, run_file


def test_f2_an_expiry_stopped_by_a_busy_file_still_leaves_a_receipt_for_what_it_removed(home, monkeypatch):
    record = new_record()
    first_folder, second_run = _two_old_runs(record)
    with unlink_refused(monkeypatch, second_run.name):
        try:
            outcome = lifecycle.expire(PROJECT)
        except OSError as raised:
            outcome = f"raised {type(raised).__name__}"
    assert not list(first_folder.rglob("*" + policy.RUN_SUFFIX))        # the first run did expire and was removed
    assert "expired" in _reasons(), f"expire: {outcome}; receipts: {lifecycle.receipts(PROJECT)}"


def test_f2_control_an_expiry_nothing_stops_leaves_one_receipt_with_its_count(home):
    record = new_record()
    _two_old_runs(record)
    result = lifecycle.expire(PROJECT)
    assert result["status"] == "expired" and result["removed"] == 2
    assert [(row["reason"], row["removed"]) for row in lifecycle.receipts(PROJECT)] == [("expired", 2)]


# -- F-3: the receipt lock a deletion holds (for all of its work) costs a concurrent expiry its receipt ------------------
def test_f3_an_expiry_while_a_deletion_holds_the_receipt_lock_still_leaves_its_receipt(home):
    record = new_record()
    _two_old_runs(record)
    with _locked(record.root / policy.RECEIPTS):    # another server is inside a deletion (it holds this throughout)
        try:
            outcome = lifecycle.expire(PROJECT)
        except OSError as raised:
            outcome = f"raised {type(raised).__name__}"
    later = lifecycle.expire(PROJECT)
    gone = not list((record.root / "tasks").rglob("*" + policy.RUN_SUFFIX))
    assert gone and "expired" in _reasons(), (
        f"expire under a busy receipt lock: {outcome}; runs removed: {gone}; the next expire: {later}; "
        f"receipts: {lifecycle.receipts(PROJECT)}")


# -- F-4: two deletions of one task, the second waiting on the first, leave two completed receipts -----------------------
def test_f4_a_deletion_that_waited_for_another_deletion_of_the_same_task_is_refused(home, monkeypatch):
    record = new_record()
    start(record)
    real, other = lifecycle._locked, {}

    @contextmanager
    def waiting(path):                              # this request reaches the receipt lock while another server's
        if path.name == policy.RECEIPTS and not other:      # deletion of the same task holds it, and waits it out
            other["reply"] = None
            monkeypatch.setattr(lifecycle, "_locked", real)
            other["reply"] = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="the other server")
        with real(path):
            yield
    monkeypatch.setattr(lifecycle, "_locked", waiting)
    second = _delete()
    assert other["reply"]["status"] == "deleted" and other["reply"]["removed"] == 1
    assert second["status"] == "refused" and _reasons() == ["deletion_requested"], (
        f"the waiting request: {second.get('status')}, removed {second.get('removed')}; "
        f"receipts: {[(r['reason'], r['removed']) for r in lifecycle.receipts(PROJECT)]}")


def test_f4_control_the_same_two_deletions_one_after_the_other(home):
    record = new_record()
    start(record)
    assert _delete()["status"] == "deleted"
    assert _delete()["status"] == "refused" and _reasons() == ["deletion_requested"]


# -- F-5: a busy lock on the one file that still names a task makes the deletion say there is no such task ---------------
def _only_feedback_names_the_task(monkeypatch):
    monkeypatch.setenv("G6_FEEDBACK_QUESTION", "on")
    store = FeedbackStore(PROJECT)
    store.opt("in", by="person", at=now(), via="corrections")
    store.unsolicited(TASK, "a short remark", relayed_by="agent", at=now())
    assert any(isinstance(e["body"], dict) and e["body"].get("task") == TASK for e in store.entries())


def test_f5_a_busy_chain_lock_at_discovery_is_not_reported_as_no_such_task(home, monkeypatch):
    _only_feedback_names_the_task(monkeypatch)
    record = new_record()
    with _locked(record.root / policy.FEEDBACK):    # another server is in the feedback store
        reply = _delete()
    held = [e for e in FeedbackStore(PROJECT).entries() if e["body"].get("task") == TASK]
    assert held and reply["status"] != "refused", f"reply: {reply}; entries about the task still held: {len(held)}"


def test_f5_control_with_the_lock_free_the_entry_is_found_and_removed(home, monkeypatch):
    _only_feedback_names_the_task(monkeypatch)
    reply = _delete()
    assert reply["status"] == "deleted" and reply["removed"] == 1
    assert not [e for e in FeedbackStore(PROJECT).entries() if e["body"].get("task") == TASK]


# -- F-6: one failed head write during a deletion's rewrite, and the retry removes the whole feedback file ---------------
def _opted_out_with_a_remark_about_the_task(monkeypatch):
    monkeypatch.setenv("G6_FEEDBACK_QUESTION", "on")
    store = FeedbackStore(PROJECT)
    store.opt("in", by="person", at=now(), via="corrections")
    store.unsolicited(TASK, "a short remark", relayed_by="agent", at=now())
    store.opt("out", by="person", at=now(), via="corrections")
    assert store.opted_in()[0] is False


def test_f6_a_failed_head_write_does_not_cost_the_person_their_opt_out_on_the_retry(home, monkeypatch):
    record = new_record()
    start(record)
    _opted_out_with_a_remark_about_the_task(monkeypatch)
    real, failed = _store._replace, []

    def replace(path, text):                        # the head is open elsewhere for a moment (a scanner, on Windows)
        if path.name == "feedback" + policy.HEAD and not failed:
            failed.append(path.name)
            raise PermissionError("in use")
        return real(path, text)
    monkeypatch.setattr(_store, "_replace", replace)
    first = _delete()
    again = _delete()
    kept = os.path.lexists(record.root / policy.FEEDBACK)
    assert failed and first["status"] == "incomplete"
    assert kept and FeedbackStore(PROJECT).opted_in()[0] is False, (
        f"first: {first['status']}; retry: {again['status']}, unreadable_removed={again.get('unreadable_removed')}; "
        f"feedback file kept: {kept}")


def test_f6_control_with_no_failure_the_remark_goes_and_the_opt_out_stays(home, monkeypatch):
    record = new_record()
    start(record)
    _opted_out_with_a_remark_about_the_task(monkeypatch)
    reply = _delete()
    assert reply["status"] == "deleted" and "unreadable_removed" not in reply
    assert FeedbackStore(PROJECT).opted_in()[0] is False
    assert not [e for e in FeedbackStore(PROJECT).entries() if e["body"].get("task") == TASK]


# -- F-7: the session period is read from the index's modification time, which other steps move ------------------------
def test_f7a_a_task_deletions_scrub_does_not_restart_the_period_of_a_session_whose_events_are_past_it(home):
    record = new_record()
    _old_session(record, TASK, OTHER_TASK)          # the session's newest event is 200 days old
    assert read(index_path(record))["current_task"] == OTHER_TASK
    assert _delete(ident=OTHER_TASK)["status"] == "deleted"     # today: the scrub rewrites the index
    result = lifecycle.expire(PROJECT)
    assert not list((record.root / "tasks").rglob("*" + policy.RUN_SUFFIX))   # the remaining task's run expired today
    left = sorted(p.name[64:] for p in (record.root / policy.SESSIONS).glob("*.json"))
    assert not left, (f"expire: {result['status']}, removed {result['removed']}; session files kept: {left}; the "
                      f"accounting still names the expired run: {read(usage_path(record))}")


def test_f7b_an_expiry_that_failed_once_on_a_busy_file_does_not_restart_the_sessions_period(home, monkeypatch):
    record = new_record()
    _old_session(record, TASK)
    with unlink_refused(monkeypatch, usage_path(record).name):  # the accounting is open elsewhere for this one expiry
        first = lifecycle.expire(PROJECT)
    assert first["status"] == "expired" and index_path(record).exists() and usage_path(record).exists()
    second = lifecycle.expire(PROJECT)
    age_days = (datetime.now(UTC).timestamp() - index_path(record).stat().st_mtime) / 86400 if index_path(
        record).exists() else None
    assert not index_path(record).exists() and not usage_path(record).exists(), (
        f"second expire: {second}; the index is still held and is now {age_days:.4f} days old by its mtime")


def test_f7_control_a_session_past_its_period_goes_with_its_events(home):
    record = new_record()
    _old_session(record, TASK, OTHER_TASK)
    result = lifecycle.expire(PROJECT)
    assert result["status"] == "expired" and result["removed"] == 4     # two runs, the index, the accounting
    assert not index_path(record).exists() and not usage_path(record).exists()


def test_f7_control_a_young_orphan_index_is_kept(home):
    record = new_record()
    _old_session(record, TASK)
    _delete()                                       # no event left; the pair goes whole with the task
    run = start(record, "origin-new", task=OTHER_TASK)
    assert send(record, run, task=OTHER_TASK).status == "written"
    assert lifecycle.expire(PROJECT)["status"] == "nothing" and index_path(record).exists()


# -- F-8: a session file with a second name (a hard link) stops project deletion for good ------------------------------
def test_f8_project_deletion_removes_a_session_file_that_is_not_a_plain_file(home, tmp_path):
    record = new_record()
    run = start(record)
    assert send(record, run).status == "written"
    os.link(index_path(record), tmp_path / "second-name.json")
    first, again = _delete("project", PROJECT), _delete("project", PROJECT)
    left = sorted(p.name[-12:] for p in record.root.rglob("*") if p.is_file() and not p.name.endswith(policy.LOCK)
                  and p.name != policy.RECEIPTS)
    assert again["status"] == "deleted" and not left, (
        f"first: {first['status']}; again: {again['status']} ({again.get('why')}); still held: {left}")
    assert (tmp_path / "second-name.json").exists()             # the other name is outside the record: not G6's


def test_f8_control_project_deletion_removes_plain_session_files(home):
    record = new_record()
    run = start(record)
    assert send(record, run).status == "written"
    assert _delete("project", PROJECT)["status"] == "deleted"
    assert not (record.root / policy.SESSIONS).exists()


# -- F-9: a withdrawn first reservation leaves a session pair that was not there before --------------------------------
def _run_goes_after_the_reservation(monkeypatch, record, run):
    real = typed_writer.reserve_sequence

    def reserve(*args, **kwargs):                   # a deletion removes the run's own files here; that needs no gate
        seq = real(*args, **kwargs)
        for path in record.run_chain(TASK, run).files():
            pathlib.Path(path).unlink(missing_ok=True)
        return seq
    monkeypatch.setattr(typed_writer, "reserve_sequence", reserve)


def _session_files(record):
    folder = record.root / policy.SESSIONS
    return {p.name[64:]: p.read_bytes() for p in folder.glob("*") if not p.name.endswith(policy.LOCK)} if (
        folder.is_dir()) else {}


def test_f9_a_withdrawn_first_reservation_leaves_no_session_file_behind(home, monkeypatch):
    record = new_record()
    run = start(record)
    start(record, "origin-kept")                    # the task keeps another run: its folder stays
    _run_goes_after_the_reservation(monkeypatch, record, run)
    result = send(record, run)
    assert result.status == "missing" and result.missing == ("envelope_invalid",)
    assert _session_files(record) == {}, f"left behind by a reservation that was taken back: {_session_files(record)}"


def test_f9_control_a_withdrawn_later_reservation_restores_the_pair_as_it_was(home, monkeypatch):
    record = new_record()
    run, kept = start(record), start(record, "origin-kept")
    assert send(record, kept).status == "written"
    before = _session_files(record)
    _run_goes_after_the_reservation(monkeypatch, record, run)
    result = send(record, run)
    assert result.status == "missing" and result.missing == ("envelope_invalid",)
    assert _session_files(record) == before
