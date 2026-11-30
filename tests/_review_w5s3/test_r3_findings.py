"""Third independent review of the typed workflow record (at fe29aa87). Each test states one claim and fails there."""
import os
import pathlib
import threading

from g6.harness.workflow import _store, lifecycle, policy, typed_writer
from g6.workforce.receipt_store import _locked

from r3kit import (OTHER_TASK, PROJECT, SESSION, TASK, far, index, index_path, new_record, send, start, typed_on_disk,
                   usage, usage_path)


# -- X-1: a task deletion that stops at the session files has already removed the task, leaves no receipt, and cannot
#         be asked again ------------------------------------------------------------------------------------------------
def test_x1_a_task_deletion_that_reports_incomplete_can_be_completed_and_leaves_its_receipt(home, monkeypatch):
    record = new_record()
    run = start(record)
    assert send(record, run).status == "written"
    if os.name == "nt":
        held = open(index_path(record), "rb")           # the index is open elsewhere (a scanner, a backup, an editor)
        try:
            first = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")
        finally:
            held.close()
    else:
        real = pathlib.Path.unlink

        def unlink(self, *args, **kwargs):
            if self.name == SESSION + policy.SESSION_SUFFIX:
                raise PermissionError("in use")
            return real(self, *args, **kwargs)
        monkeypatch.setattr(pathlib.Path, "unlink", unlink)
        first = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")
        monkeypatch.setattr(pathlib.Path, "unlink", real)
    # Lead, ruling D-1: the reply counts what it removed. The review recorded `removed == 0` here as the defect
    # ("nothing is reported as deleted" while the task's files were gone); the repaired reply must not say 0.
    assert first["status"] == "incomplete" and first["removed"] >= 1
    task_files_gone = TASK not in record.tasks()                          # ...but the task's events are gone already
    second = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")   # nothing holds the index now
    receipts = lifecycle.receipts(PROJECT)
    left = (index(record) is not None, usage(record) is not None)
    assert second["status"] == "deleted" and len(receipts) == 1 and left == (False, False), (
        f"task files gone after the 'incomplete' reply: {task_files_gone}; asking again: {second}; "
        f"receipts: {len(receipts)}; index and accounting still there: {left}")


# -- X-2: a run's lock that is merely busy is reported as an unreadable record; at the append it also costs a position ---
def _hold(path):
    """Another writer holds this run's lock (a second session appending to a long run). Returns the release."""
    release, held = threading.Event(), threading.Event()

    def hold():
        with _locked(path):
            held.set()
            release.wait(30)
    threading.Thread(target=hold, daemon=True).start()
    assert held.wait(5)
    return release


def test_x2_a_busy_run_lock_is_a_lock_failure_not_an_unreadable_record(home):
    record = new_record()
    run = start(record)
    assert send(record, run).status == "written"
    release = _hold(record.run_chain(TASK, run).path)
    try:
        result = send(record, run)                        # waits the lock's 5 seconds
    finally:
        release.set()
    assert result.status == "missing" and result.missing == ("lock_failed",), result.missing
    # the run was never damaged: the same call goes through once the other writer is done


def test_x2_a_busy_run_lock_at_the_append_is_a_lock_failure(home, monkeypatch):
    record = new_record()
    run = start(record)
    assert send(record, run).status == "written"
    chain, releases = record.run_chain(TASK, run).path, []
    real = typed_writer.reserve_sequence

    def reserve(*args, **kwargs):
        seq = real(*args, **kwargs)
        releases.append(_hold(chain))                     # another session's append takes the run between the two steps
        return seq
    monkeypatch.setattr(typed_writer, "reserve_sequence", reserve)
    try:
        result = send(record, run)
    finally:
        for release in releases:
            release.set()
    spent = index(record)["next_seq"] - len(typed_on_disk(record))
    assert result.missing == ("lock_failed",), (result.missing, f"positions spent with no event: {spent}")


# -- X-3: a deleted run's id (and a deleted task's id) stays in a session's files --------------------------------------
def _named_in_files(folder, needles):
    found = []
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        text = path.read_bytes().decode("utf-8", "replace")
        found += [(path.name[-16:], label) for label, needle in needles.items() if needle in text]
    return found


def test_x3_a_deleted_run_is_named_nowhere_in_the_projects_record(home):
    record = new_record()
    gone, kept = start(record), start(record, "origin-b")
    assert send(record, gone).status == "written" and send(record, kept).status == "written"
    reply = lifecycle.delete(PROJECT, scope="run", ident=gone, by="reviewer")
    assert reply["status"] == "deleted"
    found = _named_in_files(record.root, {"run id (hex)": gone, "run id (integer)": str(int(gone, 16))})
    assert not found, f"the deleted run is still named in: {found}"


def test_x3_a_deleted_task_is_named_nowhere_in_the_projects_record(home):
    record = new_record()
    run_a, run_b = start(record), start(record, "origin-b", task=OTHER_TASK)
    assert send(record, run_b, task=OTHER_TASK).status == "written" and send(record, run_a).status == "written"
    reply = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")
    assert reply["status"] == "deleted"
    found = _named_in_files(record.root, {"task id": TASK, "run id (integer)": str(int(run_a, 16))})
    assert not found, f"the deleted task is still named in: {found}"


# -- X-4: an accounting file's .part left by a failed first write is never removed by expiry or task deletion ----------
def test_x4_a_part_file_left_by_a_failed_first_write_goes_at_expiry(home, monkeypatch):
    record = new_record()
    run = start(record)
    real = os.replace

    def refuse(src, dst, *args, **kwargs):
        if str(dst).endswith(policy.SESSION_ACCOUNTING):   # the move into place fails (the .part is open elsewhere)
            raise PermissionError("in use")
        return real(src, dst, *args, **kwargs)
    monkeypatch.setattr(_store.os, "replace", refuse)
    assert send(record, run).missing == ("append_failed",)
    monkeypatch.setattr(_store.os, "replace", real)
    folder = index_path(record).parent
    part = usage_path(record).with_name(usage_path(record).name + policy.PART)
    assert part.exists() and not index_path(record).exists() and not usage_path(record).exists()
    lifecycle.expire(PROJECT, now=far(400))                # every period in the policy has passed
    after_expiry = sorted(p.name[-16:] for p in folder.iterdir() if not p.name.endswith(policy.LOCK))
    assert after_expiry == [], f"left after expiry at +400 days: {after_expiry}"
