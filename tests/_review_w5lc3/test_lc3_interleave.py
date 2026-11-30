"""Lifecycle follow-up review 3: an inspection written by another server while a task deletion is under way.

``export`` takes no lock a deletion takes. The interleaving is made exact by running the export at the deletion's
step that follows its own drop of the inspection (the strip of bound entries), as a second server would.
"""
import hashlib
import json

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
    record = setup()
    real = lifecycle._strip

    def strip(*args):
        lifecycle.export(PROJECT)                   # another server's g6_workflow_export, after the drop
        return real(*args)
    monkeypatch.setattr(lifecycle, "_strip", strip)
    reply = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")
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
