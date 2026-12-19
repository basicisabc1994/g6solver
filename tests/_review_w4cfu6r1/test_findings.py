# SPDX-License-Identifier: Apache-2.0
"""Review 1 of w4c fu6 (16f00ced..1243dbca): real files on disk, faults at the OS boundary only."""
import os
from datetime import timedelta

import pytest

from g6.harness.workflow import lifecycle, policy, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord, project_id
from tests.workflow.kit import T0, TASK, started

SESSION = "d" * 64
CODE = "G6_E_WORKFLOW_RECORD_UNREADABLE"
windows = pytest.mark.skipif(os.name != "nt", reason="Windows case-insensitive names and share modes")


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


def state_path(record):
    return record.root / policy.SESSIONS / (SESSION + policy.SESSION_STATE)


def store_view(record):
    """What the session store itself reads for SESSION (no injection; Windows finds names case-insensitively)."""
    from g6.harness.workflow.session_store import load_pair

    return load_pair(record, SESSION, TASK, cleanup=False)


def held_without_sharing(path):
    """A real Windows handle that shares nothing: the file is in use, its bytes are intact."""
    import _winapi

    return _winapi.CreateFile(str(path), _winapi.GENERIC_READ, 0, 0, _winapi.OPEN_EXISTING, 0, 0)


def upper_state(record):
    bound = started(record)
    assert hook(record, bound).seq == 0
    state = state_path(record)
    upper = state.with_name(SESSION.upper() + policy.SESSION_STATE)
    state.rename(upper)
    index, usage = store_view(record)
    assert index["session_id"] == SESSION and [TASK, int(bound, 16)] in usage["runs"]  # intact, live state
    return bound, upper


# -- (d) suspicion (b): an intact upper-case session state ------------------------------------------------------
@windows
def test_d_uppercase_session_state_does_not_block_an_unrelated_run_deletion(context):
    """fu6 lists the upper-case state under its exact spelling (lifecycle.py:401-402), then _check_session_deletion
    (:505/:514) re-reads it expecting that spelling inside the document (session_store._check_session:174), so an
    intact state the store reads every day becomes "Part of the record cannot be read" for EVERY run deletion,
    including a run that session never touched. At 16f00ced the same deletion completed."""
    _, record = context
    upper_state(record)
    other = started(record, origin="other")
    result = lifecycle.delete(record.project, scope="run", ident=other, by="Ada", now=T0)
    assert result.get("code") != CODE, result
    assert result["status"] == "deleted", result


@windows
def test_d_uppercase_session_state_deletion_of_its_run_can_finish(context):
    """The run the upper-case state names: 16f00ced answered "deleted" while the state kept naming it (suspicion b);
    1243dbca answers "cannot be read" on every retry, so the deletion can never finish although the state is intact."""
    _, record = context
    bound, upper = upper_state(record)
    results = []
    for _ in range(2):
        results.append(lifecycle.delete(record.project, scope="run", ident=bound, by="Ada", now=T0))
        if results[-1]["status"] == "deleted":
            break
    assert all(r.get("code") != CODE for r in results), results
    assert results[-1]["status"] == "deleted", results
    if upper.exists():
        assert all(pair[1] != int(bound, 16) for pair in store_view(record)[1]["runs"]), results


@windows
def test_d_one_session_spelled_two_ways_keeps_its_retained_state_on_expiry(context):
    """An obsolete legacy index left under the upper-case spelling beside the published lower-case state: fu6 lists
    the one session twice ("DDD.." and "ddd.."), and expiry judges the upper-case entry by the old legacy file's clock,
    outside the retained bindings (keyed by the lower-case id), then removes "DDD...state.json", which on Windows is
    the live, retained state. 16f00ced listed the session once and kept it."""
    _, record = context
    run = started(record)
    assert hook(record, run).seq == 0
    state = state_path(record)
    before = state.read_bytes()
    legacy = state.with_name(SESSION.upper() + policy.SESSION_SUFFIX)
    legacy.write_bytes(b"{}")
    old = (T0 - timedelta(days=400)).timestamp()
    os.utime(legacy, (old, old))
    result = lifecycle.expire(record.project, now=T0 + timedelta(days=10))
    assert state.exists(), result
    assert state.read_bytes() == before, result
    assert store_view(record)[0]["session_id"] == SESSION


@windows
def test_d_uppercase_task_folder_runs_are_not_reported_absent(context):
    """Sibling of suspicion (c) one level up: the writer and run_chain still reach an upper-case task folder (Windows
    looks names up case-insensitively), but ProjectRecord.tasks() (record.py:356) drops the name silently, so
    events() shows no run and expiry neither removes the past-period run nor warns."""
    from g6.harness.workflow.record import RecordUnreadable

    _, record = context
    run = started(record)
    expected = record.events()
    assert expected
    folder = record.root / "tasks" / TASK
    folder.rename(folder.with_name(TASK.upper()))
    path = record.run_chain(TASK, run).path
    assert path.exists() and record._read(record.run_chain(TASK, run)) == expected  # still the task's own run
    try:
        shown = record.events()
    except RecordUnreadable:
        shown = None  # unknown, and said so
    assert shown is None or shown == expected, shown
    result = lifecycle.expire(record.project, now=T0 + timedelta(days=policy.RETENTION_DAYS["events"] + 20))
    assert not path.exists() or result.get("warnings"), result


# -- (e) the correction: a refused receipts file ---------------------------------------------------------------
@pytest.mark.parametrize("fault", [pytest.param("in_use", marks=windows), "second_name"])
def test_e_unread_receipts_holding_a_due_row_are_not_reported_as_nothing(context, tmp_path, fault):
    """Nothing else is due, but receipts.jsonl holds a row past its 365-day period and cannot be read (a real
    non-sharing handle, or a real second name). The new `except _RemovalFailed` branch (lifecycle.py:997-1000) stays
    silent, so expiry answers exactly {"status": "nothing", "removed": 0}: an unread part reported as a clean pass.
    ea246537 named the receipts part."""
    _, record = context
    run = started(record)
    assert lifecycle.delete(record.project, scope="run", ident=run, by="Ada", now=T0)["status"] == "deleted"
    path = record.root / policy.RECEIPTS
    before = path.read_bytes()
    later = T0 + timedelta(days=policy.RETENTION_DAYS["receipts"] + 35)
    if fault == "in_use":
        import _winapi

        handle = held_without_sharing(path)
        release = lambda: _winapi.CloseHandle(handle)  # noqa: E731
    else:
        second = tmp_path / "receipts-second-name.jsonl"
        os.link(path, second)
        release = second.unlink
    try:
        result = lifecycle.expire(record.project, now=later)
    finally:
        release()
    assert path.read_bytes() == before  # the refusal still keeps the earlier lines
    assert any(w["part"]["path"] == policy.RECEIPTS for w in result.get("warnings", [])), result


def test_e_one_refused_receipts_file_is_one_unknown_part(context, tmp_path):
    """An old run is due and receipts.jsonl has a second name. The receipts part is refused once, but it is warned
    twice: lifecycle.py:999-1000 (the new branch, removed > 0) and again :1006-1007 when the expiry receipt cannot be
    written. The reply says two parts are unknown (unknown: 2). 16f00ced said one."""
    _, record = context
    due = started(record)
    gone = started(record, origin="gone")
    assert lifecycle.delete(record.project, scope="run", ident=gone, by="Ada", now=T0)["status"] == "deleted"
    path = record.root / policy.RECEIPTS
    before = path.read_bytes()
    second = tmp_path / "receipts-second-name.jsonl"
    os.link(path, second)
    later = T0 + timedelta(days=policy.RETENTION_DAYS["events"] + 20)
    try:
        result = lifecycle.expire(record.project, now=later)
    finally:
        second.unlink()
    assert not record.run_chain(TASK, due).path.exists() and result["removed"] >= 1, result
    assert path.read_bytes() == before and "receipt" not in result, result
    receipts = [w for w in result["warnings"] if w["part"]["path"] == policy.RECEIPTS]
    assert len(receipts) == 1, result
    assert result["unknown"] == len(result["warnings"]), result
