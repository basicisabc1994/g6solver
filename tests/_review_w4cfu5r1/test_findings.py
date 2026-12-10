"""Review 1 of w4c-fu5. Production is imported only from the runner's git archive of REV (run.py / run_one.ps1).

Faults: (1) a monkeypatched directory listing (os.listdir / os.scandir) that raises PermissionError for ONE record
folder while its lstat stays readable, as a list-denied ACL or a delete-pending folder gives on Windows; (2) the same
condition from a real deny-list ACE on this test's OWN fixture folder (Windows only; every ACE is removed in a
finally block). No other permission is changed.
"""
import asyncio
import json
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow import record as rec
from g6.harness.workflow import session_store as ss
from g6.harness.workflow import typed_writer as tw
from g6.harness.workflow._store import RecordUnreadable
from tests.workflow.kit import PROJECT, TASK, started

SESSION = "d" * 64
EVERYONE = "*S-1-1-0"


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return rec.ProjectRecord(PROJECT)


def hook(record, run):
    return tw.append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                           data=dict(event="prompt", input_schema="valid"))


def unlistable(patch, folder):
    """Listing ``folder`` raises PermissionError (EACCES); its own lstat and every other path are untouched."""
    listdir, scandir = os.listdir, os.scandir

    def denied_listdir(path="."):
        if Path(path) == folder:
            raise PermissionError(13, "injected list denial", str(path))
        return listdir(path)

    def denied_scandir(path="."):
        if Path(path) == folder:
            raise PermissionError(13, "injected list denial", str(path))
        return scandir(path)

    patch.setattr(os, "listdir", denied_listdir)
    patch.setattr(os, "scandir", denied_scandir)


def icacls(*args):
    subprocess.run(["icacls", *map(str, args)], check=True, capture_output=True)


@contextmanager
def list_denied(folder: Path):
    """A real deny ACE for listing (RD) on this test's own fixture folder; lstat of the folder still works."""
    icacls(folder, "/deny", f"{EVERYONE}:(RD)")
    try:
        yield
    finally:
        icacls(folder, "/remove:d", EVERYONE)


# ---- F1: an unlistable task inventory escapes lifecycle.delete as RecordUnreadable ------------------------------

@pytest.mark.parametrize("scope", ["run", "task"])
def test_f1_delete_with_unlistable_tasks_folder_answers_incomplete(record, monkeypatch, scope):
    """Focus (b): lifecycle.delete's contract is a result dict (deleted / incomplete / refused), and every caller,
    the g6_workflow_delete MCP tool included, uses it without a try. Before repair 1 an unlistable tasks folder raised
    PermissionError inside _delete_locked's `except OSError` and the person got `incomplete`. After repair 1
    record.tasks() raises RecordUnreadable (not an OSError), which escapes every handler of delete()."""
    run = started(record)
    assert hook(record, run).seq == 0
    chain = record.run_chain(TASK, run).path
    before = chain.read_bytes()
    with monkeypatch.context() as patch:
        unlistable(patch, record.root / "tasks")
        try:
            result = lifecycle.delete(PROJECT, scope=scope, ident=run if scope == "run" else TASK, by="fixture")
        except RecordUnreadable as escaped:
            pytest.fail(f"lifecycle.delete raised instead of answering: {escaped!r}")
    assert result["status"] == "incomplete", result
    assert chain.read_bytes() == before


@pytest.mark.skipif(os.name != "nt", reason="Windows ACL fixture")
def test_f1_real_acl_list_denied_tasks_folder_delete_answers_incomplete(record):
    """F1 with a real deny-list ACE on the fixture's own tasks folder (no patch of any read)."""
    run = started(record)
    assert hook(record, run).seq == 0
    tasks = record.root / "tasks"
    with list_denied(tasks):
        with pytest.raises(PermissionError):
            os.listdir(tasks)
        os.lstat(tasks)  # the folder's own metadata stays readable
        try:
            result = lifecycle.delete(PROJECT, scope="run", ident=run, by="fixture")
        except RecordUnreadable as escaped:
            pytest.fail(f"lifecycle.delete raised instead of answering: {escaped!r}")
    assert result["status"] == "incomplete", result


@pytest.fixture
def granted(tmp_path, monkeypatch, accepted_cloud_dialog):
    from tests.workflow.kit import make_repo

    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6-home"))
    monkeypatch.setenv(policy.RECORD_ENV, "on")
    repo = make_repo(tmp_path / "repo")
    accepted_cloud_dialog(rec.workflow_source(rec.project_id(repo)), "openai:codex", text="workflow record")
    return repo


def test_f1_mcp_workflow_delete_keeps_its_envelope_when_the_task_inventory_is_unlistable(granted, monkeypatch):
    """F1 at the MCP surface of record: g6_workflow_delete (person confirms in the dialog) with an unlistable tasks
    folder. Before repair 1: an enveloped reply, result.status incomplete. After: the tool raises, so the client gets
    an error with no completion_state, warning_card, request_id or result."""
    pytest.importorskip("fastmcp")
    from g6.mcp import build_server
    from tests.workflow.kit import call

    record = rec.ProjectRecord(rec.project_id(granted))
    run = started(record)

    async def confirm(message, response_type, params, context):
        return {"confirm": "delete", "name": "Ada"}

    with monkeypatch.context() as patch:
        unlistable(patch, record.root / "tasks")
        reply = call(build_server(), "g6_workflow_delete", {"repo": str(granted), "scope": "run", "run": run},
                     handler=confirm)
    assert "completion_state" in reply and "request_id" in reply, reply
    assert reply["result"]["status"] == "incomplete", reply


@pytest.mark.parametrize("scope", ["run", "task"])
def test_f1b_delete_with_unstatable_bound_chain_answers_incomplete(record, monkeypatch, scope):
    """F1 variant, another cause line: _bound_chains filters with Chain.exists(), which now raises RecordUnreadable
    (_store._readable_name) for an unstatable chain name. That too escapes delete()'s `except OSError` handlers.
    Before repair 1 the name was read as absent (os.path.lexists) and the deletion said `deleted` without stripping
    that chain. Neither is `incomplete`."""
    run = started(record)
    assert hook(record, run).seq == 0
    watched = (record.annotation_chain(TASK).path if scope == "run" else record.root / policy.FEEDBACK)
    lstat = os.lstat

    def denied(path, *args, **kwargs):
        if Path(path) == watched:
            raise PermissionError(13, "injected metadata failure", str(path))
        return lstat(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", denied)
        try:
            result = lifecycle.delete(PROJECT, scope=scope, ident=run if scope == "run" else TASK, by="fixture")
        except RecordUnreadable as escaped:
            pytest.fail(f"lifecycle.delete raised instead of answering: {escaped!r}")
    assert result["status"] == "incomplete", result


# ---- (a) grounding: expiry and the export reply now change with an unlistable tasks folder -----------------------

def test_a_expire_with_unlistable_tasks_folder_still_answers(record, monkeypatch):
    """(a) grounding, user-visible change: _expire_one catches OSError around _safe_tasks (lifecycle.py `tasks = ()`)
    so expiry of decisions, feedback, the export and sessions continues. After repair 1 the RecordUnreadable from
    record.tasks() escapes expire(); g6_workflow_export / g6_workflow_correct then answer `unreadable` before any
    other expiry runs (they answered `incomplete` / applied corrections before)."""
    run = started(record)
    assert hook(record, run).seq == 0
    with monkeypatch.context() as patch:
        unlistable(patch, record.root / "tasks")
        try:
            result = lifecycle.expire(PROJECT)
        except RecordUnreadable as escaped:
            pytest.fail(f"expire raised instead of answering: {escaped!r}")
    assert result["status"] in ("nothing", "expired"), result


def test_a_correct_with_unstatable_corrections_file_keeps_its_old_answer(record, monkeypatch):
    """(a) grounding, user-visible change (lifecycle.py apply_corrections `_fs_probe.exists(path)`): an unstatable
    corrections.json was `absent` (os.path.lexists); now OSError escapes apply_corrections, so g6_workflow_correct
    answers `incomplete` ("open or in use elsewhere"). Asserts the OLD answer: fails after repair 1 by design."""
    run = started(record)
    assert hook(record, run).seq == 0
    path = record.root / policy.CORRECTIONS
    path.write_text("{}", encoding="utf-8")
    lstat = os.lstat

    def denied(candidate, *args, **kwargs):
        if Path(candidate) == path:
            raise PermissionError(13, "injected metadata failure", str(candidate))
        return lstat(candidate, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", denied)
        try:
            result = lifecycle.apply_corrections(PROJECT)
        except OSError as escaped:
            pytest.fail(f"apply_corrections raised (MCP correct now answers incomplete): {escaped!r}")
    assert result["status"] == "absent", result


@pytest.mark.skipif(os.name != "nt", reason="Windows junction fixture")
def test_a_enrolment_with_dangling_store_link_is_not_enrolled(tmp_path, monkeypatch):
    """(a) grounding, user-visible change (improvement.py _enrolment `_fs_probe.is_file`): a dangling junction named
    store.jsonl was `not enrolled` (Path.is_file False); fs_probe follows the reparse point with os.stat and raises
    FileNotFoundError, which _standing does not catch, so improvement.check() answers missing=internal_error."""
    from g6.harness import improvement

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    workspace = improvement._workspace()
    workspace.mkdir(parents=True, exist_ok=True)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(workspace / "store.jsonl"), str(tmp_path / "gone")],
                   check=True, capture_output=True)
    try:
        found = improvement._enrolment()
    except OSError as escaped:
        pytest.fail(f"_enrolment raised: {escaped!r}")
    assert found is None


# ---- F2 (pre-existing): an unlistable sessions folder lets a deletion report `deleted` --------------------------

def _session_runs(record):
    document = json.loads(ss.session_path(record, SESSION).read_bytes())
    return [pair for pair in document["accounting"]["runs"]]


@pytest.mark.parametrize("fault", ["patched", "acl"])
def test_f2_delete_cannot_claim_deleted_while_sessions_folder_is_unlistable(record, monkeypatch, fault):
    """Claim 3 ("damaged-state deletion incomplete") and "UNREADABLE is never ABSENT" in a kept file: _session_paths
    (lifecycle.py) probes the sessions folder with fs_probe.is_dir, then lists it with Path.glob, which swallows
    PermissionError and yields nothing. An unlistable sessions folder is read as "no sessions", so the deletion
    reports `deleted` while the session state still names the deleted run."""
    if fault == "acl" and os.name != "nt":
        pytest.skip("Windows ACL fixture")
    first = started(record)
    gone = started(record, "second")
    assert hook(record, first).seq == 0
    assert hook(record, gone).seq == 1
    assert any(pair[1] == int(gone, 16) for pair in _session_runs(record))
    sessions = ss.session_path(record, SESSION).parent
    if fault == "patched":
        with monkeypatch.context() as patch:
            unlistable(patch, sessions)
            result = lifecycle.delete(PROJECT, scope="run", ident=gone, by="fixture")
    else:
        with list_denied(sessions):
            with pytest.raises(PermissionError):
                os.listdir(sessions)
            result = lifecycle.delete(PROJECT, scope="run", ident=gone, by="fixture")
    still_named = any(pair[1] == int(gone, 16) for pair in _session_runs(record))
    assert not (result["status"] == "deleted" and still_named), (result, _session_runs(record))
