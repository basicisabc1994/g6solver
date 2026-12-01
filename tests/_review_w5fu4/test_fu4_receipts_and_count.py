"""Review 4 (the last) of the W5 lifecycle follow-up: the receipt sentences the follow-up added, word for word.

Policy line 176: "The retry completes the line with its earlier count plus any export files removed."
Policy lines 174-175: "An export written no later than that unfinished line ... is dropped."
Policy lines 194-195: "If receipts.jsonl cannot be read because of a file error, deletion is incomplete before removal
and expiry skips receipt retention; the earlier receipts are kept."
Policy lines 167-168: "A completed line is never rewritten or merged into by a later deletion".
"""
import hashlib
import os
from datetime import UTC, datetime, timedelta

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("fu4 receipts project")
TASK = sha("fu4 receipts task")
OTHER = sha("fu4 receipts other task")
T1 = (datetime.now(UTC) - timedelta(hours=1)).replace(microsecond=0)


def unfinished_task_deletion(monkeypatch):
    """A task deletion that removed everything but could not write its final receipt: its line stays unfinished."""
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    record.start_run(OTHER, "loop_session", "origin-2", baseline_sha256=sha("b"))
    real = lifecycle._receipt

    def receipt(record, scope, ident, removed, now, reason):
        if reason == "deletion_requested":
            raise OSError("final receipt write fails")
        return real(record, scope, ident, removed, now, reason)
    monkeypatch.setattr(lifecycle, "_receipt", receipt)
    first = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person", now=T1)
    monkeypatch.setattr(lifecycle, "_receipt", real)
    assert first["status"] == "incomplete" and first["removed"] > 0, first
    assert not (record.root / "tasks" / TASK).exists()
    line = [r for r in lifecycle.receipts(PROJECT) if r["reason"] == "deletion_unfinished"]
    assert len(line) == 1 and line[0]["at"] == lifecycle._stamp(T1)
    return record, line[0]["removed"]


@pytest.mark.parametrize("offset,kept", [(-1, False), (0, False), (1, True)], ids=["earlier", "same_second", "later"])
def test_fu4_sound_a_line_only_retry_counts_the_export_files_it_removes_and_drops_one_no_later_than_its_line(
        home, monkeypatch, offset, kept):
    record, earlier = unfinished_task_deletion(monkeypatch)
    lifecycle.export(PROJECT, now=T1 + timedelta(seconds=offset))      # lists only OTHER: it never names TASK
    assert (record.root / policy.INSPECTION).exists() and (record.root / policy.RECORD_MD).exists()
    retry = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")
    assert retry["status"] == "deleted", retry
    assert (record.root / policy.INSPECTION).exists() is kept
    assert retry["receipt"]["removed"] == earlier + (0 if kept else 2), (retry, earlier)


# -- FU4-3: a receipts.jsonl that is not a plain file is replaced, and its earlier receipts go ---------------------
def a_completed_deletion():
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    record.start_run(OTHER, "loop_session", "origin-2", baseline_sha256=sha("b"))
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")["status"] == "deleted"
    path = record.root / policy.RECEIPTS
    before = path.read_bytes()
    assert b"deletion_requested" in before
    return record, path, before


@pytest.mark.parametrize("operation", ["expiry", "later_deletion"])
def test_fu4_3_a_second_name_for_receipts_jsonl_does_not_lose_the_earlier_receipts(home, tmp_path, operation):
    _record, path, before = a_completed_deletion()
    os.link(path, tmp_path / "backup-receipts.jsonl")                 # e.g. a hard-link backup of the G6 home
    if operation == "expiry":
        assert lifecycle.expire(PROJECT) == {"status": "nothing", "removed": 0}
    else:
        # LEAD NOTE 2026-12-01 (ruling FU4-3): a receipts.jsonl that is not a plain file fails closed, so the deletion
        # replies `incomplete`; the finding's point (earlier receipts are not lost) is still asserted below.
        assert lifecycle.delete(PROJECT, scope="task", ident=OTHER, by="person")["status"] == "incomplete"
    after = path.read_bytes()
    assert after.startswith(before), (
        f"after {operation}, receipts.jsonl no longer holds the completed deletion's line: {after!r}")


@pytest.mark.parametrize("operation", ["expiry", "later_deletion"])
def test_fu4_3_control_a_plain_receipts_jsonl_keeps_the_earlier_receipts(home, operation):
    _record, path, before = a_completed_deletion()
    if operation == "expiry":
        assert lifecycle.expire(PROJECT) == {"status": "nothing", "removed": 0}
    else:
        assert lifecycle.delete(PROJECT, scope="task", ident=OTHER, by="person")["status"] == "deleted"
    assert path.read_bytes().startswith(before)
