"""Lifecycle follow-up review 1 (at c0e8ed2c), fourth file: smaller claims (codes, expiry, a needless rewrite)."""
import json
import os
from datetime import UTC, datetime, timedelta

import pytest

from g6.core.cloud_consent import sha256
from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import RecordUnreadable   # lead, ruling RL-E (see the note in L-16's test)
from g6.harness.workflow.session_store import reserve_sequence

from tests._review_w5lc1.lc1kit import (OTHER_TASK, PROJECT, SESSION, TASK, index_path, new_record, read, send, start,
                                        usage_path)


def _delete(scope="task", ident=TASK, **kwargs):
    return lifecycle.delete(PROJECT, scope=scope, ident=ident, by="reviewer", **kwargs)


# -- L-14: a run lock that cannot be opened at all (not busy) is now reported as "lock_failed" -------------------------
def test_l14_a_run_lock_that_cannot_be_opened_is_damage_not_a_busy_lock(home):
    record = new_record()
    run = start(record)
    assert send(record, run).status == "written"
    lock = record.run_chain(TASK, run).path
    lock = lock.with_name(lock.name + policy.LOCK)
    lock.unlink()
    lock.mkdir()                                    # nothing can ever take this lock: waiting and retrying cannot help
    result = send(record, run)
    assert result.missing == ("record_unreadable",), result.missing     # D-4: "a real damage keeps record_unreadable"


# -- L-15: a run deletion rewrites a session index it does not change, and so can fail on it ---------------------------
@pytest.mark.skipif(os.name != "nt", reason="a file open elsewhere refuses a rename only on Windows")
def test_l15_a_run_deletion_does_not_fail_on_an_index_it_has_nothing_to_change_in(home):
    record = new_record()
    run, other = start(record), start(record, "origin-b", task=OTHER_TASK)
    assert send(record, run).status == "written"
    assert send(record, other, task=OTHER_TASK).status == "written"         # the index's current task is OTHER_TASK
    before = index_path(record).read_bytes()
    with open(index_path(record), "rb"):                                    # a scanner or a backup is reading the index
        reply = _delete(scope="run", ident=run)
    left = sorted(p.name[64:] for p in (record.root / policy.SESSIONS).iterdir() if p.name.endswith(policy.PART))
    assert index_path(record).read_bytes() == before                        # nothing in it names the run
    assert reply["status"] == "deleted" and left == [], (reply, left, read(usage_path(record))["runs"])


# -- L-16: a receipt line whose count is not a number stops the deletion of that scope with a TypeError ----------------
def test_l16_a_receipt_line_with_a_count_that_is_not_a_number_does_not_stop_a_deletion(home):
    record = new_record()
    start(record)
    row = dict(zip(policy.RECEIPT_FIELDS, (policy.POLICY_VERSION, "task", sha256(TASK), "1", "2026-01-01T00:00:00Z",
                                           "deletion_unfinished"), strict=True))
    (record.root / policy.RECEIPTS).write_text(json.dumps(row) + "\n", encoding="utf-8")
    # LEAD NOTE 2026-11-30 (ruling RL-E): the reviewer first asserted that G6 reads this line as a receipt, which
    # is what let its text count reach the sum. The ruling makes `receipts()` refuse a count that is not an integer,
    # so the deletion drops that line, as it does any line it cannot trust. The deletion's result is unchanged.
    # LEAD NOTE 2026-11-30 (review 2, ruling LD-2): only `deletion_unfinished` lines are summed since RL-E, so the
    # fixture's reason is now that literal (with the other one this test no longer reached the sum), and the
    # receipts left behind are asserted below.
    with pytest.raises(RecordUnreadable):
        lifecycle.receipts(PROJECT)
    try:
        reply = _delete()
    except Exception as raised:                     # noqa: BLE001
        pytest.fail(f"the deletion raised {type(raised).__name__}; the task is still there: {TASK in record.tasks()}")
    assert reply["status"] == "deleted"
    assert [r["reason"] for r in lifecycle.receipts(PROJECT)] == ["deletion_requested"]


# -- L-17: expiry no longer removes an expired pair when the accounting or a stale part beside a good index is damaged --
@pytest.mark.parametrize("how", ["damaged_usage", "undecodable_usage_part", "undecodable_index_part"])
def test_l17_an_expired_index_goes_at_expiry_whatever_state_its_accounting_is_in(home, how):
    record = new_record()
    start(record)
    reserve_sequence(record, SESSION, TASK)         # a session with one reservation and no event: an index and accounting
    index, usage = index_path(record), usage_path(record)
    path, body = {"damaged_usage": (usage, b"{not json"),
                  "undecodable_usage_part": (usage.with_name(usage.name + policy.PART), b"\xff\xfe"),
                  "undecodable_index_part": (index.with_name(index.name + policy.PART), b"\xff\xfe")}[how]
    path.write_bytes(body)
    long_ago = (datetime.now(UTC) - timedelta(days=1)).timestamp()
    for one in (index, usage, path):
        os.utime(one, (long_ago, long_ago))
    lifecycle.expire(PROJECT, now=datetime.now(UTC) + timedelta(days=400))
    left = sorted(p.name[64:] for p in (record.root / policy.SESSIONS).iterdir() if not p.name.endswith(policy.LOCK))
    assert left == [], f"400 days on, expiry kept: {left}"
