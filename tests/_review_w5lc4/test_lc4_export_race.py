"""Review 4, finding LC4-3: `export` takes no lock that deletion or expiry respects.

(a) An export that read the record before a task deletion and writes after it leaves inspection.json naming the task
    the deletion reported `deleted`. The repair's second `_drop_export` (lifecycle.py:632) runs before the export's
    write, so it cannot close this. The policy: "Deletion removes those files, every entry about that run or task in
    the record's other files ..., and the inspection file made from them."
(b) The repair made `_drop_export` remove `inspection.json.part` and `RECORD.md.part` on every call, expiry included
    (lifecycle.py:208). An expiry (run first by every g6_workflow_export and g6_workflow_correct) that falls between a
    concurrent export's write and its move removes that export's live `.part`, and the export raises
    FileNotFoundError (g6.mcp.workflow.export catches only RecordUnreadable).

Each interleaving is placed at a real point where the export holds no lock and no open file: (a) after its reads,
before its write; (b) after its `.part` is written and closed, before `os.replace`.
"""
import hashlib
import os
import threading

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc4 export race project")
TASK, OTHER_TASK = sha("lc4 export race task"), sha("lc4 export race other")


def naming(root, needle):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")
                  if p.is_file() and not p.name.endswith(policy.LOCK) and needle.encode() in p.read_bytes())


def setup():
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    record.start_run(OTHER_TASK, "loop_session", "origin-2", baseline_sha256=sha("b"))
    return record


def test_lc4_3a_an_export_that_read_before_a_deletion_does_not_outlive_it(home, monkeypatch):
    # LEAD NOTE 2026-12-01 (ruling LC4-3: export now holds the receipt lock): the other process runs on its own
    # thread, started at the same point. Called inline it could only wait out the lock the export holds and reply
    # `incomplete`; on a thread it waits for that lock, as a second process would, then deletes after the export.
    record = setup()
    real = lifecycle.write_whole
    replies, threads = [], []

    def write_whole(path, text):
        if path.name == policy.INSPECTION and not threads:
            threads.append(threading.Thread(target=lambda: replies.append(
                lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person"))))  # another G6 process
            threads[0].start()
            # LEAD NOTE 2026-12-01 (follow-up review 1, FU1-3): give the other process a window while the export is
            # still inside; without the lock it deletes here and the export writes the task after it.
            threads[0].join(timeout=2.0)
        return real(path, text)
    monkeypatch.setattr(lifecycle, "write_whole", write_whole)
    lifecycle.export(PROJECT)
    threads[0].join(timeout=60)
    assert not threads[0].is_alive()
    assert replies[0]["status"] == "deleted"
    assert naming(record.root, TASK) == [], "the deleted task is named after a deletion that replied deleted"


def test_lc4_3a_control_an_export_after_the_deletion_does_not_name_the_task(home):
    record = setup()
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")["status"] == "deleted"
    lifecycle.export(PROJECT)
    assert naming(record.root, TASK) == [] and naming(record.root, OTHER_TASK)


def test_lc4_3b_an_expiry_between_an_export_write_and_its_move_does_not_break_the_export(home, monkeypatch):
    record = setup()
    real = os.replace
    ran = []

    def replace(src, dst, *args, **kwargs):
        if str(dst).endswith(policy.INSPECTION) and str(src).endswith(policy.PART) and not ran:
            ran.append(lifecycle.expire(PROJECT))          # another G6 process's g6_workflow_export or _correct
        return real(src, dst, *args, **kwargs)
    monkeypatch.setattr(os, "replace", replace)
    try:
        path = lifecycle.export(PROJECT)
    except OSError as raised:
        pytest.fail(f"export raised {type(raised).__name__} after a concurrent expiry removed nothing past its period")
    assert ran and ran[0]["removed"] == 0
    assert path.exists() and (record.root / policy.RECORD_MD).exists()


def test_lc4_3b_control_an_expiry_before_the_export_leaves_it_whole(home):
    record = setup()
    assert lifecycle.expire(PROJECT)["removed"] == 0
    path = lifecycle.export(PROJECT)
    assert path.exists() and (record.root / policy.RECORD_MD).exists()
