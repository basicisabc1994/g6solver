# SPDX-License-Identifier: Apache-2.0
"""Repair-1 completion: publication preserves expiry; withdrawal needs proven absence."""
import errno
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from g6.core.ledger import canonical
from g6.harness.workflow import _session_locks, _store, lifecycle, policy, session_store as ss, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord
from tests.workflow.kit import OTHER_TASK, PROJECT, TASK, event, started
from tests.workflow.test_session_store import deletion_disk as _deletion_disk
from tests.workflow.w5_contract_fixture import sample

SESSION = "a" * 64
deletion_disk = _deletion_disk


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def seed(record, legacy, clock):
    run = started(record)
    other = started(record, "other", task=OTHER_TASK)
    path = ss.session_path(record, SESSION)
    index = dict(schema=ss.SESSION_SCHEMA, session_id=SESSION, next_seq=7, current_task=TASK, closed=False)
    usage = dict(schema=ss.ACCOUNTING_SCHEMA, session_id=SESSION, event_count=7, new_bytes=123,
                 runs=[[TASK, int(run, 16)], [OTHER_TASK, int(other, 16)]])
    path.parent.mkdir(parents=True, exist_ok=True)
    if legacy:
        first, second = ss.legacy_paths(path, SESSION)
        first.write_text(canonical(index) + "\n", encoding="utf-8")
        second.write_text(canonical(usage) + "\n", encoding="utf-8")
        os.utime(first, ns=(clock, clock))
        os.utime(second, ns=(clock + 86400_000_000_000, clock + 86400_000_000_000))
    else:
        ss.write_state(path, index, usage)
        os.utime(path, ns=(clock, clock))
    return path, run, index, usage


@pytest.mark.parametrize("legacy", [True, False])
@pytest.mark.parametrize("expired", [True, False])
@pytest.mark.parametrize("operation", ["migration_first_write", "task_scrub", "run_scrub", "withdrawal",
                                       "ordinary_reservation", "close", "approval_publication"])
def test_existing_publications_preserve_expiry_clock(record, monkeypatch, legacy, expired, operation):
    # Resetting mtime at any publication would let an already-expired session survive this sweep.
    moment = datetime.now(UTC)
    original = moment - timedelta(days=400 if expired else 1)
    clock = int(original.timestamp()) * 1_000_000_000
    path, run, index, usage = seed(record, legacy, clock)
    representative, = lifecycle._session_paths(record)
    assert representative[1].stat().st_mtime_ns == clock
    replacements = []
    real_replace = os.replace

    def replace(source, destination):
        if Path(destination) == path:
            replacements.append(Path(destination))
        return real_replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", replace)
        if operation == "migration_first_write":
            ss.bind_current_task(record, SESSION, OTHER_TASK)
        elif operation in ("task_scrub", "run_scrub"):
            lifecycle._delete_sessions(record, "task" if operation == "task_scrub" else "run",
                                       TASK if operation == "task_scrub" else run)
        elif operation == "ordinary_reservation":
            assert ss.reserve_sequence(record, SESSION, TASK) == 7
        elif operation == "close":
            ss.close_session(record, SESSION, TASK)
        elif operation == "approval_publication":
            result = tw.append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown",
                                     data=dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person",
                                               result="approved", generation=0, approval_sha256="d" * 64))
            assert result.status == "written", result
        else:
            record.run_chain(TASK, run).path.unlink()
            own = event(run, "hook_observed", data={**sample("hook_observed"), "session_id": SESSION, "seq": 7})
            with _session_locks.session_gate(path, session=SESSION):
                tw._withdraw_reservation(record, own, index, usage)
    assert replacements == [path]
    assert path.stat().st_mtime_ns == clock
    assert all(not p.exists() for p in ss.legacy_paths(path, SESSION))
    representative, = lifecycle._session_paths(record)
    assert representative[1] == path and representative[1].stat().st_mtime_ns == clock
    # With no retained run facts, the real sweep must still expire the old session after publication.
    for task, number in usage["runs"]:
        record.run_chain(task, f"{number:032x}").path.unlink(missing_ok=True)
    lifecycle._expire_sessions(record, moment, {}, (lifecycle._session_times(record), moment))
    assert path.exists() is (not expired)


@pytest.mark.parametrize("error", [errno.ENOENT, errno.ENOTDIR, errno.EACCES])
def test_ordinary_append_stats_after_reservation_and_never_appends_on_unknown(record, monkeypatch, error):
    path, run, _, _ = seed(record, False, 1577836800_000_000_000)
    chain_path = record.run_chain(TASK, run).path
    real_reserve, real_stat, real_lstat = tw.reserve_sequence, os.stat, os.lstat
    stats, appends = [], []

    def status(candidate, *args, **kwargs):
        if Path(candidate) == chain_path:
            assert path.with_name(SESSION + policy.SESSION_WRITER) in _session_locks._locks.get()
            stats.append(error)
            raise OSError(error, "injected post-reservation run stat")
        return real_stat(candidate, *args, **kwargs)

    # LEAD NOTE 2026-12-10 (w4c fu4 r2, ruling A): the seam models os.lstat as it models os.stat.
    def lstatus(candidate, *args, **kwargs):
        if Path(candidate) == chain_path:
            return status(candidate, *args, **kwargs)
        return real_lstat(candidate, *args, **kwargs)

    def reserve(*args, **kwargs):
        seq = real_reserve(*args, **kwargs)
        monkeypatch.setattr(os, "stat", status)
        monkeypatch.setattr(os, "lstat", lstatus)
        return seq

    monkeypatch.setattr(tw, "reserve_sequence", reserve)
    monkeypatch.setattr(record, "append", lambda candidate: appends.append(candidate))
    result = tw.append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                             data=dict(event="prompt", input_schema="valid"))
    assert result.status == "missing"
    assert stats and appends == []
    assert result.missing == (("record_unreadable",) if error == errno.EACCES else ("envelope_invalid",))
    assert ss.load_session(record, SESSION, TASK)["next_seq"] == (8 if error == errno.EACCES else 7)
    assert path.stat().st_mtime_ns == 1577836800_000_000_000


@pytest.mark.parametrize("form", ["published", "legacy"])
def test_takes_back_reservation_when_the_stored_index_lacks_current_task(record, monkeypatch, form):
    """LEAD NOTE (fu4 repair 1 completion): the real-disk form of the units takes-back case. A stored session
    index without current_task (never set, or a legacy index) is refused by the decoder before any reservation:
    the published state is unknown (record_unreadable), the legacy index is session_invalid; no reservation, no
    event, no crash. Base 5045be8b also rejected the same legacy pair (session_invalid, no reservation, no event),
    so this is not a compatibility change; the units double's takes-back case needs a readable index."""
    run = started(record)
    path = ss.session_path(record, SESSION)
    index = dict(schema=ss.SESSION_SCHEMA, session_id=SESSION, next_seq=0, closed=False)
    usage = dict(schema=ss.ACCOUNTING_SCHEMA, session_id=SESSION, event_count=0, new_bytes=0, runs=[])
    path.parent.mkdir(parents=True, exist_ok=True)
    if form == "published":
        path.write_text(canonical(dict(schema=ss.STATE_SCHEMA, version=1, index=index, accounting=usage)) + "\n",
                        encoding="utf-8")
    else:
        first, second = ss.legacy_paths(path, SESSION)
        first.write_text(canonical(index) + "\n", encoding="utf-8")
        second.write_text(canonical(usage) + "\n", encoding="utf-8")
    chain = record.run_chain(TASK, run).path
    real_reserve, events, reserved = tw.reserve_sequence, [], []

    def reserve(*args, **kwargs):
        seq = real_reserve(*args, **kwargs)
        reserved.append(seq)
        chain.unlink()  # the run is removed after the reservation
        return seq

    monkeypatch.setattr(tw, "reserve_sequence", reserve)
    monkeypatch.setattr(record, "append", lambda candidate: events.append(candidate) or True)
    result = tw.append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                             data=dict(event="prompt", input_schema="valid"))
    assert result.status == "missing" and result.missing == (
        ("record_unreadable",) if form == "published" else ("session_invalid",)), result
    assert reserved == [] and events == []


def test_new_session_clock_starts_at_creation(record):
    before = datetime.now(UTC).timestamp()
    ss.reserve_sequence(record, SESSION, TASK)
    clock = ss.session_path(record, SESSION).stat().st_mtime
    assert before <= clock <= datetime.now(UTC).timestamp()


def test_legacy_scrub_passes_original_clock_to_publication(deletion_disk, monkeypatch):
    # Exercise the committed deletion fixture without changing its test or filesystem semantics.
    d = deletion_disk
    d.files[str(d.usage)] = json.dumps(dict(schema=ss.ACCOUNTING_SCHEMA, session_id=SESSION,
        event_count=7, new_bytes=123, runs=[[TASK, 1], [OTHER_TASK, 2]])).encode()
    clocks = []
    real_replace = _store._replace

    def replace(path, text):
        clocks.append(_store._rewrite_mtime.get())
        return real_replace(path, text)

    monkeypatch.setattr(_store, "_replace", replace)
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    assert clocks == [int(d.now.timestamp()) * 1_000_000_000]


@pytest.mark.parametrize("outcome", ["enoent", "enotdir", "eacces", "sharing", "unreadable", "corrupt",
                                     "with_event", "without_event"])
def test_withdrawal_requires_proven_event_absence(record, monkeypatch, outcome):
    path, run, index, usage = seed(record, False, 1577836800_000_000_000)
    own = event(run, "hook_observed", data={**sample("hook_observed"), "session_id": SESSION, "seq": 7})
    ss.reserve_sequence(record, SESSION, TASK, accounting={**usage, "event_count": 8})
    chain_path = record.run_chain(TASK, run).path
    if outcome == "with_event":
        assert record.append(own)
    elif outcome == "corrupt":
        chain_path.write_bytes(b"broken hash chain\n")
    before = path.read_bytes()
    clock = path.stat().st_mtime_ns
    stats = []
    append_attempts = []
    real_stat, real_lstat, real_read = os.stat, os.lstat, Path.read_bytes

    def status(candidate, *args, real=None, **kwargs):
        if Path(candidate) == chain_path:
            gate = path.with_name(SESSION + policy.SESSION_WRITER)
            assert gate in _session_locks._locks.get()
            stats.append(True)
            if outcome in ("enoent", "enotdir", "eacces", "sharing"):
                code = {"enoent": errno.ENOENT, "enotdir": errno.ENOTDIR,
                        "eacces": errno.EACCES, "sharing": errno.EBUSY}[outcome]
                raise OSError(code, "injected run stat failure")
        return (real or real_stat)(candidate, *args, **kwargs)

    # LEAD NOTE 2026-12-10 (w4c fu4 r2, ruling A): the seam models os.lstat as it models os.stat.
    def lstatus(candidate, *args, **kwargs):
        return status(candidate, *args, real=real_lstat, **kwargs)

    def read(candidate, *args, **kwargs):
        if candidate == chain_path and outcome == "unreadable":
            raise PermissionError(errno.EACCES, "injected read failure")
        return real_read(candidate, *args, **kwargs)

    monkeypatch.setattr(os, "stat", status)
    monkeypatch.setattr(os, "lstat", lstatus)
    monkeypatch.setattr(Path, "read_bytes", read)
    monkeypatch.setattr(record, "append", lambda candidate: append_attempts.append(candidate))
    with _session_locks.session_gate(path, session=SESSION):
        if outcome in ("eacces", "sharing", "unreadable", "corrupt"):
            with pytest.raises(_store.RecordUnreadable) as error:
                tw._withdraw_reservation(record, own, index, usage)
            assert error.value.code == "G6_E_WORKFLOW_RECORD_UNREADABLE"
        else:
            tw._withdraw_reservation(record, own, index, usage)
    assert stats, "withdrawal must explicitly stat the run under the writer gate"
    assert append_attempts == []
    if outcome in ("enoent", "enotdir", "without_event"):
        assert ss.load_session(record, SESSION, TASK)["next_seq"] == 7
    else:
        assert path.read_bytes() == before
        assert ss.load_session(record, SESSION, TASK)["next_seq"] == 8
    assert path.stat().st_mtime_ns == clock
