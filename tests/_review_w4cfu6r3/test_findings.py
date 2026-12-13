# SPDX-License-Identifier: Apache-2.0
"""Review 3 of w4c fu6 (a2145788..b5b3efee): real files on disk, faults at the OS call only."""
import errno
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

from g6.harness.workflow import lifecycle, policy, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord, project_id
from tests.workflow.kit import OTHER_TASK, T0, TASK, started

windows = pytest.mark.skipif(os.name != "nt", reason="Windows case-insensitive names and spelling lookups")


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    repo = tmp_path / "repo"
    repo.mkdir()
    record = ProjectRecord(project_id(repo))
    record.root.mkdir(parents=True, exist_ok=True)
    return record


def hook(record, run, session, task=TASK):
    assert tw.append_typed(record, task, run, "hook_observed", session_id=session, phase="unknown",
                           data=dict(event="prompt", input_schema="valid")).status == "written"
    return record.root / policy.SESSIONS / (session + policy.SESSION_STATE)


# -- R3-F1: R2-F1 (one canonical id) holds for runs only; a task retried in another spelling splits its receipt -----
@windows
def test_f1_task_deletion_retried_in_another_spelling_clears_its_unfinished_receipt(record, monkeypatch):
    """_receipt_id (lifecycle.py:142-144) case-folds run ids only. A task deletion that stops on a held session state
    keys its unfinished receipt by the on-disk spelling; the retry, spelled in upper case after the task folder is
    gone, keys by the typed spelling, so the unfinished row is never merged or cleared."""
    run = started(record)
    state = hook(record, run, "d" * 64)
    real_unlink = os.unlink

    def unlink(path, *args, **kwargs):
        if Path(path) == state:
            raise PermissionError(errno.EACCES, "synthetic held state")
        return real_unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "unlink", unlink)
        first = lifecycle.delete(record.project, scope="task", ident=TASK, by="Ada", now=T0)
    assert first["status"] == "incomplete" and first["removed"] >= 1, first
    second = lifecycle.delete(record.project, scope="task", ident=TASK.upper(), by="Ada", now=T0)
    assert second["status"] == "deleted", second
    rows = [row for row in lifecycle.receipts(record.project) if row["scope"] == "task"]
    assert [row["reason"] for row in rows] == ["deletion_requested"], rows
    assert second["receipt"]["removed"] == first["removed"] + second["removed"], (first, second)


# -- R3-F2: R2-F3 (scoped check) not met once the deleted scope has a session ------------------------------------
@pytest.mark.parametrize("scope", ["run", "task"])
def test_f2_unlistable_runs_folder_of_another_task_does_not_block_deletion_with_a_session(record, monkeypatch, scope):
    """The deleted run/task has one hook session. When no task remains in that session, _delete_sessions runs the
    project-wide retained-event scan (_session_times -> record.events(), lifecycle.py:403-418, :652-659), which lists
    EVERY task's runs folder. OTHER_TASK's unlistable runs folder makes the scan fail, so the deletion stops
    ("session files because another part of the record cannot be read"), and in task scope nothing names the folder."""
    run = started(record)
    hook(record, run, "d" * 64)
    started(record, origin="other", task=OTHER_TASK)
    other_runs = record.root / "tasks" / OTHER_TASK / "runs"
    real_listdir = os.listdir

    def listdir(path="."):
        if Path(path) == other_runs:
            raise PermissionError(errno.EACCES, "listing failure")
        return real_listdir(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "listdir", listdir)
        result = lifecycle.delete(record.project, scope=scope, ident=run if scope == "run" else TASK, by="Ada",
                                  now=T0)
    assert result["status"] == "deleted", result
    assert OTHER_TASK in json.dumps(result.get("warnings", [])), result


# -- R3-F3: new in repair 3: a sessions listing failure answers a session-only binding "no such task" --------------
@windows
@pytest.mark.parametrize("door", ["delete", "corrections"])
def test_f3_listing_failure_while_reading_a_binding_session_is_not_answered_no_such_task(record, monkeypatch, door):
    """The session state still names TASK, whose files are gone (a session-only binding). Repair 3 makes
    _read_session_files raise _SessionInventoryUnreadable (lifecycle.py:514, via _session_on_disk :184-188), a
    RecordUnreadable; _session_holds (:542, :549) swallows RecordUnreadable as "an unknown session", so the binding is
    missed and the deletion is refused as absent. The fault: os.listdir of the sessions folder fails while that
    session's files are being read (the same mid-operation listing failure as R2-F2)."""
    run = started(record)
    hook(record, run, "d" * 64)
    shutil.rmtree(record.root / "tasks" / TASK)
    sessions = record.root / policy.SESSIONS
    real_listdir = os.listdir

    def listdir(path="."):
        if Path(path) == sessions:
            frame = sys._getframe(1)
            while frame is not None:
                if frame.f_code.co_name == "_read_session_files":
                    raise PermissionError(errno.EACCES, "listing failure")
                frame = frame.f_back
        return real_listdir(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "listdir", listdir)
        if door == "delete":
            result = lifecycle.delete(record.project, scope="task", ident=TASK, by="Ada", now=T0)
            assert result["status"] == "incomplete", result
        else:
            (record.root / policy.CORRECTIONS).write_text(json.dumps(
                {"schema": lifecycle.CORRECTIONS_SCHEMA,
                 "corrections": [{"action": "delete", "scope": "task", "id": TASK, "by": "Ada"}]}), encoding="utf-8")
            result = lifecycle.apply_corrections(record.project, now=T0)
            assert result["status"] == "incomplete", result
    assert "no such" not in json.dumps(result) and "id is that run's or task's id" not in json.dumps(result), result
