# SPDX-License-Identifier: Apache-2.0
"""Review 3 of w4c fu5 (2db4b76f..1de4d687): faults at the OS boundary only."""
import errno
import json
import os
from pathlib import Path

import pytest

from g6.harness.workflow import lifecycle, policy, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord, project_id
from tests.workflow.kit import T0, TASK, started

SESSION = "d" * 64
CODE = "G6_E_WORKFLOW_RECORD_UNREADABLE"


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    repo = tmp_path / "repo"
    repo.mkdir()
    record = ProjectRecord(project_id(repo))
    record.root.mkdir(parents=True, exist_ok=True)
    return repo, record


def hook(record, run):
    return tw.append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                           data=dict(event="prompt", input_schema="valid"))


def unlistable(patch, folder):
    for name in ("listdir", "scandir"):
        original = getattr(os, name)

        def denied(path=".", original=original):
            if Path(path) == folder:
                raise PermissionError(errno.EACCES, "injected listing failure")
            return original(path)

        patch.setattr(os, name, denied)


def held_without_sharing(path):
    """A real Windows handle that shares nothing: the file is in use, its bytes are intact."""
    import _winapi

    return _winapi.CreateFile(str(path), _winapi.GENERIC_READ, 0, 0, _winapi.OPEN_EXISTING, 0, 0)


# -- (b) the F3 fix must not call an in-use session state unreadable ------------------------------------------
@pytest.mark.skipif(os.name != "nt", reason="Windows share modes")
def test_b_in_use_session_state_is_not_reported_unreadable(context):
    """The run's own, intact session state is open elsewhere without sharing (a real handle, no injection).
    The deletion is incomplete, but the cause is a file in use: not the record-unreadable code or text.
    lifecycle.py:517-518 now turns every OSError from the re-read under the gate into RecordUnreadable."""
    import _winapi

    _, record = context
    run = started(record)
    assert hook(record, run).seq == 0
    state = record.root / policy.SESSIONS / (SESSION + policy.SESSION_STATE)
    assert state.is_file()
    handle = held_without_sharing(state)
    try:
        result = lifecycle.delete(record.project, scope="run", ident=run, by="Ada", now=T0)
    finally:
        _winapi.CloseHandle(handle)
    assert result["status"] == "incomplete", result
    assert result.get("code") != CODE, result
    assert "cannot be read" not in result["why"], result["why"]


# -- (a)/(b) the corrections door carries one request identity ------------------------------------------------
def test_a_correct_unreadable_reply_has_one_request_identity(context, monkeypatch):
    """g6_workflow_correct wraps apply_corrections' new unreadable envelope (lifecycle.py:1293-1297) inside its own
    reply (mcp/workflow.py:503): the nested result must not carry a second request_id/run_id or warning card that
    disagrees with the reply the person's agent reads."""
    from g6.mcp import workflow

    repo, record = context
    run = started(record)
    assert hook(record, run).seq == 0
    (record.root / policy.CORRECTIONS).write_text(json.dumps({
        "schema": lifecycle.CORRECTIONS_SCHEMA,
        "corrections": [{"action": "delete", "scope": "run", "id": run, "by": "Ada"}]}), encoding="utf-8")
    with monkeypatch.context() as patch:
        unlistable(patch, record.root / policy.SESSIONS)
        reply = workflow.correct(str(repo))
    inner = reply["result"]
    assert reply["warning_card"]["code"] == CODE, reply["warning_card"]
    for key in ("request_id", "run_id"):
        assert key not in inner or inner[key] == reply[key], (key, inner.get(key), reply.get(key))
