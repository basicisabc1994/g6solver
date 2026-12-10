# SPDX-License-Identifier: Apache-2.0
"""Repair 3: keep the main answer and preserve unreadable deletion diagnostics."""
import errno
import json
import os
import stat
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core import fs_probe
from g6.harness import improvement, session_frame
from g6.harness.workflow import lifecycle, policy, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord, RecordUnreadable, project_id
from tests.workflow.kit import T0, TASK, started

SESSION = "d" * 64
CODE = "G6_E_WORKFLOW_RECORD_UNREADABLE"


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setenv("G6_SELF_IMPROVEMENT", "on")
    repo = tmp_path / "repo"
    repo.mkdir()
    record = ProjectRecord(project_id(repo))
    record.root.mkdir(parents=True, exist_ok=True)
    return repo, record


def hook(record, run):
    return tw.append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                           data=dict(event="prompt", input_schema="valid"))


def envelope(result):
    assert {"completion_state", "warning_card", "evidence", "request_id", "run_id"} <= result.keys()
    assert result["completion_state"] == "qualified-draft"
    assert result["warning_card"]["code"] == CODE
    assert result["warning_card"]["suggested_action"]


# Suspicion nodes come first: omitting case normalisation loses Windows inventory members;
# exposing or dropping the diagnostic earlier would change the observer-boundary assertion.
@pytest.mark.skipif(os.name != "nt", reason="Windows directory matching contract")
@pytest.mark.parametrize("kind", ["session", "run"])
def test_suspicion_4a_mixed_case_suffix_is_listed(context, kind):
    _, record = context
    run = started(record)
    if kind == "session":
        folder = record.root / policy.SESSIONS
        folder.mkdir(exist_ok=True)
        path = folder / (SESSION + policy.SESSION_STATE.upper())
        path.write_bytes(b"damaged state still belongs to the inventory")
        assert lifecycle._session_paths(record) == [(SESSION, path)]
    else:
        path = record.run_chain(TASK, run).path
        mixed = path.with_name(run + policy.RUN_SUFFIX.upper())
        path.rename(mixed)
        result = lifecycle.expire(record.project, now=T0 + timedelta(days=400))
        assert result["removed"] >= 1, result
        assert not mixed.exists()


def test_suspicion_4b_store_link_diagnostic_stops_at_session_observer(context, monkeypatch):
    """The Python check returns recovery detail; the observer records standing and returns None."""
    _, record = context
    run = started(record)
    boundary = SimpleNamespace(record=record, task=TASK, run=run, session_id=SESSION, phase="unknown",
                               invocation_id="a" * 64)
    frame = SimpleNamespace(boundary=boundary)
    watched = improvement._workspace() / "store.jsonl"
    lstat, target_stat = os.lstat, os.stat

    def named(path, *args, **kwargs):
        if Path(path) == watched:
            return SimpleNamespace(st_mode=stat.S_IFLNK | 0o777, st_file_attributes=0x400)
        return lstat(path, *args, **kwargs)

    def followed(path, *args, **kwargs):
        if Path(path) == watched:
            if kwargs.get("follow_symlinks") is False:
                return named(path)
            raise FileNotFoundError(errno.ENOENT, "injected missing target")
        return target_stat(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", named)
        patch.setattr(os, "stat", followed)
        result = improvement.check(frame)
        assert result.status == "written", result
        assert result.code == "G6_E_IMPROVEMENT_STORE_LINK_BROKEN"
        assert result.why and result.next_step
        boundary.invocation_id = "b" * 64
        assert session_frame._improvement_checked(frame) is None
    checked = [e for e in record.events() if e.kind == "improvement_checked"]
    assert len(checked) == 2  # The observer must actually record, not silently skip the check.
    assert all(e.data["status"] == "stopped" and e.data["reason"] == "unknown" for e in checked)
    assert all("code" not in e.data and "why" not in e.data and "next_step" not in e.data for e in checked)


@pytest.mark.parametrize("operation", ["export", "correct"])
@pytest.mark.parametrize("failure", [PermissionError(errno.EACCES, "private injected text"),
                                     RecordUnreadable("private injected text"),
                                     RuntimeError("private injected text")],
                         ids=["oserror", "unreadable", "unexpected"])
def test_f1_mcp_expiry_fault_keeps_answer_and_safe_warning(context, monkeypatch, operation, failure):
    from g6.mcp import workflow

    repo, record = context
    expire, named = lifecycle.expire, fs_probe.named
    watched = record.root / policy.RECEIPTS
    fault_active = False

    def probe(path):
        if fault_active and Path(path) == watched:
            raise failure
        return named(path)

    def housekeeping(project):
        # Exercise real housekeeping, then a late filesystem fault at the door boundary.
        # No reader's return value is replaced with a fabricated absence or result.
        nonlocal fault_active
        result = expire(project)
        fault_active = True
        try:
            fs_probe.named(watched)
        finally:
            fault_active = False
        return result

    monkeypatch.setattr(fs_probe, "named", probe)
    monkeypatch.setattr(lifecycle, "expire", housekeeping)
    reply = getattr(workflow, operation)(str(repo))
    assert reply["result"]["status"] == ("written" if operation == "export" else "absent")
    housekeeping = reply["result"]["housekeeping"]
    assert housekeeping == {"status": "nothing", "removed": 0, "unknown": 1, "warnings": [{
        "code": CODE,
        "message": "Part of expiry is unknown; the unreadable part was skipped.",
        "next_step": "Check access to the workflow record and retry expiry.",
        "part": {"name": "record root", "root": "workflow record", "path": "."}}]}
    assert "private injected text" not in json.dumps(reply)


@pytest.mark.parametrize("surface", ["delete", "corrections", "correct"])
def test_f2_unreadable_sessions_keep_code_and_envelope(context, monkeypatch, surface):
    from g6.mcp import workflow

    repo, record = context
    run = started(record)
    assert hook(record, run).seq == 0
    folder = record.root / policy.SESSIONS
    folder.mkdir(exist_ok=True)
    (record.root / policy.CORRECTIONS).write_text(json.dumps({
        "schema": lifecycle.CORRECTIONS_SCHEMA,
        "corrections": [{"action": "delete", "scope": "run", "id": run, "by": "Ada"},
                        {"action": "feedback", "choice": "out", "by": "Ada"}]}), encoding="utf-8")
    with monkeypatch.context() as patch:
        for name in ("listdir", "scandir"):
            original = getattr(os, name)

            def denied(path=".", original=original):
                if Path(path) == folder:
                    raise PermissionError(errno.EACCES, "private injected listing failure")
                return original(path)

            patch.setattr(os, name, denied)
        if surface == "delete":
            result = lifecycle.delete(record.project, scope="run", ident=run, by="Ada", now=T0)
            reply = result
        elif surface == "corrections":
            result = lifecycle.apply_corrections(record.project, now=T0)
            reply = result
        else:
            reply = workflow.correct(str(repo))
            result = reply["result"]
    assert result["status"] in ("incomplete", "unreadable"), result
    assert result["code"] == CODE
    envelope(reply)
    if surface != "delete":
        assert result["status"] == "incomplete" and result["applied"] == 1
        assert len(result["problems"]) == 1  # The later independent feedback row still applies.
    assert "private injected listing failure" not in json.dumps(reply)


@pytest.mark.parametrize("damage", ["bytes", "metadata"])
def test_f3_unreadable_state_delete_keeps_code_and_progress(context, monkeypatch, damage):
    _, record = context
    run = started(record)
    assert hook(record, run).seq == 0
    folder = record.root / policy.SESSIONS
    folder.mkdir(exist_ok=True)
    path = folder / ("e" * 64 + policy.SESSION_STATE)
    path.write_bytes(b"not a session state")
    lstat = os.lstat

    def denied(candidate, *args, **kwargs):
        if Path(candidate) == path:
            raise PermissionError(errno.EACCES, "private injected metadata failure")
        return lstat(candidate, *args, **kwargs)

    with monkeypatch.context() as patch:
        if damage == "metadata":
            chain = record.run_chain(TASK, run).path
            before = chain.read_bytes()
            patch.setattr(os, "lstat", denied)
        result = lifecycle.delete(record.project, scope="run", ident=run, by="Ada", now=T0)
    if damage == "metadata":
        # LEAD NOTE 2026-12-11 (w4c fu6 completion 2): formerly removed > 0 and the run
        # gone; unknown lstat may hide another spelling of live state, so remove nothing.
        assert result["status"] == "incomplete"
        assert result["code"] == CODE
        assert result["removed"] == 0
        assert chain.exists() and chain.read_bytes() == before
        assert "session" in result["why"].lower() and "cannot be checked" in result["why"].lower()
        assert "ask again" in result["why"].lower() or "retry" in result["why"].lower()
        envelope(result)
        return
    assert result["status"] == "incomplete"
    assert result["code"] == CODE
    assert result["removed"] > 0  # Earlier scope removal must survive the failed session cleanup.
    assert not record.run_chain(TASK, run).path.exists()
    assert "open elsewhere" not in result["why"]
    envelope(result)
