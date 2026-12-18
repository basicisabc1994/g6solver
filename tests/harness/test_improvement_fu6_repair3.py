# SPDX-License-Identifier: Apache-2.0
"""Repair 3: canonical retries, exact progress, and scoped run deletion."""
import errno
import hashlib
import json
import os
from pathlib import Path

import pytest

from g6.harness.workflow import lifecycle, policy, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord, project_id
from tests.workflow.kit import OTHER_TASK, T0, TASK, event, started


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    repo = tmp_path / "repo"
    repo.mkdir()
    return ProjectRecord(project_id(repo))


def hook(record, run, session):
    assert tw.append_typed(record, TASK, run, "hook_observed", session_id=session, phase="unknown",
                           data={"event": "prompt", "input_schema": "valid"}).status == "written"
    return record.root / policy.SESSIONS / (session + policy.SESSION_STATE)


@pytest.mark.skipif(os.name != "nt", reason="Windows case-insensitive names")
def test_third_spelling_retry_merges_canonical_receipt(record, monkeypatch):
    run = "abcdef0123456789" * 2
    assert record.append(event(run, "run_started", project=record.project))
    state = hook(record, run, "d" * 64)
    mixed = "".join(c.upper() if i % 2 else c for i, c in enumerate(run))
    path = record.run_chain(TASK, run).path
    path.rename(path.with_name(mixed + policy.RUN_SUFFIX))
    real_unlink = os.unlink

    def unlink(path, *args, **kwargs):
        if Path(path) == state:
            raise PermissionError(errno.EACCES, "synthetic held state")
        return real_unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "unlink", unlink)
        first = lifecycle.delete(record.project, scope="run", ident=run.upper(), by="Ada", now=T0)
        second = lifecycle.delete(record.project, scope="run", ident=run, by="Ada", now=T0)
    assert first["status"] == second["status"] == "incomplete", (first, second)
    final = lifecycle.delete(record.project, scope="run", ident=mixed, by="Ada", now=T0)
    rows = lifecycle.receipts(record.project)
    assert final["status"] == "deleted", final
    assert len(rows) == 1 and rows[0]["reason"] == "deletion_requested", rows
    assert rows[0]["scope_id_sha256"] == hashlib.sha256(run.encode()).hexdigest(), rows
    assert final["receipt"]["removed"] == first["removed"] + second["removed"] + final["removed"]


@pytest.mark.skipif(os.name != "nt", reason="Windows spelling lookups")
def test_mid_pass_listing_failure_warns_by_part_without_path(record, monkeypatch):
    for session, origin in (("a" * 64, "first"), ("b" * 64, "second")):
        hook(record, started(record, origin=origin), session)
    folder = record.root / policy.SESSIONS
    real_unlink, real_listdir = os.unlink, os.listdir
    removed = []

    def unlink(path, *args, **kwargs):
        real_unlink(path, *args, **kwargs)
        if Path(path).parent == folder and not str(path).endswith(policy.SIDECARS):
            removed.append(path)

    def listdir(path="."):
        if removed and Path(path) == folder:
            raise PermissionError(errno.EACCES, "private listing failure", str(folder))
        return real_listdir(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "unlink", unlink)
        patch.setattr(os, "listdir", listdir)
        result = lifecycle.delete(record.project, scope="project", by="Ada", now=T0)
    assert result["status"] == "incomplete", result
    assert result["removed"] == 3, result  # two run chains and the first session state
    warnings = result.get("warnings", [])
    assert len(warnings) == 1 and "session" in warnings[0]["part"]["name"], result
    assert "path" not in warnings[0]["part"]
    assert str(folder) not in json.dumps(result) and "private listing failure" not in json.dumps(result)


def test_unlistable_other_task_is_named_without_blocking_deletion(record, monkeypatch):
    run = started(record)
    other = started(record, origin="other", task=OTHER_TASK)
    other_path = record.run_chain(OTHER_TASK, other).path
    before = other_path.read_bytes()
    real_listdir = os.listdir

    def listdir(path="."):
        if Path(path) == other_path.parent:
            raise PermissionError(errno.EACCES, "private other-task failure", str(other_path.parent))
        return real_listdir(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "listdir", listdir)
        result = lifecycle.delete(record.project, scope="run", ident=run, by="Ada", now=T0)
    assert result["status"] == "deleted", result
    assert not record.run_chain(TASK, run).path.exists()
    assert other_path.read_bytes() == before
    warnings = result.get("warnings", [])
    assert len(warnings) == 1 and OTHER_TASK in json.dumps(warnings[0]), result
    assert "runs" in warnings[0]["part"]["name"]
    assert str(other_path.parent) not in json.dumps(result) and "private other-task failure" not in json.dumps(result)
