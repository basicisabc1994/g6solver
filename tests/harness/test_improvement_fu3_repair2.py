# SPDX-License-Identifier: Apache-2.0
"""Approval settlement compares bodies and restores a session pair whole or keeps it whole.

LEAD NOTE 2026-12-09 (w4c fu3 r2, ruling 1): five cases are PRESERVATION CONTROLS, not repair evidence; they
pass at the base (a2c181e1) by design: test_same_id_same_body_keeps_reserved_position,
test_clean_refusal_restores_exact_prior_pair[absent, index_only, both] and
test_held_accounting_keeps_exact_reserved_pair[both]. The repair's evidence is the other fourteen cases, which
fail at the base.
"""
import os
from pathlib import Path

import pytest

from g6.harness.workflow import policy
from g6.harness.workflow._store import RecordUnreadable, _settlement_seen, _settling
from g6.harness.workflow.record import EventRefused, ProjectRecord
from g6.harness.workflow.session_store import load_accounting, load_session, session_path
from g6.harness.workflow.typed_writer import append_typed
from tests.workflow.kit import PROJECT, TASK, started

SESSION, PEER, OCCURRENCE = "d" * 64, "e" * 64, "f" * 64
APPROVAL = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result="approved",
                generation=0, approval_sha256="a" * 64)


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def approval(record, run, session=SESSION):
    return append_typed(record, TASK, run, "candidate_approval", session_id=session, phase="unknown",
                        occurrence_id=OCCURRENCE, data=APPROVAL)


def hook(record, run):
    return append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                        data=dict(event="prompt", input_schema="valid"))


def files(record):
    index = session_path(record, SESSION)
    return index, index.with_name(SESSION + policy.SESSION_ACCOUNTING)


def snapshot(record):
    return tuple(path.read_bytes() if path.exists() else None for path in files(record))


def assert_next_write(record, run, seq):
    assert _settling.get() is False and _settlement_seen.get() is None
    assert load_session(record, SESSION, TASK)["next_seq"] == seq
    assert load_accounting(record, SESSION)["event_count"] == seq
    result = hook(record, run)
    assert result.status == "written" and result.seq == seq, result
    assert load_accounting(record, SESSION)["event_count"] == seq + 1


def test_same_id_different_body_withdraws_and_close_is_complete(record, monkeypatch):
    run = started(record)
    assert hook(record, run).status == "written"
    before = snapshot(record)
    real = ProjectRecord.append
    raced = []

    def peer_first(self, candidate):
        if candidate.kind == "candidate_approval" and candidate.data["session_id"] == SESSION and not raced:
            raced.append(None)
            raced[0] = approval(record, run, PEER)
        return real(self, candidate)

    with monkeypatch.context() as patch:
        patch.setattr(ProjectRecord, "append", peer_first)
        result = approval(record, run)
    assert raced[0].status == "written"
    assert result.status == "missing" and result.missing == ("G6_E_WORKFLOW_EVENT_ID_CONFLICT",)
    assert snapshot(record) == before
    closed = append_typed(record, TASK, run, "session_close", session_id=SESSION, phase="unknown",
                          data=dict(turn_count=0, entry_count=0, event_count=2, inventories_complete=True,
                                    meter_complete=True, end="normal"))
    assert closed.status == "written" and closed.seq == 1
    assert not {"sequence_gap", "count_mismatch", "session_invalid"}.intersection(closed.missing)


def test_same_id_same_body_keeps_reserved_position(record, monkeypatch):
    """Preservation control: an identical raw retry returns False after the real event lands."""
    run = started(record)
    real = record.append
    reserved = []

    def identical_first(candidate):
        reserved.append(snapshot(record))
        assert real(candidate) is True
        retry = real(candidate)
        assert retry is False
        return retry

    with monkeypatch.context() as patch:
        patch.setattr(record, "append", identical_first)
        result = approval(record, run)
    assert result.status == "missing" and result.missing == ("record_unreadable",)
    assert snapshot(record) == reserved[0]
    assert len(record.approval_events(APPROVAL["approval_sha256"], task=TASK)) == 1
    assert_next_write(record, run, 1)


@pytest.mark.parametrize("prior", ["absent", "index_only", "both"])
def test_clean_refusal_restores_exact_prior_pair(record, monkeypatch, prior):
    run = started(record)
    _, accounting = files(record)
    if prior != "absent":
        assert hook(record, run).status == "written"
        if prior == "index_only":
            accounting.unlink()
        for path in files(record):
            if path.exists():
                path.write_bytes(b" \n" + path.read_bytes() + b" \n")
    before = snapshot(record)

    def refuse(candidate):
        raise EventRefused("a clean refusal before any record write")

    with monkeypatch.context() as patch:
        patch.setattr(record, "append", refuse)
        result = approval(record, run)
    assert result.status == "missing" and result.missing == ("envelope_invalid",)
    assert snapshot(record) == before
    # An index-only history has no usage file until the next writer rebuilds accounting from its events.
    following = hook(record, run)
    assert following.status == "written" and following.seq == (0 if prior == "absent" else 1)


@pytest.mark.parametrize("step,prior", [
    (step, prior) for step in ("move_aside", "accounting", "index_restore", "cleanup_aside")
    for prior in ("absent", "index_only", "both") if (step, prior) != ("index_restore", "absent")
])
def test_each_restore_fault_keeps_exact_reserved_pair(record, monkeypatch, prior, step):
    """Inject once at each OS mutation, retaining the real reservation, rollback and next writer."""
    run = started(record)
    index, accounting = files(record)
    if prior != "absent":
        assert hook(record, run).status == "written"
        if prior == "index_only":
            accounting.unlink()
        # Exact bytes, including whitespace, must survive a successful withdrawal.
        for path in files(record):
            if path.exists():
                path.write_bytes(b" \n" + path.read_bytes() + b" \n")
    before = snapshot(record)
    reserved, observations, fired = [], [], []
    active = False
    replace, unlink = os.replace, Path.unlink

    def fail_once(stage):
        if active and stage == step and not fired:
            fired.append(stage)
            observations.append(snapshot(record))
            raise PermissionError("injected restore sharing violation")

    def replace_fault(source, destination, *args, **kwargs):
        source, destination = Path(source), Path(destination)
        if source == index:
            fail_once("move_aside")
        elif destination == accounting:
            fail_once("accounting")
        elif destination == index:
            fail_once("index_restore")
        return replace(source, destination, *args, **kwargs)

    def unlink_fault(path, *args, **kwargs):
        if path == accounting:
            fail_once("accounting")
        elif path == index:
            fail_once("index_restore")
        elif path.name.endswith(policy.PART):
            fail_once("cleanup_aside")
        return unlink(path, *args, **kwargs)

    def refuse(candidate):
        nonlocal active
        reserved.append(snapshot(record))
        active = True
        raise EventRefused("a clean refusal before any record write")

    with monkeypatch.context() as patch:
        patch.setattr(record, "append", refuse)
        patch.setattr(os, "replace", replace_fault)
        patch.setattr(Path, "unlink", unlink_fault)
        result = approval(record, run)
    assert fired == [step], "the required restore step was never attempted"
    # The accounting changes behind the aside index; the index is published only after accounting is restored.
    if step == "accounting":
        assert observations[0][0] is None, "accounting was changed before moving the index aside"
    elif step == "index_restore":
        assert observations[0][1] == before[1], "index was restored before accounting"
    assert result.status == "missing" and result.missing == ("record_unreadable",), result
    assert snapshot(record) in (before, reserved[0]), "half withdrawn session"
    assert snapshot(record) == reserved[0], "a failed restore must retain the exact reservation"
    seq = 1 if prior == "absent" else 2
    assert_next_write(record, run, seq)


@pytest.mark.skipif(os.name != "nt", reason="Windows reader handles block replacement and removal")
@pytest.mark.parametrize("prior", ["absent", "both"])
def test_held_accounting_keeps_exact_reserved_pair(record, monkeypatch, prior):
    run = started(record)
    if prior == "both":
        assert hook(record, run).status == "written"
    before = snapshot(record)
    _, accounting = files(record)
    handles, reserved = [], []

    def refuse(candidate):
        reserved.append(snapshot(record))
        handles.append(accounting.open("rb"))
        raise EventRefused("a clean refusal with a concurrent accounting reader")

    try:
        with monkeypatch.context() as patch:
            patch.setattr(record, "append", refuse)
            result = approval(record, run)
    finally:
        for handle in handles:
            handle.close()
    assert snapshot(record) in (before, reserved[0]), "reader left a half withdrawn session"
    assert snapshot(record) == reserved[0]
    assert result.status == "missing" and result.missing == ("record_unreadable",)
    assert_next_write(record, run, 1 if prior == "absent" else 2)


@pytest.mark.skipif(os.name != "nt", reason="Windows reader handles also block renaming the aside copy")
def test_held_aside_at_cleanup_keeps_exact_reserved_pair(record, monkeypatch):
    run = started(record)
    assert hook(record, run).status == "written"
    index, accounting = files(record)
    before = snapshot(record)
    reserved, held = [], []
    unlink = Path.unlink

    def refuse(candidate):
        reserved.append(snapshot(record))
        raise EventRefused("a clean refusal before any record write")

    def hold_aside(path, *args, **kwargs):
        if (reserved and path not in (index, accounting) and path.name.endswith(policy.PART)
                and path.exists() and path.read_bytes() == reserved[0][0] and not held):
            held.append((path, path.open("rb")))
        return unlink(path, *args, **kwargs)

    # LEAD NOTE 2026-12-09 (w4c fu3 repair 3, ruling (b)): while the aside is held the restore is unresolved, so
    # reads and typed writes give unknown with the stable code; once released, the next open recovers the exact
    # whole reserved pair, the aside and the restore marker are gone, and writing and closing go on.
    marker = index.with_name(index.name + ".restore-intent")
    try:
        with monkeypatch.context() as patch:
            patch.setattr(record, "append", refuse)
            patch.setattr(Path, "unlink", hold_aside)
            result = approval(record, run)
        assert held, "the aside cleanup was never reached"
        assert snapshot(record) in (before, reserved[0]), "aside reader left a half withdrawn session"
        assert snapshot(record) == reserved[0]
        assert result.status == "missing" and result.missing == ("record_unreadable",)
        assert marker.exists(), "an unresolved restore keeps its marker"
        for read in (lambda: load_session(record, SESSION, TASK), lambda: load_accounting(record, SESSION)):
            with pytest.raises(RecordUnreadable) as unknown:
                read()
            assert unknown.value.code == "G6_E_WORKFLOW_RECORD_UNREADABLE"
        blocked = hook(record, run)
        assert blocked.status == "missing" and blocked.missing == ("record_unreadable",), blocked
        assert snapshot(record) == reserved[0]
        for path, handle in held:
            handle.close()
        load_session(record, SESSION, TASK)
        assert snapshot(record) == reserved[0], "the next open recovers the exact whole reserved pair"
        assert not marker.exists()
        assert [p for p in index.parent.iterdir() if ".withdraw-" in p.name] == []
        assert_next_write(record, run, 2)
        closed = append_typed(record, TASK, run, "session_close", session_id=SESSION, phase="unknown",
                              data=dict(turn_count=0, entry_count=0, event_count=3, inventories_complete=True,
                                        meter_complete=True, end="normal"))
        assert closed.status == "written", closed
    finally:
        for path, handle in held:
            handle.close()
            if path.exists():
                path.unlink()
