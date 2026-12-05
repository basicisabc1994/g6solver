"""Review 2, checks of how the line-only `_drop_export` (lifecycle.py:222-230) reads an export (these pass at
92c52963; they are evidence for "checked and found sound", plus one observation).

Real files under a temporary home. Kept means `_drop_export` returned 0 and both inspection files are still there.
"""
import hashlib
import json
from datetime import UTC, datetime

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("fu2 drop export reading project")
TASK, RUN = sha("fu2 drop export reading task"), "a" * 32
LINE = datetime(2026, 11, 1, 9, 0, 0, tzinfo=UTC)
LATER = "2026-11-02T09:00:00Z"


def kept(body, *, scope, ident, raw=None):
    record = ProjectRecord(PROJECT)
    record.root.mkdir(parents=True, exist_ok=True)
    (record.root / policy.INSPECTION).write_text(raw if raw is not None else json.dumps(body), encoding="utf-8")
    (record.root / policy.RECORD_MD).write_text("summary", encoding="utf-8")
    removed = lifecycle._drop_export(record, written_before=LINE, scope=scope, ident=ident)
    both = (record.root / policy.INSPECTION).exists() and (record.root / policy.RECORD_MD).exists()
    assert (removed == 0) is both
    return both


@pytest.mark.parametrize("name,body,scope,ident", [
    ("tasks is a dict keyed by the id", {"written_at": LATER, "tasks": {TASK: {}}}, "task", TASK),
    ("a task entry is a string", {"written_at": LATER, "tasks": [TASK]}, "task", TASK),
    ("a task entry has no task field", {"written_at": LATER, "tasks": [{"id": TASK}]}, "task", TASK),
    ("run scope, a task entry has no runs", {"written_at": LATER, "tasks": [{"task": TASK}]}, "run", RUN),
    ("written_at is a number", {"written_at": 20261102, "tasks": []}, "task", TASK),
    ("the body is a list", [{"written_at": LATER, "tasks": []}], "task", TASK),
    ("names the task", {"written_at": LATER, "tasks": [{"task": TASK, "runs": []}]}, "task", TASK),
    ("names the run under another task", {"written_at": LATER, "tasks": [{"task": "b" * 64, "runs": [{"run": RUN}]}]},
     "run", RUN),
])
def test_fu2_drop_export_drops_what_it_cannot_read_as_not_naming_the_scope(home, name, body, scope, ident):
    assert not kept(body, scope=scope, ident=ident), name


def test_fu2_drop_export_drops_a_file_too_deep_to_decode(home):
    assert not kept(None, scope="task", ident=TASK, raw="[" * 100_000 + "]" * 100_000)


def test_fu2_drop_export_keeps_a_later_export_that_does_not_name_the_scope(home):
    assert kept({"written_at": LATER, "tasks": [{"task": "b" * 64, "runs": [{"run": "c" * 32}]}]},
                scope="run", ident=RUN)


def test_fu2_obs_drop_export_keeps_a_later_file_of_another_schema_that_lists_the_id_elsewhere(home):
    # Observation: the rule reads only tasks[].task / tasks[].runs[].run and never `schema`; G6's own export lists a
    # task's or run's id nowhere else, so only a hand-made file reaches this.
    assert kept({"schema": "not.workflow.inspection", "written_at": LATER, "tasks": [], "runs": [{"run": RUN}],
                 "note": TASK}, scope="task", ident=TASK)
