"""Lifecycle follow-up review 3: an inspection written by another server while a task deletion is under way.

``export`` takes no lock a deletion takes. The interleaving is made exact by running the export at the deletion's
step that follows its own drop of the inspection (the strip of bound entries), as a second server would.
"""
import hashlib
import json
import threading

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc3 interleave project")
TASK, OTHER_TASK = sha("lc3 interleave task"), sha("lc3 interleave other")


def setup():
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    record.start_run(OTHER_TASK, "loop_session", "origin-2", baseline_sha256=sha("b"))
    return record


def test_r3_6_an_inspection_written_during_a_task_deletion_does_not_outlive_a_deleted_reply(home, monkeypatch):
    # LEAD NOTE 2026-12-01 (ruling LC4-3 of the follow-up: export now takes the receipt lock a deletion holds): the
    # other server runs on its own thread, started at the same point. Called inline it could only wait out the lock
    # the deletion holds; on a thread it waits for it, as a second server would, then exports after the deletion.
    record = setup()
    real = lifecycle._strip
    threads = []

    def strip(*args):
        if not threads:
            threads.append(threading.Thread(target=lambda: lifecycle.export(PROJECT)))  # another server's export
            threads[0].start()
        return real(*args)
    monkeypatch.setattr(lifecycle, "_strip", strip)
    reply = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")
    threads[0].join(timeout=60)
    assert not threads[0].is_alive()
    assert reply["status"] == "deleted"
    inspection = record.root / policy.INSPECTION
    shown = [t["task"] for t in json.loads(inspection.read_text())["tasks"]] if inspection.exists() else []
    readable = (record.root / policy.RECORD_MD)
    assert TASK not in shown, f"after 'deleted', inspection.json still lists the task; RECORD.md: {readable.exists()}"


def test_r3_6_control_an_inspection_written_before_the_deletion_is_dropped(home):
    record = setup()
    lifecycle.export(PROJECT)
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")["status"] == "deleted"
    assert not (record.root / policy.INSPECTION).exists() and not (record.root / policy.RECORD_MD).exists()
