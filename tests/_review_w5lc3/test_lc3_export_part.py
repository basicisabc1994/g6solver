"""Lifecycle follow-up review 3: an inspection that stopped between its write and its move leaves a `.part`.

The policy: "Beside a file G6 may keep ... for a moment while writing, a .part. Each is removed with the file it
stands beside", and deletion removes "the inspection file made from them". The stop is a BaseException raised at the
move, which nothing in the product catches: the files are left as a process that ended there leaves them.
"""
import hashlib
import os
from datetime import UTC, datetime, timedelta

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc3 export part project")
TASK, OTHER_TASK = sha("lc3 export part task"), sha("lc3 export part other")


class Stop(BaseException):
    pass


def naming(root, needle):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")
                  if p.is_file() and not p.name.endswith(policy.LOCK) and needle.encode() in p.read_bytes())


def setup():
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    record.start_run(OTHER_TASK, "loop_session", "origin-2", baseline_sha256=sha("b"))
    return record


def test_r3_7_a_stopped_inspection_part_does_not_outlive_the_deletion_of_its_task(home, monkeypatch):
    record = setup()
    real = os.replace

    def replace(src, dst, *a, **k):
        if str(dst).endswith(policy.INSPECTION):
            raise Stop
        return real(src, dst, *a, **k)
    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(Stop):
        lifecycle.export(PROJECT)
    monkeypatch.setattr(os, "replace", real)
    assert naming(record.root, TASK)                    # the stopped inspection names the task
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")["status"] == "deleted"
    lifecycle.expire(PROJECT, now=datetime.now(UTC) + timedelta(days=400))
    assert naming(record.root, TASK) == [], "the task's id is still held after its deletion and a later expiry"


def test_r3_7_control_a_finished_inspection_goes_with_the_deletion(home):
    record = setup()
    lifecycle.export(PROJECT)
    assert naming(record.root, TASK)
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")["status"] == "deleted"
    assert naming(record.root, TASK) == []
