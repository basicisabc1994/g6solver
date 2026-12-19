# SPDX-License-Identifier: Apache-2.0
"""Unknown is never absent; housekeeping and one bad item preserve the main answer."""
import errno
import json
import os
import stat
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import improvement
from g6.harness.workflow import evidence, lifecycle, policy, typed_writer as tw
from g6.harness.workflow._store import Chain
from g6.harness.workflow.record import ProjectRecord, project_id, workflow_source
from tests.workflow.kit import OTHER_TASK, PROJECT, T0, TASK, at, started

SESSION = "d" * 64
CODE = "G6_E_WORKFLOW_RECORD_UNREADABLE"


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setenv("G6_SELF_IMPROVEMENT", "on")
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


def dangling(patch, watched):
    """A named link with an absent target, injected at the OS boundary; no actual links or ACLs."""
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

    patch.setattr(os, "lstat", named)
    patch.setattr(os, "stat", followed)


def envelope(reply, code=CODE):
    assert {"completion_state", "warning_card", "evidence", "request_id", "run_id"} <= reply.keys()
    assert reply["completion_state"] == "qualified-draft"
    assert reply["warning_card"]["code"] == code


@pytest.mark.parametrize("fault", ["tasks", "bound", "sessions"])
@pytest.mark.parametrize("scope", ["run", "task"])
def test_row4_f1_f1b_f2_delete_answers_incomplete(record, monkeypatch, fault, scope):
    run = started(record)
    assert hook(record, run).seq == 0
    chain = record.run_chain(TASK, run).path
    before = chain.read_bytes()
    with monkeypatch.context() as patch:
        if fault == "tasks":
            unlistable(patch, record.root / "tasks")
        elif fault == "bound":
            unstatable(patch, record.annotation_chain(TASK).path if scope == "run"
                       else record.root / policy.FEEDBACK)
        else:
            unlistable(patch, record.root / policy.SESSIONS)
        result = lifecycle.delete(PROJECT, scope=scope, ident=run if scope == "run" else TASK, by="Ada")
    assert result["status"] == "incomplete"
    assert result["code"] == CODE
    envelope(result)
    if fault != "sessions":
        assert chain.read_bytes() == before


@pytest.mark.parametrize("fault", ["tasks", "bound", "sessions"])
def test_f1_f1b_f2_mcp_delete_keeps_envelope(tmp_path, monkeypatch, accepted_cloud_dialog, fault):
    pytest.importorskip("fastmcp")
    from g6.mcp import build_server
    from tests.workflow.kit import call

    repo = Path(__file__).resolve().parents[2]
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    record = ProjectRecord(project_id(repo))
    accepted_cloud_dialog(workflow_source(record.project), "openai:codex", text="workflow record")
    run = started(record)
    assert hook(record, run).seq == 0

    async def confirm(message, response_type, params, context):
        return {"confirm": "delete", "name": "Ada"}

    with monkeypatch.context() as patch:
        if fault == "bound":
            unstatable(patch, record.annotation_chain(TASK).path)
        else:
            unlistable(patch, record.root / ("tasks" if fault == "tasks" else policy.SESSIONS))
        reply = call(build_server(), "g6_workflow_delete", {"repo": str(repo), "scope": "run", "run": run},
                     handler=confirm)
    assert reply["result"]["status"] == "incomplete", reply
    assert reply["result"]["code"] == CODE
    envelope(reply)


def test_row5_expiry_counts_unknown_inventory_and_continues(record, monkeypatch):
    started(record)
    inspection = lifecycle.export(PROJECT, now=T0)
    with monkeypatch.context() as patch:
        unlistable(patch, record.root / "tasks")
        result = lifecycle.expire(PROJECT, now=T0 + timedelta(days=400))
    assert result["status"] == "expired"
    assert result["unknown"] >= 1 and result["warnings"]
    assert not inspection.exists()


def test_expiry_counts_unlistable_runs_and_continues(record, monkeypatch):
    run = started(record)
    inspection = lifecycle.export(PROJECT, now=T0)
    with monkeypatch.context() as patch:
        unlistable(patch, record.root / "tasks" / TASK / "runs")
        result = lifecycle.expire(PROJECT, now=T0 + timedelta(days=400))
    assert result["unknown"] >= 1 and result["warnings"]
    assert not inspection.exists()
    assert record.run_chain(TASK, run).path.exists()


@pytest.mark.parametrize("operation", ["export", "correct"])
def test_housekeeping_failure_does_not_replace_mcp_main_answer(tmp_path, monkeypatch, operation):
    from g6.mcp import workflow

    repo = Path(__file__).resolve().parents[2]
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    record = ProjectRecord(project_id(repo))
    record.root.mkdir(parents=True, exist_ok=True)
    expire = lifecycle.expire

    def housekeeping(project):
        with monkeypatch.context() as patch:
            unstatable(patch, record.root / policy.INSPECTION)
            return expire(project)

    monkeypatch.setattr(lifecycle, "expire", housekeeping)
    reply = getattr(workflow, operation)(str(repo))
    assert reply["result"]["status"] == ("written" if operation == "export" else "absent")


def test_row6_correct_keeps_unstatable_corrections(tmp_path, monkeypatch):
    from g6.mcp import workflow

    repo = Path(__file__).resolve().parents[2]
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    record = ProjectRecord(project_id(repo))
    record.root.mkdir(parents=True, exist_ok=True)
    path = record.root / policy.CORRECTIONS
    path.write_text("{}", encoding="utf-8")
    with monkeypatch.context() as patch:
        unstatable(patch, path)
        reply = workflow.correct(str(repo))
    assert reply["result"]["status"] == "incomplete"
    assert path.read_bytes() == b"{}"
    envelope(reply, "G6_E_WORKFLOW_RECORD")


@pytest.mark.parametrize("name,kind", [(policy.DECISIONS, "decisions"), (policy.FEEDBACK, "feedback")])
def test_row7_expiry_skips_unknown_file_and_processes_remaining(record, monkeypatch, name, kind):
    started(record)
    started(record, task=OTHER_TASK, origin="other")
    paths = [record.root / name, record.root / "tasks" / TASK / name,
             record.root / "tasks" / OTHER_TASK / name]
    for path in paths:
        Chain(path, head=True).append("fixture", "one", {"at": at()})
    before = paths[0].read_bytes()
    warnings = []
    with monkeypatch.context() as patch:
        unstatable(patch, paths[0])
        removed = lifecycle._expire_chain_files(record, name, kind, T0 + timedelta(days=400), warnings=warnings)
    assert removed == 2 and len(warnings) == 1
    assert paths[0].read_bytes() == before
    assert not any(path.exists() for path in paths[1:])


def test_row8_delete_with_unknown_inspection_is_incomplete(record, monkeypatch):
    run = started(record)
    path = lifecycle.export(PROJECT, now=T0)
    before = path.read_bytes()
    with monkeypatch.context() as patch:
        unstatable(patch, path)
        result = lifecycle.delete(PROJECT, scope="run", ident=run, by="Ada")
    assert result["status"] == "incomplete"
    envelope(result)
    assert path.read_bytes() == before


def frame_for(record, run):
    boundary = SimpleNamespace(record=record, task=TASK, run=run, session_id=SESSION, phase="unknown",
                               invocation_id="a" * 64)
    return SimpleNamespace(boundary=boundary)


def test_row9_broken_enrolment_has_specific_code_and_records_unknown(record, monkeypatch):
    run = started(record)
    with monkeypatch.context() as patch:
        dangling(patch, improvement._workspace() / "store.jsonl")
        found = improvement._standing(frame_for(record, run))
        result = improvement.check(frame_for(record, run))
    assert found["status"] == "stopped" and found["reason"] == "unknown"
    assert found["code"] == "G6_E_IMPROVEMENT_STORE_LINK_BROKEN"
    assert found["next_step"]
    assert result.status == "written", result
    assert result.code == found["code"] and result.next_step == found["next_step"]
    checked = [e for e in record.events() if e.kind == "improvement_checked"]
    assert len(checked) == 1 and checked[0].data["reason"] == "unknown"


def test_row10_dangling_state_stops_with_unknown_reason(record, monkeypatch):
    from g6.metaharness.api import confirmations_path, versions_path

    run = started(record)
    workspace = improvement._workspace()
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "store.jsonl").write_text("", encoding="utf-8")
    confirmation = confirmations_path(workspace)
    confirmation.parent.mkdir(parents=True, exist_ok=True)
    confirmation.write_text(json.dumps({"workflow_digest": "a" * 64}), encoding="utf-8")
    versions_path(workspace).parent.mkdir(parents=True, exist_ok=True)
    versions_path(workspace).write_text(json.dumps([[0, "a" * 64]]), encoding="utf-8")
    with monkeypatch.context() as patch:
        dangling(patch, improvement._State().path)
        result = improvement._standing(frame_for(record, run))
    assert result["status"] == "stopped" and result["reason"] == "unknown"
    assert "history" in result["why"]


@pytest.mark.parametrize("relative", ["conftest.py", "__init__.py", "helper.py"])
def test_row11_capture_lists_dangling_link_and_keeps_rest_identity(tmp_path, monkeypatch, relative):
    folder = tmp_path / "pkg" if relative == "__init__.py" else tmp_path
    folder.mkdir(exist_ok=True)
    file = folder / "test_example.py"
    file.write_text("import helper\n\ndef test_one():\n    assert True\n", encoding="utf-8")
    node = file.relative_to(tmp_path).as_posix() + "::test_one"
    before = evidence.capture_sources(tmp_path, [node])
    with monkeypatch.context() as patch:
        dangling(patch, folder / relative)
        capture = evidence.capture_sources(tmp_path, [node])
    assert capture[node] and capture[node] == before[node]
    assert {"path": (folder / relative).relative_to(tmp_path).as_posix(),
            "reason": "dangling link, not captured"} in capture.not_captured


def test_capture_withholds_when_link_own_metadata_is_unknown(tmp_path, monkeypatch):
    node = "test_example.py::test_one"
    (tmp_path / "test_example.py").write_text("def test_one():\n    assert True\n", encoding="utf-8")
    with monkeypatch.context() as patch:
        unstatable(patch, tmp_path / "conftest.py")
        assert evidence.capture_sources(tmp_path, [node])[node] == ""


def test_delete_in_use_run_is_incomplete_without_unreadable_code(record, monkeypatch):
    """An unlink failure says removal is blocked, not that the record cannot be read."""
    run = started(record)
    path = record.run_chain(TASK, run).path
    before = path.read_bytes()
    unlink = Path.unlink

    def blocked(candidate, *args, **kwargs):
        if candidate == path:
            raise PermissionError(errno.EACCES, "fixture file is in use")
        return unlink(candidate, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", blocked)
        result = lifecycle.delete(PROJECT, scope="run", ident=run, by="Ada", now=T0)
    assert result["status"] == "incomplete"
    assert result.get("code") != CODE
    assert result.get("warning_card", {}).get("code") != CODE
    assert path.read_bytes() == before


def test_inspection_metadata_cleanup_failure_keeps_corrections_answer(record, monkeypatch):
    started(record)
    with monkeypatch.context() as patch:
        unstatable(patch, record.root / policy.INSPECTION)
        result = lifecycle.apply_corrections(PROJECT, now=T0)
    assert result["status"] == "absent" and result["applied"] == 0
    assert result["problems"]  # The cleanup failure remains visible.


@pytest.mark.parametrize("member", ["path", "head"])
def test_dangling_history_with_complete_enrolment_stops_unknown(record, monkeypatch, member):
    """Exercise the state boundary after constructing both sibling metadata directories."""
    from g6.metaharness.api import confirmations_path, versions_path

    run = started(record)
    workspace = improvement._workspace()
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "store.jsonl").write_text("", encoding="utf-8")
    for path, body in ((confirmations_path(workspace), {"workflow_digest": "a" * 64}),
                       (versions_path(workspace), [[0, "a" * 64]])):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(body), encoding="utf-8")
    state = improvement._State()
    with monkeypatch.context() as patch:
        dangling(patch, getattr(state, member))
        result = improvement._standing(frame_for(record, run))
    assert result["status"] == "stopped" and result["reason"] == "unknown"
    assert result["code"] == "G6_E_IMPROVEMENT_STATE_UNREADABLE"
    assert "history" in result["why"] and result["next_step"]


def assert_expiry_part(warnings, name, relative):
    assert {"code": CODE,
            "message": "Part of expiry is unknown; the unreadable part was skipped.",
            "next_step": "Check access to the workflow record and retry expiry.",
            "part": {"name": name, "root": "workflow record", "path": relative}} in warnings
    for warning in warnings:
        path = Path(warning["part"]["path"])
        assert not path.is_absolute() and ".." not in path.parts and not path.drive


@pytest.mark.parametrize("fault,name,relative", [
    ("root", "record root", "."),
    ("tasks", "tasks dir", "tasks"),
    ("runs", "runs dir", f"tasks/{TASK}/runs"),
    ("run", "run file", None),
    ("annotations", "annotations file", f"tasks/{TASK}/{policy.ANNOTATIONS}"),
    ("sessions", "sessions dir", policy.SESSIONS),
    ("inspection", "inspection files", policy.INSPECTION),
    ("receipt-lock", "receipts file", policy.RECEIPTS),
    ("receipt-write", "receipts file", policy.RECEIPTS),
])
def test_expiry_skip_names_part(record, monkeypatch, fault, name, relative):
    run = started(record)
    assert hook(record, run).seq == 0
    lifecycle.export(PROJECT, now=T0)
    watched = {"root": record.root, "tasks": record.root / "tasks",
               "runs": record.root / "tasks" / TASK / "runs",
               "run": record.run_chain(TASK, run).path,
               "annotations": record.annotation_chain(TASK).path,
               "sessions": record.root / policy.SESSIONS,
               "inspection": record.root / policy.INSPECTION,
               "receipt-lock": record.root / (policy.RECEIPTS + policy.LOCK),
               "receipt-write": record.root / policy.RECEIPTS}[fault]
    replace = os.replace

    def denied_replace(source, destination, *args, **kwargs):
        if Path(destination) == watched:
            raise PermissionError(errno.EACCES, "injected receipt publication failure")
        return replace(source, destination, *args, **kwargs)

    with monkeypatch.context() as patch:
        if fault in ("tasks", "runs", "sessions"):
            unlistable(patch, watched)
        elif fault == "receipt-write":
            patch.setattr(os, "replace", denied_replace)
        else:
            unstatable(patch, watched)
        result = lifecycle.expire(PROJECT, now=T0 + timedelta(days=400))
    assert_expiry_part(result["warnings"], name, relative or f"tasks/{TASK}/runs/{run}{policy.RUN_SUFFIX}")
    if fault == "tasks":
        assert_expiry_part(result["warnings"], "session bindings", "tasks")


@pytest.mark.parametrize("name,kind", [(policy.DECISIONS, "decisions"), (policy.FEEDBACK, "feedback")])
@pytest.mark.parametrize("fault", ["metadata", "read", "unlink", "malformed"])
@pytest.mark.parametrize("scope", ["project", "task"])
def test_expiry_chain_skip_names_each_file(record, monkeypatch, name, kind, fault, scope):
    started(record)
    path = record.root / name if scope == "project" else record.root / "tasks" / TASK / name
    Chain(path, head=True).append("fixture", "one", {"at": at()})
    if fault == "malformed":
        path.write_text("invalid chain\n", encoding="utf-8")
    before = path.read_bytes()
    unlink, read_bytes = Path.unlink, Path.read_bytes

    def denied_unlink(candidate, *args, **kwargs):
        if candidate == path:
            raise PermissionError(errno.EACCES, "fixture file is in use")
        return unlink(candidate, *args, **kwargs)

    def denied_read(candidate):
        if candidate == path:
            raise PermissionError(errno.EACCES, "injected file read failure")
        return read_bytes(candidate)

    warnings = []
    with monkeypatch.context() as patch:
        if fault == "metadata":
            unstatable(patch, path)
        elif fault == "read":
            patch.setattr(Path, "read_bytes", denied_read)
        elif fault == "unlink":
            patch.setattr(Path, "unlink", denied_unlink)
        lifecycle._expire_chain_files(record, name, kind, T0 + timedelta(days=400), warnings=warnings)
    assert path.read_bytes() == before
    assert_expiry_part(warnings, f"{kind} file", path.relative_to(record.root).as_posix())


def test_expiry_chain_inventory_skip_names_tasks_dir(record, monkeypatch):
    started(record)
    warnings = []
    with monkeypatch.context() as patch:
        unlistable(patch, record.root / "tasks")
        lifecycle._expire_chain_files(record, policy.DECISIONS, "decisions", T0, warnings=warnings)
    assert_expiry_part(warnings, "tasks dir", "tasks")


@pytest.mark.parametrize("kind", ["run", "annotations", "inspection"])
def test_expiry_removal_skip_names_part(record, monkeypatch, kind):
    run = started(record)
    assert hook(record, run).seq == 0
    lifecycle.export(PROJECT, now=T0)
    path = {"run": record.run_chain(TASK, run).path,
            "annotations": record.annotation_chain(TASK).path,
            "inspection": record.root / policy.INSPECTION}[kind]
    if kind == "annotations":
        # Use the public correction writer to produce a schema-valid annotation.
        target = record.events(run=run)[0].event_id
        (record.root / policy.CORRECTIONS).write_text(json.dumps({
            "schema": lifecycle.CORRECTIONS_SCHEMA,
            "corrections": [{"target": target, "action": "annotate", "note": "old note", "by": "Ada"}]
        }), encoding="utf-8")
        assert lifecycle.apply_corrections(PROJECT, now=T0)["status"] == "applied"
    unlink = Path.unlink

    def denied(candidate, *args, **kwargs):
        if candidate == path:
            raise PermissionError(errno.EACCES, "fixture file is in use")
        return unlink(candidate, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", denied)
        result = lifecycle.expire(PROJECT, now=T0 + timedelta(days=400))
    name = {"run": "run file", "annotations": "annotations file",
            "inspection": "inspection files"}[kind]
    assert_expiry_part(result["warnings"], name, path.relative_to(record.root).as_posix())


def test_expiry_skips_receipts_when_a_real_acl_denies_the_lock(record):
    """LEAD NOTE (w4c fu5 ln4, lead ruling 2026-12-10): the receipt-lock case of test_expiry_skip_names_part under a
    real deny ACE on the test-owned lock file instead of a patched os.lstat; the ACE is always removed."""
    if os.name != "nt":
        pytest.skip("the deny ACE is set with icacls, which needs Windows")
    import subprocess

    run = started(record)
    assert hook(record, run).seq == 0
    lifecycle.export(PROJECT, now=T0)
    lock = record.root / (policy.RECEIPTS + policy.LOCK)
    assert lock.is_file()

    def files():
        return {path.relative_to(record.root).as_posix(): path.read_bytes()
                for path in record.root.rglob("*") if path.is_file()}

    # Not (R): it also denies READ_CONTROL, and under tmp_path's OWNER RIGHTS folder ACL icacls could not remove it.
    before, user = files(), os.environ["USERNAME"]
    try:
        denied = subprocess.run(["icacls", str(lock), "/deny", f"{user}:(RA,REA,RD)"], capture_output=True, text=True)
        assert denied.returncode == 0, denied.stdout + denied.stderr
        result = lifecycle.expire(PROJECT, now=T0 + timedelta(days=400))
    finally:
        subprocess.run(["icacls", str(lock), "/remove:d", user], capture_output=True, text=True)
    assert_expiry_part(result["warnings"], "receipts file", policy.RECEIPTS)
    assert result["status"] == "nothing" and result["removed"] == 0
    assert files() == before
