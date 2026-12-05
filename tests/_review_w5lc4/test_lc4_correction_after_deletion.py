"""Review 4, finding LC4-8: a correction checked before a task deletion is written after it and re-creates the task.

`apply_corrections` checks each row against `record.events()` read at its start (lifecycle.py:971), then writes the
annotations later (lifecycle.py:986-988) under its own `corrections` lock only. A deletion takes the receipt lock,
which corrections do not take for an annotate row. `record.annotate` does not check that the target is still held,
and `Chain.open` creates the task folder and the chain. A task deletion by another G6 process between the check and
the write therefore leaves `tasks/<task>/annotations.jsonl`, whose entry names the task, the run and the deleted
entry, after a deletion that replied `deleted`. The policy: deletion removes "every entry about that run or task in the
record's other files (your corrections of it, ...)", and a correction is "added beside the entry it speaks of".
"""
import hashlib
import json
import threading

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc4 correction after deletion project")
TASK, OTHER_TASK = sha("lc4 correction after deletion task"), sha("lc4 correction after deletion other")


def naming(root, needle):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")
                  if p.is_file() and not p.name.endswith(policy.LOCK) and needle.encode() in p.read_bytes())


def setup():
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    record.start_run(OTHER_TASK, "loop_session", "origin-2", baseline_sha256=sha("b"))
    target = record.events(task=TASK)[0].event_id
    (record.root / policy.CORRECTIONS).write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
        {"target": target, "action": "annotate", "note": "a note", "by": "person"}]}), encoding="utf-8")
    return record


def test_lc4_8_a_correction_does_not_bring_back_a_task_deleted_while_it_was_applied(home, monkeypatch):
    # LEAD NOTE 2026-12-01 (ruling LC4-8: corrections now hold the receipt lock): the other process runs on its own
    # thread, started at the same point. Called inline it could only wait out the lock the corrections hold and
    # reply `incomplete`; on a thread it waits for that lock, as a second process would, then deletes after them.
    record = setup()
    real = ProjectRecord.annotate
    replies, threads = [], []

    def annotate(self, event):
        if not threads:
            threads.append(threading.Thread(target=lambda: replies.append(
                lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person"))))  # another G6 process
            threads[0].start()
            # LEAD NOTE 2026-12-01 (follow-up review 1, FU1-3): give the other process a window while the corrections
            # are still inside; without the receipt lock the deletion finishes here and the annotation re-creates it.
            threads[0].join(timeout=2.0)
        return real(self, event)
    monkeypatch.setattr(ProjectRecord, "annotate", annotate)
    result = lifecycle.apply_corrections(PROJECT)
    threads[0].join(timeout=60)
    assert not threads[0].is_alive()
    assert replies[0]["status"] == "deleted"
    left = [name for name in naming(record.root, TASK) if name != policy.CORRECTIONS]
    assert left == [], f"after a deletion that replied deleted, corrections wrote {left} ({result['status']})"


def test_lc4_8_control_a_correction_after_the_deletion_is_refused_and_writes_nothing(home):
    record = setup()
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")["status"] == "deleted"
    result = lifecycle.apply_corrections(PROJECT)
    assert result["status"] == "refused"
    assert [name for name in naming(record.root, TASK) if name != policy.CORRECTIONS] == []
