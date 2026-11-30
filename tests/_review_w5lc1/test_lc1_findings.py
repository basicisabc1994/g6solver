"""Lifecycle follow-up review 1 (at c0e8ed2c). Each test states one claim and fails there. Real files, no fakes."""
import os

import pytest

from g6.harness.workflow import lifecycle, policy

from tests._review_w5lc1.lc1kit import (OTHER_SESSION, OTHER_TASK, PROJECT, TASK, data_files, index_path, new_record,
                                        send, start, unlink_refused, usage_path)


def _delete(scope="task", ident=TASK, **kwargs):
    return lifecycle.delete(PROJECT, scope=scope, ident=ident, by="reviewer", **kwargs)


def _unrelated_session(record):
    """Another task with a session of its own: nothing in it names TASK or TASK's run."""
    other = start(record, "origin-b", task=OTHER_TASK)
    assert send(record, other, task=OTHER_TASK, session=OTHER_SESSION).status == "written"
    return other


def _damage(record, how):
    """What a failed or interrupted write of a session file leaves (an empty ``.part``), or a damaged committed file."""
    index, usage = index_path(record, OTHER_SESSION), usage_path(record, OTHER_SESSION)
    lone = usage.with_name("7" * 64 + policy.SESSION_ACCOUNTING + policy.PART)     # a first write that failed in the write
    path, body = {"empty_usage_part": (usage.with_name(usage.name + policy.PART), b""),
                  "lone_empty_part": (lone, b""),
                  "empty_index_part": (index.with_name(index.name + policy.PART), b""),
                  "damaged_index": (index, b"{not json"),
                  "damaged_usage": (usage, b"{not json")}[how]
    path.write_bytes(body)


DAMAGE = ["empty_usage_part", "lone_empty_part", "empty_index_part", "damaged_index", "damaged_usage"]


# -- L-1: one unreadable session file of ANOTHER session stops every task and run deletion of the project ---------------
@pytest.mark.parametrize("how", DAMAGE)
def test_l1_a_damaged_file_of_an_unrelated_session_does_not_stop_a_task_deletion(home, how):
    record = new_record()
    start(record)                                   # TASK: one run, no session names it
    _unrelated_session(record)
    _damage(record, how)
    first = _delete()
    assert first["status"] == "deleted", first      # fe29aa87 skipped the file it could not read and said "deleted"


@pytest.mark.parametrize("how", DAMAGE)
def test_l1_asking_again_after_that_reply_is_answered_not_raised(home, how):
    record = new_record()
    start(record)
    _unrelated_session(record)
    _damage(record, how)
    _delete()                                       # "incomplete ... Ask again to finish the deletion."
    try:
        second = _delete()
    except Exception as raised:                     # noqa: BLE001 - the claim is that nothing escapes
        pytest.fail(f"asking again raised {type(raised).__name__}: the deletion can never be reported finished")
    assert second["status"] in ("deleted", "refused"), second


@pytest.mark.parametrize("how", DAMAGE)
def test_l1_a_task_the_record_does_not_hold_is_refused_not_raised(home, how):
    record = new_record()
    _unrelated_session(record)
    _damage(record, how)
    try:
        reply = _delete(ident="9" * 64)
    except Exception as raised:                     # noqa: BLE001
        pytest.fail(f"a request for an unknown task raised {type(raised).__name__} instead of being refused")
    assert reply == {"status": "refused", "removed": 0, "why": "no such task in this project's record"}


# -- L-2: a run G6 cannot read in ANOTHER task turns a finished deletion into "incomplete", and it stays so ------------
@pytest.mark.parametrize("how", ["damaged_run", "stray_file"])
def test_l2_a_damaged_run_in_another_task_does_not_make_a_finished_deletion_incomplete(home, how):
    record = new_record()
    start(record)
    bad = start(record, "origin-b", task=OTHER_TASK)
    if how == "damaged_run":
        record.run_chain(OTHER_TASK, bad).path.write_bytes(b"{not json\n")
    else:                                           # what a file manager leaves in a folder the person looked into
        record.run_chain(OTHER_TASK, bad).path.with_name(".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
    first = _delete()
    left = [name for name in data_files(record.root) if TASK in name]
    again = _delete()
    assert first["status"] == "deleted", (
        f"first reply: {first}; files of the task left: {left}; no session file exists: "
        f"{not (record.root / policy.SESSIONS).exists()}; asking again: {again}")


# -- L-3: on Windows the new recursive removal follows a junction and empties the folder it leads to -------------------
@pytest.mark.skipif(os.name != "nt", reason="a junction is a Windows link; a POSIX symlink is unlinked, not followed")
@pytest.mark.parametrize("scope", ["task", "project"])
def test_l3_a_deletion_does_not_empty_a_folder_that_a_junction_in_the_record_leads_to(home, tmp_path, scope):
    import _winapi

    record = new_record()
    start(record)
    outside = tmp_path / "not-g6"
    outside.mkdir()
    kept = outside / "the-persons-own-file.txt"
    kept.write_text("not part of any record", encoding="utf-8")
    _winapi.CreateJunction(str(outside), str(record.root / "tasks" / TASK / "linked"))
    reply = _delete(scope=scope, ident=TASK if scope == "task" else PROJECT)
    assert kept.exists(), f"the deletion removed a file outside G6's state folder; reply: {reply}"


# -- L-4: a deletion that stops at the inspection file cannot be finished, and that file still shows the task ----------
def test_l4_a_deletion_stopped_at_the_inspection_file_can_be_finished_by_asking_again(home, monkeypatch):
    record = new_record()
    start(record)
    inspection = lifecycle.export(PROJECT)
    assert TASK in inspection.read_text(encoding="utf-8")
    with unlink_refused(monkeypatch, policy.INSPECTION):            # the person has the file open
        first = _delete()
    assert first["status"] == "incomplete", first
    second = _delete()                                              # nothing holds the file now
    shown = inspection.exists() and TASK in inspection.read_text(encoding="utf-8")
    assert second["status"] == "deleted" and not shown, (
        f"asking again: {second}; inspection.json still lists the deleted task and its run: {shown}")
