"""Candidate C4: a queued review must keep its task's own state attribution.

Frame._events() really spans all tasks of a host session. Model the later prompt
binding another task before a job carrying the earlier task's frame starts.
"""
from types import SimpleNamespace

from g6.harness import patch_review, session_frame as sf
from g6.mcp import review_reply


def exercise(monkeypatch, *, later_task):
    task_a, task_b = "a" * 64, "b" * 64
    checkpoint_a, checkpoint_b = "c" * 64, "d" * 64
    events = [SimpleNamespace(kind="state_bound", task=task_a,
                             data={"seq": 3, "checkpoint_sha256": checkpoint_a})]
    if later_task:
        events.append(SimpleNamespace(kind="state_bound", task=task_b,
                                      data={"seq": 7, "checkpoint_sha256": checkpoint_b}))
    opened = []

    class Scope:
        def __enter__(self, **kwargs):
            assert kwargs == {"readings_only": True}
        def __exit__(self, *args):
            return False

    def open_review(trigger, checkpoint):
        opened.append((trigger, checkpoint))
        return Scope()

    frame = SimpleNamespace(_events=lambda: events, boundary=SimpleNamespace(task=task_a), open_review=open_review)
    monkeypatch.setattr(patch_review, "review_patch", lambda *a, **kw: {"ok": True})
    with sf.use(frame):
        assert review_reply.review("synthetic") == {"ok": True}
    return opened, checkpoint_a


def test_queued_review_does_not_attribute_other_tasks_checkpoint(monkeypatch):
    opened, own = exercise(monkeypatch, later_task=True)
    assert opened == [("mcp", own)]


def test_control_single_task_uses_its_own_checkpoint(monkeypatch):
    opened, own = exercise(monkeypatch, later_task=False)
    assert opened == [("mcp", own)]
