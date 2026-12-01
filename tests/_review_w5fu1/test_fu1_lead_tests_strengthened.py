"""Review of follow-up 1, finding FU1-3: three of the four lead-corrected interleaving tests no longer check anything.

LC4-3a, LC4-4 and LC4-8 (tests/_review_w5lc4) now start "the other process" on a thread and go straight on. With no
lock, the outer call wins that race (it is already running), so the other process acts after the window the test was
written to hit, and the test passes at 4d94b6e9 (observed: 6 of 6 runs each). These are the same three tests with one
line added: the outer call waits up to 2 s for the other process right after starting it. With the new lock the other
process is blocked for those 2 s and then runs after the outer call, as the LEAD NOTEs intend; without it, it acts
inside the window. Run here they must pass at 17923198 and fail at 4d94b6e9 (and on a mutant dropping the lock).
"""
import hashlib
import json
import threading
from datetime import UTC, datetime, timedelta

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.decisions import Decisions
from g6.harness.workflow.record import ProjectRecord, format_time

GAP = 2.0


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def naming(root, needle):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")
                  if p.is_file() and not p.name.endswith(policy.LOCK) and needle.encode() in p.read_bytes())


def test_fu1_3_lc4_3a_waits_for_the_other_process_inside_the_window(home, monkeypatch):
    project, task, other = sha("fu1 3a project"), sha("fu1 3a task"), sha("fu1 3a other")
    record = ProjectRecord(project)
    record.start_run(task, "loop_session", "origin", baseline_sha256=sha("b"))
    record.start_run(other, "loop_session", "origin-2", baseline_sha256=sha("b"))
    real = lifecycle.write_whole
    replies, threads = [], []

    def write_whole(path, text):
        if path.name == policy.INSPECTION and not threads:
            threads.append(threading.Thread(target=lambda: replies.append(
                lifecycle.delete(project, scope="task", ident=task, by="person"))))
            threads[0].start()
            threads[0].join(timeout=GAP)                              # the added line
        return real(path, text)
    monkeypatch.setattr(lifecycle, "write_whole", write_whole)
    lifecycle.export(project)
    threads[0].join(timeout=60)
    assert replies[0]["status"] == "deleted"
    assert naming(record.root, task) == [], "the deleted task is named after a deletion that replied deleted"


def test_fu1_3_lc4_4_waits_for_the_other_process_inside_the_window(home, monkeypatch):
    project, task = sha("fu1 4 project"), sha("fu1 4 task")
    old, fresh = sha("fu1 old suggestion"), sha("fu1 fresh suggestion")
    record = ProjectRecord(project)
    record.start_run(task, "loop_session", "origin", baseline_sha256=sha("b"))
    Decisions(project).record(old, "dismissed", task=task, scope="project", by="person",
                              at=format_time(datetime.now(UTC) - timedelta(days=400)))
    real = lifecycle._remove
    done = []

    def dismiss_fresh():
        Decisions(project).record(fresh, "dismissed", task=task, scope="project", by="person",
                                  at=format_time(datetime.now(UTC)))

    def remove(paths):
        paths = list(paths)
        if not done and any(p == record.root / policy.DECISIONS for p in paths):
            done.append(threading.Thread(target=dismiss_fresh))
            done[0].start()
            done[0].join(timeout=GAP)                                 # the added line
        return real(paths)
    monkeypatch.setattr(lifecycle, "_remove", remove)
    lifecycle.expire(project)
    done[0].join(timeout=60)
    held = [body["intervention"] for body in Decisions(project).held(task=task)]
    assert fresh in held, f"the fresh dismissal is gone after expiry; held: {held}"


def test_fu1_3_lc4_8_waits_for_the_other_process_inside_the_window(home, monkeypatch):
    project, task, other = sha("fu1 8 project"), sha("fu1 8 task"), sha("fu1 8 other")
    record = ProjectRecord(project)
    record.start_run(task, "loop_session", "origin", baseline_sha256=sha("b"))
    record.start_run(other, "loop_session", "origin-2", baseline_sha256=sha("b"))
    target = record.events(task=task)[0].event_id
    (record.root / policy.CORRECTIONS).write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
        {"target": target, "action": "annotate", "note": "a note", "by": "person"}]}), encoding="utf-8")
    real = ProjectRecord.annotate
    replies, threads = [], []

    def annotate(self, event):
        if not threads:
            threads.append(threading.Thread(target=lambda: replies.append(
                lifecycle.delete(project, scope="task", ident=task, by="person"))))
            threads[0].start()
            threads[0].join(timeout=GAP)                              # the added line
        return real(self, event)
    monkeypatch.setattr(ProjectRecord, "annotate", annotate)
    result = lifecycle.apply_corrections(project)
    threads[0].join(timeout=60)
    assert replies[0]["status"] == "deleted"
    left = [name for name in naming(record.root, task) if name != policy.CORRECTIONS]
    assert left == [], f"after a deletion that replied deleted, corrections wrote {left} ({result['status']})"
