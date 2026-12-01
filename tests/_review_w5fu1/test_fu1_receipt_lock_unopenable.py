"""Review of follow-up 1, finding FU1-2: a receipt lock file that cannot be opened now stops look and correct too.

The policy covers this state for deletion and expiry only: "If the receipt lock file cannot be opened at all, neither a
deletion nor an expiry removes anything. Cost: the record stays as it is until that lock file is put right by hand."
LC4-3 and LC4-8 put ``export`` and ``apply_corrections`` under the same lock (lifecycle.py:821, 1008, 1011), so in that
state the person can no longer look at the record or correct it either, with no other process present; at 4d94b6e9
both worked. The MCP reply then says "A file of the export is open elsewhere ... Ask again after the file is closed",
which asking again never satisfies. Neither specification says export or corrections stop.

The unopenable lock is made with a folder in the lock file's place (no ACL change).
"""
import hashlib
import json

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("fu1 receipt lock unopenable project")
TASK = sha("fu1 receipt lock unopenable task")


def setup(*, damaged):
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    if damaged:
        (record.root / (policy.RECEIPTS + policy.LOCK)).mkdir()
    return record


def write_corrections(record):
    target = record.events(task=TASK)[0].event_id
    (record.root / policy.CORRECTIONS).write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
        {"target": target, "action": "annotate", "note": "a note", "by": "person"}]}), encoding="utf-8")


def test_fu1_2a_export_still_writes_the_inspection_when_the_receipt_lock_cannot_be_opened(home):
    setup(damaged=True)  # LEAD NOTE 2026-12-01: unused name dropped (ruff F841); the setup is unchanged.
    try:
        path = lifecycle.export(PROJECT)
    except OSError as raised:
        raise AssertionError(f"export raised {type(raised).__name__} with no other process present") from None
    assert path.exists()


def test_fu1_2b_corrections_still_apply_when_the_receipt_lock_cannot_be_opened(home):
    record = setup(damaged=True)
    write_corrections(record)
    try:
        result = lifecycle.apply_corrections(PROJECT)
    except OSError as raised:
        raise AssertionError(f"apply_corrections raised {type(raised).__name__} with no other process present") from None
    assert result["status"] == "applied", result


def test_fu1_2_control_export_and_corrections_with_a_plain_receipt_lock(home):
    record = setup(damaged=False)
    assert lifecycle.export(PROJECT).exists()
    write_corrections(record)
    assert lifecycle.apply_corrections(PROJECT)["status"] == "applied"


def test_fu1_2_control_deletion_with_the_unopenable_lock_removes_nothing_as_the_policy_says(home):
    record = setup(damaged=True)
    reply = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")
    assert reply["status"] == "incomplete" and reply["removed"] == 0
    assert (record.root / "tasks" / TASK).is_dir()
