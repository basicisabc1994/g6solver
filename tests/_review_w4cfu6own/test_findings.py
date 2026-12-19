# SPDX-License-Identifier: Apache-2.0
"""Owner-round review of w4c fu6 (87172c7f..af4457da): real files on disk, faults at the OS call only."""
import errno
import json
import os
import shutil
from pathlib import Path

import pytest

from g6.harness.workflow import lifecycle, policy, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord, project_id
from tests.workflow.kit import OTHER_TASK, T0, TASK, started

windows = pytest.mark.skipif(os.name != "nt", reason="Windows case-insensitive names")
ZERO = "0" * 64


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


def corrections(record, ident, scope="task"):
    (record.root / policy.CORRECTIONS).write_text(json.dumps(
        {"schema": lifecycle.CORRECTIONS_SCHEMA,
         "corrections": [{"action": "delete", "scope": scope, "id": ident, "by": "Ada"}]}), encoding="utf-8")
    return lifecycle.apply_corrections(record.project, now=T0)


def delete_task_past_unlistable_other(record, monkeypatch):
    run = started(record)
    state = hook(record, run, "d" * 64)
    started(record, origin="other", task=OTHER_TASK)
    other_runs = record.root / "tasks" / OTHER_TASK / "runs"
    real_listdir = os.listdir

    def listdir(path="."):
        if Path(path) == other_runs:
            raise PermissionError(errno.EACCES, "listing failure")
        return real_listdir(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "listdir", listdir)
        result = lifecycle.delete(record.project, scope="task", ident=TASK, by="Ada", now=T0)
    assert result["status"] == "deleted", result
    return state


# -- Flagged choice 2: the all-zero placeholder must establish no task fact ----------------------------------------
@pytest.mark.parametrize("door", ["delete", "corrections"])
def test_o1_placeholder_task_is_not_a_deletable_task(record, monkeypatch, door):
    """After the R3-F2 path keeps the session with current_task = 0*64, a deletion of task 0*64 (never in the record)
    must be refused as unknown; it must not be accepted, nor leave a deletion receipt for a task that never existed."""
    state = delete_task_past_unlistable_other(record, monkeypatch)
    assert json.loads(state.read_text(encoding="utf-8"))["index"]["current_task"] == ZERO
    if door == "delete":
        result = lifecycle.delete(record.project, scope="task", ident=ZERO, by="Ada", now=T0)
        assert result["status"] == "refused" and "no such task" in result["why"], result
    else:
        result = corrections(record, ZERO)
        assert result["status"] == "refused", result
    assert not [row for row in lifecycle.receipts(record.project)
                if row["scope"] == "task" and row["scope_id_sha256"] == lifecycle._receipt_id("task", ZERO)]


# -- Flagged choice 1: str.casefold admits a non-ASCII spelling that folds to hex --------------------------------
def test_o2_ligature_id_is_not_a_known_task_in_the_corrections_door(record):
    """'\\ufb00' (LATIN SMALL LIGATURE FF) casefolds to 'ff'. held() now matches the casefolded id against _HEX64 and
    the task list, so a row naming no task is admitted; delete() then refuses the raw id, and the row is reported as
    'already' applied ("nothing") instead of being refused as an unknown id."""
    task = "ff" + TASK[2:]
    started(record, task=task)
    result = corrections(record, "ﬀ" + task[2:])
    assert result["status"] == "refused" and result["applied"] == 0 and result["already"] == 0, result
    assert (record.root / "tasks" / task).exists()


# -- R3-F3 near variant: a held-open session state still reads as "no such task" --------------------------------
@windows
@pytest.mark.parametrize("door", ["delete", "corrections"])
def test_o3_held_open_binding_state_is_not_answered_no_such_task(record, monkeypatch, door):
    """Session-only binding (task files gone, the state names TASK). The state cannot be read (sharing violation):
    _read_session_files swallows the OSError and returns [], so _session_holds says 'not held' and the door refuses
    the task as absent. Unknown must not read as absent."""
    run = started(record)
    state = hook(record, run, "d" * 64)
    shutil.rmtree(record.root / "tasks" / TASK)
    real = Path.read_bytes

    def read_bytes(self):
        if os.path.normcase(str(self)) == os.path.normcase(str(state)):
            raise PermissionError(errno.EACCES, "held open elsewhere")
        return real(self)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", read_bytes)
        result = (lifecycle.delete(record.project, scope="task", ident=TASK, by="Ada", now=T0) if door == "delete"
                  else corrections(record, TASK))
    assert result["status"] == "incomplete", result
    assert "no such" not in json.dumps(result) and "id is that run's or task's id" not in json.dumps(result), result


# -- R3-F2 near variant: another task's unreadable run FILE (listable folder) -----------------------------------
@pytest.mark.parametrize("scope", ["run", "task"])
def test_o4_unreadable_run_file_of_another_task_does_not_block_deletion_with_a_session(record, monkeypatch, scope):
    run = started(record)
    hook(record, run, "d" * 64)
    other = started(record, origin="other", task=OTHER_TASK)
    other_runs = record.root / "tasks" / OTHER_TASK / "runs"
    real = Path.read_bytes
    real_open = Path.open

    def read_bytes(self):
        if Path(self).parent == other_runs:
            raise PermissionError(errno.EACCES, "held open elsewhere")
        return real(self)

    def path_open(self, *a, **k):
        if Path(self).parent == other_runs:
            raise PermissionError(errno.EACCES, "held open elsewhere")
        return real_open(self, *a, **k)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", read_bytes)
        patch.setattr(Path, "open", path_open)
        result = lifecycle.delete(record.project, scope=scope, ident=run if scope == "run" else TASK, by="Ada",
                                  now=T0)
    assert result["status"] == "deleted", result
    assert OTHER_TASK in json.dumps(result.get("warnings", [])), result


# -- R3-F1 near variant: corrections door + mixed spelling across an unfinished attempt ---------------------------
@windows
def test_o5_corrections_retry_in_mixed_spelling_clears_unfinished_receipt(record, monkeypatch):
    run = started(record)
    state = hook(record, run, "d" * 64)
    real_unlink = os.unlink

    def unlink(path, *args, **kwargs):
        if Path(path) == state:
            raise PermissionError(errno.EACCES, "synthetic held state")
        return real_unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "unlink", unlink)
        first = lifecycle.delete(record.project, scope="task", ident=TASK.upper(), by="Ada", now=T0)
    assert first["status"] == "incomplete", first
    mixed = "".join(c.upper() if i % 2 else c for i, c in enumerate(TASK))
    result = corrections(record, mixed)
    assert result["status"] == "applied", result
    rows = [row for row in lifecycle.receipts(record.project) if row["scope"] == "task"]
    assert [row["reason"] for row in rows] == ["deletion_requested"], rows
