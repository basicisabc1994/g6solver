"""Review 2, limit FU2-2: an export or corrections run that went on without the receipt lock is not protected if the
lock is put right while it runs.

FU1-2's safety argument is that "in that state no deletion or expiry removes anything, so there is nothing to race".
The state is read once, at the start (`_receipt_lock_unopenable`, lifecycle.py:839 and 1016). If the person puts the
lock right by hand (the policy's own remedy) while an export or corrections run is inside, a deletion started then
finds an absent lock, creates it, takes it and finishes; the lock-free export then writes an inspection naming the
task the deletion reported `deleted` (the LC4-3 race), and the lock-free corrections re-create the deleted task's
annotations (the LC4-8 race). No G6 code repairs the lock, so this needs a hand repair during a run.

The other process runs on its own thread and is joined at the interleaving point, as in the lead-corrected lc4 tests.
"""
import hashlib
import json
import threading

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("fu2 lock put right project")
TASK, OTHER_TASK = sha("fu2 lock put right task"), sha("fu2 lock put right other")


def naming(root, needle):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")
                  if p.is_file() and not p.name.endswith(policy.LOCK) and needle.encode() in p.read_bytes())


def setup(*, corrections=False):
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    record.start_run(OTHER_TASK, "loop_session", "origin-2", baseline_sha256=sha("b"))
    (record.root / (policy.RECEIPTS + policy.LOCK)).mkdir()          # the lock path is a folder
    if corrections:
        target = record.events(task=TASK)[0].event_id
        (record.root / policy.CORRECTIONS).write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA,
            "corrections": [{"target": target, "action": "annotate", "note": "a note", "by": "person"}]}),
            encoding="utf-8")
    return record


def other_process_deletes(record, replies, *, put_right):
    if put_right:
        (record.root / (policy.RECEIPTS + policy.LOCK)).rmdir()       # the person puts the lock right by hand
    thread = threading.Thread(target=lambda: replies.append(
        lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")))
    thread.start()
    thread.join(timeout=30)
    assert not thread.is_alive()


def run_export(monkeypatch, *, put_right):
    record = setup()
    real = lifecycle.write_whole
    replies = []

    def write_whole(path, text):
        if path.name == policy.INSPECTION and not replies:
            other_process_deletes(record, replies, put_right=put_right)
        return real(path, text)
    monkeypatch.setattr(lifecycle, "write_whole", write_whole)
    lifecycle.export(PROJECT)
    return record, replies[0]


def run_corrections(monkeypatch, *, put_right):
    record = setup(corrections=True)
    real = ProjectRecord.annotate
    replies = []

    def annotate(self, event):
        if not replies:
            other_process_deletes(record, replies, put_right=put_right)
        return real(self, event)
    monkeypatch.setattr(ProjectRecord, "annotate", annotate)
    result = lifecycle.apply_corrections(PROJECT)
    return record, replies[0], result


def _policy_text():
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "docs/product_global_specs/workflow_storage_policy.md"
    return " ".join(path.read_text(encoding="utf-8").split())


# FU4-1 (2026-12-01): the window sentence now names expiry
LIMIT_FU2_2 = ("If that lock file is put right while such an export or corrections run is going on, a deletion or expiry "
               "started then can finish first, and that export or correction can still show or re-create what it removed; "
               "an expiry started then can also make that export fail; asking again works.")


def test_fu2_2a_a_lock_free_export_can_outlive_a_deletion_made_after_the_lock_was_put_right_as_the_limit_states(
        home, monkeypatch):
    # LEAD NOTE 2026-12-01 (ruling FU2-2, stated limit): a hand repair of the lock during a lock-free export lets a
    # deletion finish first, and the export can still name what it removed; the policy says so.
    record, reply = run_export(monkeypatch, put_right=True)
    assert reply["status"] == "deleted", reply
    assert naming(record.root, TASK) != []
    assert LIMIT_FU2_2 in _policy_text()


def test_fu2_2a_control_without_the_repair_the_deletion_removes_nothing(home, monkeypatch):
    record, reply = run_export(monkeypatch, put_right=False)
    assert (reply["status"], reply["removed"]) == ("incomplete", 0)
    assert (record.root / "tasks" / TASK).is_dir()


def test_fu2_2b_lock_free_corrections_can_bring_back_a_task_deleted_after_the_lock_was_put_right_as_the_limit_states(
        home, monkeypatch):
    # LEAD NOTE 2026-12-01 (ruling FU2-2, stated limit): as 2a, for corrections, which can re-create what it removed.
    record, reply, result = run_corrections(monkeypatch, put_right=True)
    assert reply["status"] == "deleted", reply
    left = [name for name in naming(record.root, TASK) if name != policy.CORRECTIONS]
    assert left != [], result
    assert LIMIT_FU2_2 in _policy_text()


def test_fu2_2b_control_without_the_repair_the_deletion_removes_nothing(home, monkeypatch):
    record, reply, result = run_corrections(monkeypatch, put_right=False)
    assert (reply["status"], reply["removed"]) == ("incomplete", 0)
    assert result["status"] == "applied" and (record.root / "tasks" / TASK).is_dir()
