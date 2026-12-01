"""Review 4, finding LC4-9: a line-only retry replies `deleted` while the inspection still names the task.

The repair's rule (policy: "A retry admitted only by its line removes nothing, keeps any export") meets the policy's
"Deletion removes ... the inspection file made from them". Reachable path: a task deletion writes its
deletion_unfinished line and the G6 process ends before the export is dropped (the window between lifecycle.py:620
and :625); the task's runs then expire (g6_workflow_correct runs expiry first, and keeps an inspection younger than
30 days); the person asks again. Nothing holds the task any more, so the retry is line-only and keeps the
inspection made before the deletion, which lists the task.
"""
import hashlib

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc4 line-only export project")
TASK, OTHER_TASK = sha("lc4 line-only export task"), sha("lc4 line-only export other")


class Stop(BaseException):
    """The G6 process ends here."""


def naming(root, needle):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")
                  if p.is_file() and not p.name.endswith(policy.LOCK) and needle.encode() in p.read_bytes())


def stopped_deletion_then_expiry(monkeypatch, *, expire_between):
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"), at="2020-01-01T00:00:00Z")
    record.start_run(OTHER_TASK, "loop_session", "origin-2", baseline_sha256=sha("b"))
    lifecycle.export(PROJECT)
    assert policy.INSPECTION in naming(record.root, TASK)
    real = lifecycle._drop_export

    def stop(*args, **kwargs):
        raise Stop
    monkeypatch.setattr(lifecycle, "_drop_export", stop)
    try:
        lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")
    except Stop:
        pass
    monkeypatch.setattr(lifecycle, "_drop_export", real)
    assert [r["reason"] for r in lifecycle.receipts(PROJECT)] == ["deletion_unfinished"]
    if expire_between:
        lifecycle.expire(PROJECT)
        assert TASK not in record.tasks()
    return record


def test_lc4_9_a_line_only_retry_does_not_reply_deleted_while_the_inspection_names_the_task(home, monkeypatch):
    record = stopped_deletion_then_expiry(monkeypatch, expire_between=True)
    reply = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")
    assert reply["status"] == "deleted"
    assert naming(record.root, TASK) == [], "the task is still named after the deletion replied deleted"


def test_lc4_9_control_without_the_expiry_the_retry_removes_the_inspection(home, monkeypatch):
    record = stopped_deletion_then_expiry(monkeypatch, expire_between=False)
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")["status"] == "deleted"
    assert naming(record.root, TASK) == []
