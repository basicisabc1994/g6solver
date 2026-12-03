"""Review 4: checks of the two new Limit sentences beyond what the lead-noted R3-3 and R3-4 tests assert (each passes).

R3-3: "... so the deferral lasts until that run is read again, deleted, or the project is deleted." The lead-noted test
checks the deferral and the text; this checks the "deleted" end of it.
R3-4: "... emptying a chain keeps its `.lock`, so each such lock stays as an empty file." Session pairs are not chains:
this records what stays in `sessions/` when a task deletion removes a pair (two lock files named by the session id),
which the storage policy no longer states since its sentence "A lock that another writer might be waiting on stays
until project deletion" was changed (the typed contract still says "Session lock files may remain until project
deletion").
"""
import hashlib
import os

from g6.harness.workflow import lifecycle, policy, typed_schema, typed_writer
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.session_store import session_path


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc4 limits project")
TASK, OTHER_TASK = sha("lc4 limits task"), sha("lc4 limits other")
SESSION = "b" * 64
LONG_AGO = 1577836800.0
COMMON = ("w_version", "session_id", "seq", "phase", "invocation_id", "elapsed_ms")


def sample(kind):
    def value(spec):
        return {"H": "a" * 64, "U": 1, "N": 0.5, "P": 0.5, "B": False, "H[]": ["a" * 64]}.get(
            spec, spec[2:-1].split(",")[0])
    return {key: value(spec) for key, spec in typed_schema.REGISTRY[kind].items()
            if key not in COMMON and not spec.endswith("?")}


def send(record, task, run, **kwargs):
    return typed_writer.append_typed(record, task, run, "hook_observed", session_id=SESSION, phase="unknown",
                                     data=sample("hook_observed"), **kwargs)


def test_lc4_r3_3_the_deferral_ends_when_the_unreadable_run_is_deleted(home):
    record = ProjectRecord(PROJECT)
    old = record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"), at="2020-01-01T00:00:00Z")
    assert send(record, TASK, old, at="2020-01-02T00:00:00Z").status == "written"
    index = session_path(record, SESSION)
    usage = index.with_name(SESSION + policy.SESSION_ACCOUNTING)
    for path in (index, usage):
        os.utime(path, (LONG_AGO, LONG_AGO))
    young = record.start_run(OTHER_TASK, "loop_session", "origin-b", baseline_sha256=sha("b"))
    record.run_chain(OTHER_TASK, young).path.write_bytes(b"{damaged\n")
    lifecycle.expire(PROJECT)
    assert index.exists()                                   # deferred while the young run cannot be read
    assert lifecycle.delete(PROJECT, scope="run", ident=young, by="person")["status"] == "deleted"
    lifecycle.expire(PROJECT)
    assert not index.exists() and not usage.exists()


def test_lc4_r3_4_what_a_task_deletion_leaves_in_sessions_when_it_removes_a_pair(home):
    record = ProjectRecord(PROJECT)
    run = record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    assert send(record, TASK, run).status == "written"
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")["status"] == "deleted"
    left = sorted(p.name for p in (record.root / policy.SESSIONS).iterdir())
    assert left == sorted([SESSION + policy.SESSION_SUFFIX + policy.LOCK, SESSION + policy.SESSION_WRITER + policy.LOCK])
    assert all((record.root / policy.SESSIONS / name).stat().st_size == 0 for name in left)
