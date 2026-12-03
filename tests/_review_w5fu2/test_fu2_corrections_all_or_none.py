"""Review 2, finding FU2-1: with a non-regular receipt lock, a delete row is no longer checked, so a corrections file
whose delete row is wrong is applied in part instead of refused whole.

`apply_corrections` (lifecycle.py:1050) appends `blocked_deletion` for a delete row in place of `check(...)` when the
receipt lock is skipped, so `_deletion`'s checks (fields, `by`, a run or task the record holds) never run. Its
docstring: "apply it, all of it or none of it"; the policy: "A file G6 cannot read changes nothing; G6 says which line
or entry is wrong". With a plain lock the same file is refused and nothing is applied; with a folder in the lock's
place the annotate row is written, the bad delete row is reported as "A file of the record is in use ... Ask again to
finish the deletion" (a deletion that never started), and the status is `incomplete`.
"""
import hashlib
import json

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("fu2 corrections all or none project")
TASK = sha("fu2 corrections all or none task")
BAD_DELETE_ROWS = {
    "unknown_task": {"action": "delete", "scope": "task", "id": sha("a task this record never held"), "by": "person"},
    "no_by": {"action": "delete", "scope": "task", "id": TASK},
}


def setup(*, folder_lock, bad):
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    if folder_lock:
        (record.root / (policy.RECEIPTS + policy.LOCK)).mkdir()
    target = record.events(task=TASK)[0].event_id
    (record.root / policy.CORRECTIONS).write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
        {"target": target, "action": "annotate", "note": "a note", "by": "person"},
        BAD_DELETE_ROWS[bad]]}), encoding="utf-8")
    return record


@pytest.mark.parametrize("bad", sorted(BAD_DELETE_ROWS))
def test_fu2_1_a_bad_delete_row_still_refuses_the_whole_file_when_the_receipt_lock_is_a_folder(home, bad):
    record = setup(folder_lock=True, bad=bad)
    result = lifecycle.apply_corrections(PROJECT)
    assert (result["status"], result["applied"]) == ("refused", 0), (
        f"with a folder lock the file was applied in part: {result}")
    assert record.annotations(TASK) == ()


@pytest.mark.parametrize("bad", sorted(BAD_DELETE_ROWS))
def test_fu2_1_control_with_a_plain_lock_the_same_file_is_refused_whole(home, bad):
    record = setup(folder_lock=False, bad=bad)
    result = lifecycle.apply_corrections(PROJECT)
    assert (result["status"], result["applied"]) == ("refused", 0)
    assert record.annotations(TASK) == ()
