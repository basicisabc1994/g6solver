# SPDX-License-Identifier: Apache-2.0
"""Deletion retries and conservative cleanup under unreadable inventories."""
import errno
import hashlib
import json
import os
import shutil
from pathlib import Path

import pytest

from g6.harness.workflow import lifecycle, policy, typed_writer as tw
from tests.workflow.kit import OTHER_TASK, T0, TASK, started
from g6.harness.workflow.record import ProjectRecord, project_id


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    repo = tmp_path / "repo"
    repo.mkdir()
    return ProjectRecord(project_id(repo))


def hook(record, run):
    session = "d" * 64
    assert tw.append_typed(record, TASK, run, "hook_observed", session_id=session, phase="unknown",
                           data={"event": "prompt", "input_schema": "valid"}).status == "written"
    return record.root / policy.SESSIONS / (session + policy.SESSION_STATE)


@pytest.mark.skipif(os.name != "nt", reason="Windows case-insensitive names")
def test_task_third_spelling_retry_leaves_one_canonical_receipt(record, monkeypatch):
    state = hook(record, started(record))
    mixed = "".join(c.upper() if i % 2 else c for i, c in enumerate(TASK))
    real_unlink = os.unlink

    def unlink(path, *args, **kwargs):
        if Path(path) == state:
            raise PermissionError(errno.EACCES, "synthetic held state")
        return real_unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "unlink", unlink)
        first = lifecycle.delete(record.project, scope="task", ident=TASK, by="Fixture", now=T0)
        second = lifecycle.delete(record.project, scope="task", ident=TASK.upper(), by="Fixture", now=T0)
    assert first["status"] == second["status"] == "incomplete", (first, second)
    final = lifecycle.delete(record.project, scope="task", ident=mixed, by="Fixture", now=T0)
    assert final["status"] == "deleted", final
    rows = [row for row in lifecycle.receipts(record.project) if row["scope"] == "task"]
    assert len(rows) == 1 and rows[0]["reason"] == "deletion_requested", rows
    assert rows[0]["scope_id_sha256"] == hashlib.sha256(TASK.casefold().encode()).hexdigest(), rows
    assert rows[0]["removed"] == first["removed"] + second["removed"] + final["removed"]


def test_task_deletion_warns_about_other_inventory_and_keeps_scrubbed_session(record, monkeypatch):
    state = hook(record, started(record))
    other = started(record, origin="other", task=OTHER_TASK)
    other_path = record.run_chain(OTHER_TASK, other).path
    before = other_path.read_bytes()
    real_listdir = os.listdir

    def listdir(path="."):
        if Path(path) == other_path.parent:
            raise PermissionError(errno.EACCES, "synthetic inventory failure", str(other_path.parent))
        return real_listdir(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "listdir", listdir)
        result = lifecycle.delete(record.project, scope="task", ident=TASK, by="Fixture", now=T0)
    assert result["status"] == "deleted", result
    warnings = result.get("warnings", [])
    assert len(warnings) == 1 and warnings[0]["part"]["task"] == OTHER_TASK, result
    assert "runs" in warnings[0]["part"]["name"] and "path" not in warnings[0]["part"]
    assert str(other_path.parent) not in json.dumps(result) and "synthetic inventory failure" not in json.dumps(result)
    assert state.is_file()
    document = json.loads(state.read_text(encoding="utf-8"))
    assert document["index"]["current_task"].casefold() != TASK.casefold()
    assert document["accounting"]["runs"] == []
    assert other_path.read_bytes() == before


def test_corrections_persistent_sessions_listing_failure_answers_incomplete(record, monkeypatch):
    state = hook(record, started(record))
    before = state.read_bytes()
    shutil.rmtree(record.root / "tasks" / TASK)
    (record.root / policy.CORRECTIONS).write_text(json.dumps({
        "schema": lifecycle.CORRECTIONS_SCHEMA,
        "corrections": [{"action": "delete", "scope": "task", "id": TASK, "by": "Fixture"}],
    }), encoding="utf-8")
    real_listdir = os.listdir

    def listdir(path="."):
        if Path(path) == state.parent:
            raise PermissionError(errno.EACCES, "synthetic inventory failure", str(state.parent))
        return real_listdir(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "listdir", listdir)
        result = lifecycle.apply_corrections(record.project, now=T0)
    assert result["status"] == "incomplete", result
    assert result["code"] == "G6_E_WORKFLOW_RECORD_UNREADABLE"
    assert result["applied"] == 0 and state.read_bytes() == before
    assert "no such" not in json.dumps(result) and "id is that run's or task's id" not in json.dumps(result)
    assert str(state.parent) not in json.dumps(result) and "synthetic inventory failure" not in json.dumps(result)
