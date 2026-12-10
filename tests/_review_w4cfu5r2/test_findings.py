# SPDX-License-Identifier: Apache-2.0
"""Review 2 of w4c fu5 (bc360d0c..358f7e0d): faults at the OS boundary or one named seam each."""
import errno
import json
import os
from datetime import timedelta
from pathlib import Path

import pytest

from g6.harness.workflow import lifecycle, policy, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord, RecordUnreadable, project_id
from tests.workflow.kit import PROJECT, T0, TASK, started

SESSION = "d" * 64
CODE = "G6_E_WORKFLOW_RECORD_UNREADABLE"


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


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


def unstatable(patch, watched):
    original = os.lstat

    def denied(path, *args, **kwargs):
        if Path(path) == watched:
            raise PermissionError(errno.EACCES, "injected metadata failure")
        return original(path, *args, **kwargs)

    patch.setattr(os, "lstat", denied)


def repo_and_record(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    record = ProjectRecord(project_id(repo))
    record.root.mkdir(parents=True, exist_ok=True)
    return repo, record


# -- (b) the MCP door's own expiry fallback -----------------------------------------------------------------------
@pytest.mark.parametrize("failure", [PermissionError(errno.EACCES, "injected"), RecordUnreadable("injected")],
                         ids=["oserror", "unreadable"])
@pytest.mark.parametrize("operation", ["export", "correct"])
def test_b_mcp_expiry_fallback_keeps_the_main_answer(tmp_path, monkeypatch, operation, failure):
    """src/g6/mcp/workflow.py _expiry: when expiry itself raises, export/correct keep their own answer and report
    one unknown housekeeping part. The single fault seam is lifecycle.expire raising what _expiry catches."""
    from g6.mcp import workflow

    repo, _record = repo_and_record(tmp_path, monkeypatch)

    def raising(project, **kwargs):
        raise failure

    monkeypatch.setattr(lifecycle, "expire", raising)
    reply = getattr(workflow, operation)(str(repo))
    assert reply["result"]["status"] == ("written" if operation == "export" else "absent"), reply["result"]
    assert reply["result"]["housekeeping"]["unknown"] == 1


# -- (b) one unreadable part counted once ----------------------------------------------------------------------------
def test_b_one_unstatable_run_file_is_one_unknown_part(record, monkeypatch):
    """A single run file whose metadata cannot be read is one skipped part: one warning, unknown 1."""
    run = started(record)
    assert hook(record, run).seq == 0
    lifecycle.export(PROJECT, now=T0)
    path = record.run_chain(TASK, run).path
    with monkeypatch.context() as patch:
        unstatable(patch, path)
        result = lifecycle.expire(PROJECT, now=T0 + timedelta(days=400))
    named = [w for w in result.get("warnings", []) if w["part"]["path"] == f"tasks/{TASK}/runs/{path.name}"]
    assert len(named) == 1, result.get("warnings")
    assert path.exists()


def test_b_run_file_unstatable_after_its_read_is_one_unknown_part(record, monkeypatch):
    """The run is read (old enough to expire), then its file's metadata cannot be read: removal and the follow-up
    presence check both meet the same fault. One part, one warning; the body stays."""
    from g6.core import fs_probe

    run = started(record)
    assert hook(record, run).seq == 0
    path = record.run_chain(TASK, run).path
    named, lstat = fs_probe.named, os.lstat

    def denied(candidate, *args, **kwargs):
        if Path(candidate) == path:
            raise PermissionError(errno.EACCES, "injected metadata failure")
        return lstat(candidate, *args, **kwargs)

    def probe(candidate):
        # The fault starts at expiry's first fs_probe call on the run file, after its chain was read.
        return named(candidate) if Path(candidate) != path else denied(candidate)

    with monkeypatch.context() as patch:
        patch.setattr(fs_probe, "named", probe)
        result = lifecycle.expire(PROJECT, now=T0 + timedelta(days=400))
    parts = [w for w in result.get("warnings", []) if w["part"]["path"] == f"tasks/{TASK}/runs/{path.name}"]
    assert path.exists()
    assert len(parts) == 1 and result["unknown"] == len(result["warnings"]), result.get("warnings")


# -- (a)/(c) the corrections deletion row on an unreadable record ---------------------------------------------------
def test_a_correction_deletion_row_on_unreadable_sessions_keeps_unreadable_code(tmp_path, monkeypatch):
    """g6_workflow_correct with a delete row whose deletion meets RecordUnreadable (sessions inventory unlistable):
    incomplete, nothing reported deleted, and the stable unreadable code that lifecycle.delete itself returns."""
    from g6.mcp import workflow

    repo, record = repo_and_record(tmp_path, monkeypatch)
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    run = started(record)
    assert hook(record, run).seq == 0
    (record.root / policy.SESSIONS).mkdir(exist_ok=True)
    (record.root / policy.CORRECTIONS).write_text(json.dumps({
        "schema": lifecycle.CORRECTIONS_SCHEMA,
        "corrections": [{"action": "delete", "scope": "run", "id": run, "by": "Ada"}]}), encoding="utf-8")
    with monkeypatch.context() as patch:
        unlistable(patch, record.root / policy.SESSIONS)
        reply = workflow.correct(str(repo))
    # The same deletion through lifecycle.delete answers incomplete with CODE (repair 2's own node
    # test_row4_f1_f1b_f2_delete_answers_incomplete[sessions]); the correction door must not drop it.
    assert reply["result"]["status"] in ("incomplete", "unreadable"), reply["result"]
    assert reply["warning_card"]["code"] == CODE, (reply["warning_card"], reply["result"])


# -- (c) an unreadable session state is an unreadable part, not a busy file ----------------------------------------
def test_c_unreadable_session_state_delete_carries_unreadable_code(record):
    """A listed session state that cannot be decoded stops a run deletion (_check_session_deletion raises
    _RemovalFailed(unreadable_scan=True)). The answer is incomplete; it is a RecordUnreadable cause, so it carries
    the stable unreadable code and does not say a file may be open elsewhere."""
    run = started(record)
    assert hook(record, run).seq == 0
    folder = record.root / policy.SESSIONS
    folder.mkdir(exist_ok=True)
    (folder / ("e" * 64 + policy.SESSION_STATE)).write_bytes(b"not a session state")
    result = lifecycle.delete(PROJECT, scope="run", ident=run, by="Ada", now=T0)
    assert result["status"] == "incomplete", result
    assert result.get("code") == CODE, result
    assert "open elsewhere" not in result["why"], result["why"]


# -- (e) unknown is never absent; absent stays absent --------------------------------------------------------------
def test_e_fresh_record_expiry_has_no_unknown(record):
    assert lifecycle.expire(PROJECT, now=T0) == {"status": "nothing", "removed": 0}
    record.root.mkdir(parents=True)
    assert lifecycle.expire(PROJECT, now=T0) == {"status": "nothing", "removed": 0}


def test_e_fresh_repo_export_and_correct_carry_no_housekeeping(tmp_path, monkeypatch):
    from g6.mcp import workflow

    repo, _record = repo_and_record(tmp_path, monkeypatch)
    exported = workflow.export(str(repo))
    corrected = workflow.correct(str(repo))
    assert exported["result"]["status"] == "written" and "housekeeping" not in exported["result"]
    assert corrected["result"]["status"] == "absent" and "housekeeping" not in corrected["result"]


def test_e_enotdir_sessions_is_absent_for_delete(record, monkeypatch):
    """ENOTDIR on the sessions folder is absence (fs_probe rule), so a run deletion still completes."""
    run = started(record)
    assert hook(record, run).seq == 0
    lstat = os.lstat
    folder = record.root / policy.SESSIONS

    def notdir(path, *args, **kwargs):
        if Path(path) == folder or folder in Path(path).parents:
            raise NotADirectoryError(errno.ENOTDIR, "injected")
        return lstat(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", notdir)
        result = lifecycle.delete(PROJECT, scope="run", ident=run, by="Ada", now=T0)
    assert result["status"] == "deleted", result


# -- (a) the MCP door's envelope carries one identity --------------------------------------------------------------
def test_a_mcp_delete_unreadable_reply_has_one_request_identity(tmp_path, monkeypatch, accepted_cloud_dialog):
    pytest.importorskip("fastmcp")
    from g6.harness.workflow.record import workflow_source
    from g6.mcp import build_server
    from tests.workflow.kit import call

    repo, record = repo_and_record(tmp_path, monkeypatch)
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    accepted_cloud_dialog(workflow_source(record.project), "openai:codex", text="workflow record")
    run = started(record)
    assert hook(record, run).seq == 0
    (record.root / policy.SESSIONS).mkdir(exist_ok=True)

    async def confirm(message, response_type, params, context):
        return {"confirm": "delete", "name": "Ada"}

    with monkeypatch.context() as patch:
        unlistable(patch, record.root / policy.SESSIONS)
        reply = call(build_server(), "g6_workflow_delete", {"repo": str(repo), "scope": "run", "run": run},
                     handler=confirm)
    assert reply["result"]["status"] == "incomplete" and reply["warning_card"]["code"] == CODE
    inner = reply["result"]
    for key in ("request_id", "run_id"):
        assert key not in inner or inner[key] == reply[key], (key, inner.get(key), reply.get(key))
