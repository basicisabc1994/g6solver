# SPDX-License-Identifier: Apache-2.0
"""fu6 repair 2: one disk spelling, conservative expiry, one warning per part."""
import errno
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from g6.harness.workflow import lifecycle, policy, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord, project_id
from g6.harness.workflow.session_store import load_pair
from tests.workflow.kit import T0, TASK, started

SESSION = "d" * 64
windows = pytest.mark.skipif(os.name != "nt", reason="Windows case-insensitive names")


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    repo = tmp_path / "repo"
    repo.mkdir()
    record = ProjectRecord(project_id(repo))
    record.root.mkdir(parents=True, exist_ok=True)
    return record


def session_run(record):
    run = started(record)
    assert tw.append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                           data=dict(event="prompt", input_schema="valid")).seq == 0
    return run, record.root / policy.SESSIONS / (SESSION + policy.SESSION_STATE)


def mixed(value):
    result = []
    upper = True
    for char in value:
        if char.isalpha():
            char = char.upper() if upper else char
            upper = not upper
        result.append(char)
    return "".join(result)


@windows
def test_mixed_session_id_deletion_finishes(context):
    run, state = session_run(context)
    state.rename(state.with_name(mixed(SESSION) + policy.SESSION_STATE))
    result = lifecycle.delete(context.project, scope="run", ident=run, by="Ada", now=T0)
    assert result["status"] == "deleted", result
    assert not state.exists() or load_pair(context, SESSION, TASK, cleanup=False)[1]["runs"] == []


@windows
def test_mixed_run_id_is_listed_once_read_and_expired(context):
    run = started(context)
    expected = context.events()
    path = context.run_chain(TASK, run).path
    disk = path.with_name(mixed(run) + policy.RUN_SUFFIX)
    path.rename(disk)
    assert context.runs(TASK) == (mixed(run),)
    assert context.events(run=run.upper()) == expected
    result = lifecycle.expire(context.project, now=T0 + timedelta(days=400))
    assert not disk.exists() and result["removed"] >= 1, result


@windows
@pytest.mark.parametrize("published_upper", [False, True])
def test_two_session_spellings_use_published_clock_and_retained_binding(context, published_upper):
    _, state = session_run(context)
    disk_session = mixed(SESSION) if published_upper else SESSION
    disk = state.with_name(disk_session + policy.SESSION_STATE)
    state.rename(disk)
    legacy_session = SESSION if published_upper else mixed(SESSION)
    legacy = state.with_name(legacy_session + policy.SESSION_SUFFIX)
    legacy.write_bytes(b"{}")
    old = (T0 - timedelta(days=400)).timestamp()
    os.utime(legacy, (old, old))
    before = disk.read_bytes()
    assert lifecycle._session_paths(context) == [(disk_session, disk)]
    result = lifecycle.expire(context.project, now=T0 + timedelta(days=10))
    assert disk.exists() and disk.read_bytes() == before, result
    assert load_pair(context, mixed(SESSION), TASK, cleanup=False)[0]["session_id"] == SESSION


@windows
def test_run_deletion_receipt_uses_on_disk_case(context):
    from g6.core.cloud_consent import sha256

    run = started(context)
    path = context.run_chain(TASK, run).path
    disk_id = mixed(run)
    path.rename(path.with_name(disk_id + policy.RUN_SUFFIX))
    result = lifecycle.delete(context.project, scope="run", ident=run.upper(), by="Ada", now=T0)
    assert result["status"] == "deleted", result
    assert result["receipt"]["scope_id_sha256"] == sha256(os.path.normcase(disk_id)), result


@pytest.mark.parametrize("door", ["lifecycle", "mcp"])
def test_unread_second_name_receipts_warn_without_private_text(context, tmp_path, monkeypatch, door):
    from g6.mcp import workflow

    run = started(context)
    assert lifecycle.delete(context.project, scope="run", ident=run, by="Ada", now=T0)["status"] == "deleted"
    path = context.root / policy.RECEIPTS
    before = path.read_bytes()
    second = tmp_path / "second.jsonl"
    os.link(path, second)
    original = os.open

    def failed(name, *args, **kwargs):
        if Path(name) == path:
            raise PermissionError(errno.EACCES, "private receipt failure")
        return original(name, *args, **kwargs)

    later = T0 + timedelta(days=400)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(os, "open", failed)
            # A real unreadable OS read, rather than a replacement reader result.
            original_io = __import__("io").open

            def failed_io(name, *args, **kwargs):
                if isinstance(name, (str, os.PathLike)) and Path(name) == path:
                    raise PermissionError(errno.EACCES, "private receipt failure")
                return original_io(name, *args, **kwargs)

            patch.setattr(__import__("io"), "open", failed_io)
            result = (lifecycle.expire(context.project, now=later) if door == "lifecycle"
                      else workflow._expiry(context.project))
        assert result["unknown"] == 1, result
        assert result["warnings"][0]["part"]["path"] == policy.RECEIPTS
        assert "private" not in json.dumps(result) and str(context.root) not in json.dumps(result)
        assert path.read_bytes() == before
    finally:
        second.unlink()


@pytest.mark.parametrize("door", ["delete", "expire"])
def test_lstat_unknown_deletes_nothing_and_never_reports_absent(context, monkeypatch, door):
    run, state = session_run(context)
    run_path = context.run_chain(TASK, run).path
    before = {path: path.read_bytes() for path in (state, run_path)}
    original = os.lstat

    def failed(path, *args, **kwargs):
        if Path(path) == state:
            raise OSError(errno.EIO, "private name failure")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", failed)
        result = (lifecycle.delete(context.project, scope="run", ident=run, by="Ada", now=T0)
                  if door == "delete" else lifecycle.expire(context.project, now=T0 + timedelta(days=400)))
    assert result["removed"] == 0, result
    assert all(path.exists() and path.read_bytes() == content for path, content in before.items()), result
    if door == "delete":
        assert result["status"] == "incomplete", result
    else:
        assert result.get("unknown", 0) >= 1, result
    assert "no such" not in json.dumps(result) and "absent" not in json.dumps(result)


@pytest.mark.parametrize("door", ["lifecycle", "mcp"])
def test_noop_expiry_beside_second_name_receipts_is_exactly_quiet(context, tmp_path, door):
    from g6.mcp import workflow

    moment = datetime.now(UTC)
    run = started(context, days=(moment - T0).total_seconds() / 86400)
    assert lifecycle.delete(context.project, scope="run", ident=run, by="Ada", now=moment)["status"] == "deleted"
    path = context.root / policy.RECEIPTS
    before = path.read_bytes()
    second = tmp_path / "second.jsonl"
    os.link(path, second)
    try:
        result = (lifecycle.expire(context.project, now=moment) if door == "lifecycle"
                  else workflow._expiry(context.project))
        assert result == {"status": "nothing", "removed": 0}
        assert path.read_bytes() == before
    finally:
        second.unlink()

@pytest.mark.parametrize("door", ["lifecycle", "mcp"])
def test_due_second_name_receipts_keep_every_byte(context, tmp_path, monkeypatch, door):
    from g6.mcp import workflow

    run = started(context)
    assert lifecycle.delete(context.project, scope="run", ident=run, by="Ada", now=T0)["status"] == "deleted"
    path = context.root / policy.RECEIPTS
    before = path.read_bytes()
    second = tmp_path / "due-second.jsonl"
    os.link(path, second)
    later = T0 + timedelta(days=400)
    monkeypatch.setattr(lifecycle, "_now", lambda now: now or later)
    try:
        result = (lifecycle.expire(context.project, now=later) if door == "lifecycle"
                  else workflow._expiry(context.project))
        assert path.read_bytes() == second.read_bytes() == before
        assert result["unknown"] == 1, result
        assert result["warnings"][0]["part"]["path"] == policy.RECEIPTS
    finally:
        second.unlink()


@pytest.mark.parametrize("door", ["delete", "expire"])
def test_not_plain_receipt_temp_is_never_truncated(context, tmp_path, door):
    due = started(context)
    gone = started(context, origin="gone")
    assert lifecycle.delete(context.project, scope="run", ident=gone, by="Ada", now=T0)["status"] == "deleted"
    path = context.root / policy.RECEIPTS
    before = path.read_bytes()
    part = path.with_name(path.name + policy.PART)
    part.write_bytes(b"private receipt temporary bytes\n")
    second = tmp_path / "temp-second.jsonl"
    os.link(part, second)
    try:
        result = (lifecycle.delete(context.project, scope="run", ident=due, by="Ada", now=T0)
                  if door == "delete" else lifecycle.expire(context.project, now=T0 + timedelta(days=400)))
        assert part.read_bytes() == second.read_bytes() == b"private receipt temporary bytes\n"
        assert path.read_bytes() == before
        assert any(w["part"]["path"] == policy.RECEIPTS for w in result["warnings"]), result
        assert "private" not in json.dumps(result) and str(context.root) not in json.dumps(result)
        if door == "delete":
            assert result["status"] == "incomplete" and result["removed"] == 0, result
    finally:
        second.unlink()

def test_unrelated_state_unknown_lstat_keeps_run_then_readable_retry_deletes(context, monkeypatch):
    from tests.workflow.kit import OTHER_TASK

    run, state = session_run(context)
    unrelated_run = started(context, origin="unrelated", task=OTHER_TASK)
    unrelated_session = "e" * 64
    assert tw.append_typed(context, OTHER_TASK, unrelated_run, "hook_observed",
                           session_id=unrelated_session, phase="unknown",
                           data=dict(event="prompt", input_schema="valid")).seq == 0
    unrelated = context.root / policy.SESSIONS / (unrelated_session + policy.SESSION_STATE)
    chain = context.run_chain(TASK, run).path
    other_chain = context.run_chain(OTHER_TASK, unrelated_run).path
    before = {path: path.read_bytes() for path in (chain, state, unrelated, other_chain)}
    original = os.lstat

    def denied(candidate, *args, **kwargs):
        if Path(candidate) == unrelated:
            raise OSError(errno.EIO, "private unrelated metadata failure")
        return original(candidate, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", denied)
        blocked = lifecycle.delete(context.project, scope="run", ident=run, by="Ada", now=T0)
    assert blocked["removed"] == 0, blocked
    assert blocked["status"] == "incomplete", blocked
    assert blocked["code"] == "G6_E_WORKFLOW_RECORD_UNREADABLE", blocked
    assert all(path.exists() and path.read_bytes() == body for path, body in before.items())
    assert "session" in blocked["why"].lower() and "cannot be checked" in blocked["why"].lower()
    assert "ask again" in blocked["why"].lower() or "retry" in blocked["why"].lower()
    assert "private unrelated" not in json.dumps(blocked)
    completed = lifecycle.delete(context.project, scope="run", ident=run, by="Ada", now=T0)
    assert completed["status"] == "deleted", completed
    assert not chain.exists()
    assert unrelated.read_bytes() == before[unrelated]
    assert other_chain.read_bytes() == before[other_chain]


@windows
@pytest.mark.parametrize("kind", ["approved", "declined", "invalid", "missing"])
def test_unstatable_hinted_chain_spelling_is_unknown(context, monkeypatch, kind):
    from g6.harness.workflow.session_store import load_session, session_path

    class Cut(BaseException):
        pass

    run, _ = session_run(context)
    approval_run = started(context, "approval")
    chain = context.run_chain(TASK, approval_run).path
    state = session_path(context, SESSION)
    real_replace = os.replace

    def cut(source, destination, *args, **kwargs):
        if Path(destination) == state and b"candidate_approval" in chain.read_bytes():
            raise Cut()
        return real_replace(source, destination, *args, **kwargs)

    data = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result=kind, generation=0)
    if kind == "approved":
        data["approval_sha256"] = "a" * 64
    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", cut)
        with pytest.raises(Cut):
            tw.append_typed(context, TASK, approval_run, "candidate_approval", session_id=SESSION,
                            phase="unknown", occurrence_id="f" * 64, data=data)
    assert load_session(context, SESSION, TASK)["next_seq"] == 1
    before = {path: path.read_bytes() for path in (state, chain, context.run_chain(TASK, run).path)}
    with monkeypatch.context() as patch:
        _unstatable_spelling(patch, chain)
        held = tw.append_typed(context, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                               data=dict(event="prompt", input_schema="valid"))
    assert held.missing == ("record_unreadable",), held
    assert all(path.read_bytes() == body for path, body in before.items())
    later = tw.append_typed(context, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                            data=dict(event="prompt", input_schema="valid"))
    assert later.status == "written" and later.seq == 2, later
    positions = [event.data["seq"] for event in context.events() if event.data.get("session_id") == SESSION]
    assert sorted(positions) == [0, 1, 2]


def _unstatable_spelling(patch, path):
    """Fail the two OS probes used by the review's ACL fixture, without changing ACLs."""
    real_lstat, real_listdir = os.lstat, os.listdir

    def lstat(candidate, *args, **kwargs):
        if Path(candidate) == path:
            raise PermissionError(errno.EACCES, "private name failure")
        return real_lstat(candidate, *args, **kwargs)

    def listdir(folder):
        if Path(folder) == path.parent:
            raise PermissionError(errno.EACCES, "private listing failure")
        return real_listdir(folder)

    patch.setattr(os, "lstat", lstat)
    patch.setattr(os, "listdir", listdir)


@windows
def test_unstatable_session_spelling_is_unknown(context, monkeypatch):
    run, state = session_run(context)
    assert tw.append_typed(context, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                           data=dict(event="prompt", input_schema="valid")).seq == 1
    chain = context.run_chain(TASK, run).path
    before = {path: path.read_bytes() for path in (state, chain)}
    with monkeypatch.context() as patch:
        _unstatable_spelling(patch, state)
        held = tw.append_typed(context, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                               data=dict(event="prompt", input_schema="valid"))
    assert held.missing == ("record_unreadable",), held
    assert all(path.read_bytes() == body for path, body in before.items())
    later = tw.append_typed(context, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                            data=dict(event="prompt", input_schema="valid"))
    assert later.status == "written" and later.seq == 2, later

