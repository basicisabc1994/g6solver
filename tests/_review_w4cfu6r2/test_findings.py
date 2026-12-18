# SPDX-License-Identifier: Apache-2.0
"""Review 2 of w4c fu6 (8fd00e5a..1291ff43): real files on disk, faults at the OS call only."""
import errno
import os
from pathlib import Path

import pytest

from g6.harness.workflow import lifecycle, policy, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord, project_id
from tests.workflow.kit import OTHER_TASK, T0, TASK, started

CODE = "G6_E_WORKFLOW_RECORD_UNREADABLE"
windows = pytest.mark.skipif(os.name != "nt", reason="Windows case-insensitive names and share modes")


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


def record_files(record):
    return {p for p in record.root.rglob("*") if p.is_file() and p.name != policy.RECEIPTS
            and not p.name.endswith(policy.SIDECARS)}


# -- (a) the spelling rule: one run spelled two ways, one deletion, one receipt -----------------------------------
@windows
def test_a_unfinished_run_deletion_retried_in_the_same_spelling_keeps_one_receipt(record):
    """Repair 2 admits a run id in any case (lifecycle.py:745/:809) and rewrites it to the on-disk spelling only while
    the run file exists (:864-:869). The first attempt removes the run file and stops on a session state that is in
    use; its "deletion_unfinished" receipt is keyed by sha256(on-disk id). The retry, in the SAME spelling, finds no
    run file, keeps the typed spelling, and keys its receipts by sha256(typed id) (:904/:928, _receipt :153). The
    deletion finishes, but the first row is never merged: a stale unfinished receipt for a finished deletion stays,
    and the finished receipt does not count the first attempt's removals."""
    import _winapi

    run = started(record)
    state = hook(record, run, "d" * 64)
    handle = _winapi.CreateFile(str(state), _winapi.GENERIC_READ, 0, 0, _winapi.OPEN_EXISTING, 0, 0)
    try:
        first = lifecycle.delete(record.project, scope="run", ident=run.upper(), by="Ada", now=T0)
    finally:
        _winapi.CloseHandle(handle)
    assert first["status"] == "incomplete" and first["removed"] >= 1, first
    second = lifecycle.delete(record.project, scope="run", ident=run.upper(), by="Ada", now=T0)
    assert second["status"] == "deleted", second
    rows = lifecycle.receipts(record.project)
    assert [r["reason"] for r in rows if r["scope"] == "run"] == ["deletion_requested"], rows
    assert second["receipt"]["removed"] == first["removed"] + second["removed"], (first, second, rows)


# -- (c)/(f) a sessions listing that fails mid-pass: progress already removed is kept --------------------------------
@windows
def test_c_sessions_listing_failure_mid_pass_keeps_progress_already_removed(record, monkeypatch):
    """Repair 2 resolves each session's on-disk spelling by listing the sessions folder (fs_probe.on_disk) at
    lifecycle.py:587-588 (and :498 inside _read_session_files, reached again from the handler at :682), OUTSIDE the
    per-session try. When that listing fails after an earlier session's files were
    removed in the same pass, the raw OSError leaves _delete_sessions without its `removed` progress, so the reply
    and the unfinished receipt under-count what this run removed (the label is also "in use", not unreadable).
    8fd00e5a did no I/O there."""
    for session, origin in (("a" * 64, "first"), ("b" * 64, "second")):
        hook(record, started(record, origin=origin), session)
    sessions = record.root / policy.SESSIONS
    before = record_files(record)
    real_unlink, real_listdir = os.unlink, os.listdir
    removed_session = []

    def unlink(path, *args, **kwargs):
        real_unlink(path, *args, **kwargs)
        if Path(path).parent == sessions:
            removed_session.append(True)

    def listdir(path="."):
        if removed_session and Path(path) == sessions:
            raise PermissionError(errno.EACCES, "listing failure")
        return real_listdir(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "unlink", unlink)
        patch.setattr(os, "listdir", listdir)
        result = lifecycle.delete(record.project, scope="project", by="Ada", now=T0)
    gone = before - record_files(record)
    assert result["status"] == "incomplete" and removed_session, result
    assert result["removed"] == len(gone), (result, sorted(p.name for p in gone))


# -- (d) one unrelated unlistable runs folder sinks a run deletion ---------------------------------------------------
def test_d_unlistable_runs_folder_of_another_task_does_not_block_a_run_deletion(record, monkeypatch):
    """The run lives in TASK; OTHER_TASK's runs folder cannot be listed (names inside it can still be stated, as with
    "list folder" denied). 8fd00e5a found the run by lstat and deleted it. Repair 2 resolves the run's spelling in
    EVERY task by listing its runs folder (record.py:329 run_chain -> _store.on_disk, used by lifecycle.py:866/:881),
    so the unrelated folder turns the deletion into "Part of the record cannot be read", although lstat (already
    case-insensitive on Windows) proves the run is not there."""
    run = started(record)
    started(record, origin="other", task=OTHER_TASK)
    other_runs = record.root / "tasks" / OTHER_TASK / "runs"
    assert other_runs.is_dir()
    real_listdir = os.listdir

    def listdir(path="."):
        if Path(path) == other_runs:
            raise PermissionError(errno.EACCES, "listing failure")
        return real_listdir(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "listdir", listdir)
        result = lifecycle.delete(record.project, scope="run", ident=run, by="Ada", now=T0)
    assert result["status"] == "deleted", result
    assert not record.run_chain(TASK, run).path.exists()
