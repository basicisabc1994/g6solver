# SPDX-License-Identifier: Apache-2.0
"""Refused approval restore journals survive faults, process cuts and Windows readers."""
import os
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow._store import RecordUnreadable
from g6.harness.workflow.record import EventRefused, ProjectRecord
from g6.harness.workflow.session_store import load_accounting, load_session, session_path
from g6.harness.workflow.typed_writer import append_typed
from tests.workflow.kit import PROJECT, TASK, started

SESSION = "d" * 64
STEPS = ("marker", "aside", "accounting", "index", "aside_cleanup", "marker_cleanup")
APPROVAL = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result="approved",
                generation=0, approval_sha256="a" * 64)


class Crash(BaseException):
    """A process cut bypasses ordinary rollback."""


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def hook(record, run):
    return append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                        data=dict(event="prompt", input_schema="valid"))


def pair(record):
    index = session_path(record, SESSION)
    return index, index.with_name(SESSION + policy.SESSION_ACCOUNTING)


def snapshot(record):
    return tuple(p.read_bytes() if p.exists() else None for p in pair(record))


def pending(record):
    index, _ = pair(record)
    return [p for p in index.parent.iterdir() if ".withdraw-" in p.name or ".restore-intent" in p.name]


def install_fault(patch, record, step, mode, holders=()):
    index, accounting = pair(record)
    marker = index.with_name(index.name + ".restore-intent")
    real_open, real_replace, real_unlink, real_fsync = os.open, os.replace, Path.unlink, os.fsync
    reserved, handles, seen = [], [], []
    active = False

    def trigger(stage, operation):
        if not active or stage != step or seen:
            return operation()
        seen.append(stage)
        if stage != "marker":
            if not marker.exists():
                seen.append("unfenced")  # An assertion inside append_typed could otherwise be swallowed.
            assert marker.exists(), "session mutation has no durable restore intent"
            for read in (lambda: load_session(record, SESSION, TASK), lambda: load_accounting(record, SESSION)):
                with pytest.raises(RecordUnreadable):
                    read()
        for name in holders:
            path = {"index": index, "accounting": accounting}.get(name)
            if name == "aside":
                path = next((p for p in pending(record) if p.name.endswith(policy.PART)
                             and p.read_bytes() == reserved[0][0]), None)
            if path is not None and path.exists():
                handles.append(path.open("rb"))
        if mode == "crash":
            operation()
            raise Crash
        raise PermissionError("injected restore fault")

    def opened(path, flags, *args, **kwargs):
        if Path(path) == marker and mode != "crash":
            return trigger("marker", lambda: real_open(path, flags, *args, **kwargs))
        return real_open(path, flags, *args, **kwargs)

    def synced(fd):
        value = real_fsync(fd)
        if active and mode == "crash" and step == "marker" and marker.exists() and not seen:
            seen.append("marker")
            with pytest.raises(RecordUnreadable):
                load_accounting(record, SESSION)
            raise Crash
        return value

    def replaced(source, destination, *args, **kwargs):
        stage = ("aside" if Path(source) == index else "accounting" if Path(destination) == accounting
                 else "index" if Path(destination) == index else "other")
        return trigger(stage, lambda: real_replace(source, destination, *args, **kwargs))

    def unlinked(path, *args, **kwargs):
        stage = "other"
        if active:
            if path == marker:
                stage = "marker_cleanup"
            elif ".withdraw-" in path.name and path.read_bytes() == reserved[0][0]:
                stage = "aside_cleanup"
        return trigger(stage, lambda: real_unlink(path, *args, **kwargs))

    def refuse(candidate):
        nonlocal active
        reserved.append(snapshot(record))
        active = True
        raise EventRefused("clean refusal")

    patch.setattr(record, "append", refuse)
    patch.setattr(os, "open", opened)
    patch.setattr(os, "fsync", synced)
    patch.setattr(os, "replace", replaced)
    patch.setattr(Path, "unlink", unlinked)
    return reserved, handles, seen


@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize("mode", ["fault", "crash"])
def test_every_restore_boundary_recovers_a_whole_pair(record, monkeypatch, step, mode):
    run = started(record)
    assert hook(record, run).status == "written"
    before = snapshot(record)
    with monkeypatch.context() as patch:
        reserved, handles, seen = install_fault(patch, record, step, mode)
        try:
            result = append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown",
                                  occurrence_id="f" * 64, data=APPROVAL)
            assert mode == "fault", result
        except Crash:
            assert mode == "crash"
    assert not handles
    assert seen == [step]
    load_session(record, SESSION, TASK)
    load_accounting(record, SESSION)
    assert snapshot(record) in (before, reserved[0])
    assert pending(record) == []
    assert hook(record, run).status == "written"
    closed = append_typed(record, TASK, run, "session_close", session_id=SESSION, phase="unknown",
                          data=dict(turn_count=0, entry_count=0, event_count=3, inventories_complete=True,
                                    meter_complete=True, end="normal"))
    assert closed.status == "written", closed


@pytest.mark.skipif(os.name != "nt", reason="Windows reader sharing violations")
@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize("holders", [("index",), ("accounting",), ("index", "accounting"), ("aside", "index")])
def test_held_files_hide_unresolved_pair_and_recover(record, monkeypatch, step, holders):
    run = started(record)
    assert hook(record, run).status == "written"
    before = snapshot(record)
    handles = []
    try:
        with monkeypatch.context() as patch:
            reserved, handles, seen = install_fault(patch, record, step, "fault", holders)
            result = append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown",
                                  occurrence_id="f" * 64, data=APPROVAL)
        assert seen == [step]
        assert result.status == "missing"
        if pending(record):
            for path in pending(record):
                if path.is_file():
                    handles.append(path.open("rb"))
            for read in (lambda: load_session(record, SESSION, TASK), lambda: load_accounting(record, SESSION)):
                with pytest.raises(RecordUnreadable):
                    read()
            blocked = hook(record, run)
            assert blocked.status == "missing" and blocked.missing == ("record_unreadable",)
    finally:
        for handle in handles:
            handle.close()
    load_accounting(record, SESSION)
    assert snapshot(record) in (before, reserved[0])
    assert pending(record) == []
    assert hook(record, run).status == "written"
    assert append_typed(record, TASK, run, "session_close", session_id=SESSION, phase="unknown",
                        data=dict(turn_count=0, entry_count=0, event_count=3, inventories_complete=True,
                                  meter_complete=True, end="normal")).status == "written"


@pytest.mark.parametrize("operation", ["delete", "expire"])
def test_lifecycle_removes_stranded_restore_ownership(record, monkeypatch, operation):
    run = started(record)
    assert hook(record, run).status == "written"
    with monkeypatch.context() as patch:
        install_fault(patch, record, "aside", "crash")
        with pytest.raises(Crash):
            append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown",
                         occurrence_id="f" * 64, data=APPROVAL)
    assert pending(record)
    if operation == "delete":
        assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    else:
        old = datetime.now(UTC) - timedelta(days=200)
        for path in pair(record) + tuple(pending(record)):
            if path.exists():
                os.utime(path, (old.timestamp(), old.timestamp()))
        lifecycle.expire(PROJECT, now=datetime.now(UTC) + timedelta(days=400))
    assert pending(record) == []
    assert not any(TASK.encode() in p.read_bytes() for p in pair(record) if p.exists())


def test_intent_is_exclusive_synced_and_binds_exact_pair_before_move(record, monkeypatch):
    run = started(record)
    assert hook(record, run).status == "written"
    before = snapshot(record)
    index, _ = pair(record)
    marker = index.with_name(index.name + ".restore-intent")
    real_open, real_fsync, real_replace = os.open, os.fsync, os.replace
    flags_seen, synced, reserved, checked = [], [], [], []

    def opened(path, flags, *args, **kwargs):
        if Path(path) == marker:
            flags_seen.append(flags)
        return real_open(path, flags, *args, **kwargs)

    def fsync(fd):
        real_fsync(fd)
        if flags_seen and marker.exists():
            synced.append(True)

    def replace(source, destination, *args, **kwargs):
        if Path(source) == index:
            # This observation is asserted outside append_typed, which deliberately catches ordinary failures.
            checked.append((marker.exists(), bool(synced)))
            if marker.exists():
                body = json.loads(marker.read_bytes())
                checked.append(body["task"] == TASK and body["session"] == SESSION)
                checked.append([item["sha256"] for item in body["prior"]]
                               == [hashlib.sha256(data).hexdigest() for data in before])
                checked.append([item["sha256"] for item in body["reserved"]]
                               == [hashlib.sha256(data).hexdigest() for data in reserved[0]])
        return real_replace(source, destination, *args, **kwargs)

    def refuse(candidate):
        reserved.append(snapshot(record))
        raise EventRefused("clean refusal")

    with monkeypatch.context() as patch:
        patch.setattr(os, "open", opened)
        patch.setattr(os, "fsync", fsync)
        patch.setattr(os, "replace", replace)
        patch.setattr(record, "append", refuse)
        append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown", data=APPROVAL)
    assert len(flags_seen) == 1 and flags_seen[0] & os.O_EXCL
    assert checked == [(True, True), True, True, True]
    assert snapshot(record) == before and pending(record) == []


def test_marker_sync_failure_leaves_the_exact_reservation_and_no_intent(record, monkeypatch):
    run = started(record)
    assert hook(record, run).status == "written"
    index, _ = pair(record)
    marker = index.with_name(index.name + ".restore-intent")
    reserved, fired = [], []
    fsync = os.fsync

    def fail(fd):
        if reserved and marker.exists() and not fired:
            fired.append(True)
            raise OSError("intent sync failed")
        return fsync(fd)

    def refuse(candidate):
        reserved.append(snapshot(record))
        raise EventRefused("clean refusal")

    with monkeypatch.context() as patch:
        patch.setattr(record, "append", refuse)
        patch.setattr(os, "fsync", fail)
        result = append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown", data=APPROVAL)
    assert fired == [True]
    assert result.missing == ("record_unreadable",)
    assert snapshot(record) == reserved[0] and pending(record) == []
    assert hook(record, run).status == "written"


@pytest.mark.parametrize("damage", ["digest", "aside", "aside_type"])
def test_damaged_intent_exposes_unknown_until_valid_recovery_material_returns(record, monkeypatch, damage):
    run = started(record)
    assert hook(record, run).status == "written"
    before = snapshot(record)
    with monkeypatch.context() as patch:
        reserved, _, _ = install_fault(patch, record, "accounting", "crash")
        with pytest.raises(Crash):
            append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown", data=APPROVAL)
    index, _ = pair(record)
    marker = index.with_name(index.name + ".restore-intent")
    valid = marker.read_bytes()
    damaged = json.loads(valid)
    if damage == "digest":
        damaged["prior"][0]["sha256"] = "0" * 64
    elif damage == "aside":
        damaged["asides"][0] = "../foreign.part"
    else:
        damaged["asides"][0] = 7
    marker.write_text(json.dumps(damaged), encoding="utf-8")
    mixed = snapshot(record)
    for read in (lambda: load_session(record, SESSION, TASK), lambda: load_accounting(record, SESSION)):
        with pytest.raises(RecordUnreadable):
            read()
    result = hook(record, run)
    assert result.status == "missing" and result.missing == ("record_unreadable",)
    assert snapshot(record) == mixed
    marker.write_bytes(valid)
    load_session(record, SESSION, TASK)
    assert snapshot(record) in (before, reserved[0]) and pending(record) == []
    assert hook(record, run).status == "written"
