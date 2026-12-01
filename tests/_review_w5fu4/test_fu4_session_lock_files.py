"""Review 4: policy line 47 at 04538666, "A task deletion can also leave the session's empty lock files." Observed:
which operations leave a session's two lock files (its writer gate's and its index's) once the pair is gone."""
import hashlib
import json

import pytest

from g6.harness.workflow import lifecycle, policy, typed_schema, typed_writer
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.session_store import session_path


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("fu4 session locks project")
TASK = sha("fu4 session locks task")
SESSION = "e" * 64
COMMON = ("w_version", "session_id", "seq", "phase", "invocation_id", "elapsed_ms")


def sample(kind):
    def value(spec):
        return {"H": "a" * 64, "U": 1, "N": 0.5, "P": 0.5, "B": False, "H[]": ["a" * 64]}.get(
            spec, spec[2:-1].split(",")[0])
    return {key: value(spec) for key, spec in typed_schema.REGISTRY[kind].items()
            if key not in COMMON and not spec.endswith("?")}


def a_session_naming_one_run():
    record = ProjectRecord(PROJECT)
    run = record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    assert typed_writer.append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                                     data=sample("hook_observed")).status == "written"
    index = session_path(record, SESSION)
    assert json.loads(index.read_text())["current_task"] == TASK
    return record, run, index


def left(index):
    return sorted(p.name for p in index.parent.iterdir())


@pytest.mark.parametrize("scope", ["task", "run"])
def test_fu4_obs_task_and_run_deletion_both_leave_the_sessions_empty_lock_files(home, scope):
    _record, run, index = a_session_naming_one_run()
    reply = lifecycle.delete(PROJECT, scope=scope, ident=TASK if scope == "task" else run, by="person")
    assert reply["status"] == "deleted", reply
    remaining = left(index)
    assert remaining and all(name.endswith(policy.LOCK) for name in remaining), remaining
    assert all((index.parent / name).stat().st_size == 0 for name in remaining)
