"""Lifecycle follow-up review 3: the repair's claim that replacing a headed chain is safe to stop at any point.

A stop is a BaseException raised at one step: nothing in the product catches it, so the files are left exactly as a
process that ended there would leave them (the locks are released, as the operating system releases them).
"""
import hashlib
import os
from datetime import UTC, datetime

import pytest

from g6.harness.workflow import _store, lifecycle, policy
from g6.harness.workflow.feedback import FeedbackStore
from g6.harness.workflow.record import ProjectRecord, RecordUnreadable


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc3 stops project")
TASK = sha("lc3 stops task")


class Stop(BaseException):
    pass


def setup(with_opt=True):
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    store = FeedbackStore(PROJECT)
    if with_opt:
        store.opt("out", by="person", at="2026-11-01T00:00:00Z", via="corrections")
    store.reserve_invitation(TASK, now=datetime(2026, 11, 2, tzinfo=UTC))
    return record, store


def delete():
    return lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")


def kinds(store):
    return [e["kind"] for e in store.entries()]


def test_stop_after_the_head_moved_and_before_the_file_moved_reads_as_after(home, monkeypatch):
    record, store = setup()
    real = os.replace

    def replace(src, dst, *a, **k):
        if str(dst).endswith(policy.FEEDBACK) and str(src).endswith(policy.FEEDBACK + policy.PART):
            raise Stop
        return real(src, dst, *a, **k)
    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(Stop):
        delete()
    monkeypatch.setattr(os, "replace", real)
    assert kinds(store) == ["opt"]                          # reads as after the rewrite, not unreadable
    assert store.opted_in()[0] is False
    assert [r["reason"] for r in lifecycle.receipts(PROJECT)] == ["deletion_unfinished"]
    assert delete()["status"] == "deleted"
    assert kinds(store) == ["opt"]
    assert [r["reason"] for r in lifecycle.receipts(PROJECT)] == ["deletion_requested"]


def test_stop_before_the_head_moved_reads_as_before_and_the_retry_finishes(home, monkeypatch):
    record, store = setup()
    real = _store._replace

    def replace(path, text):
        if path.name == policy.FEEDBACK.removesuffix(policy.RUN_SUFFIX) + policy.HEAD:
            raise Stop
        return real(path, text)
    monkeypatch.setattr(_store, "_replace", replace)
    with pytest.raises(Stop):
        delete()
    monkeypatch.setattr(_store, "_replace", real)
    assert kinds(store) == ["opt", "invited"]               # as before
    assert delete()["status"] == "deleted"
    assert kinds(store) == ["opt"]


def test_stop_between_the_file_and_its_head_when_every_entry_goes_is_put_right_by_the_retry(home, monkeypatch):
    record, store = setup(with_opt=False)
    real = type(record.root).unlink

    def unlink(self, *a, **k):
        if self.name.endswith(policy.HEAD) and not (record.root / policy.FEEDBACK).exists() and "feedback" in self.name:
            raise Stop
        return real(self, *a, **k)
    monkeypatch.setattr(type(record.root), "unlink", unlink)
    with pytest.raises(Stop):
        delete()
    monkeypatch.setattr(type(record.root), "unlink", real)
    with pytest.raises(RecordUnreadable):                   # stated: unreadable until the next deletion
        store.entries()
    reply = delete()
    assert reply["status"] == "deleted", reply
    assert store.entries() == []
