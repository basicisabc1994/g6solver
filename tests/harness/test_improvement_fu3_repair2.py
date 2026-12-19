# SPDX-License-Identifier: Apache-2.0
"""Approval settlement compares bodies and restores a session pair whole or keeps it whole.

LEAD NOTE 2026-12-09 (w4c fu3 r2, ruling 1): five cases are PRESERVATION CONTROLS, not repair evidence; they
pass at the base (a2c181e1) by design: test_same_id_same_body_keeps_reserved_position,
test_clean_refusal_restores_exact_prior_pair[absent, index_only, both] and
test_held_accounting_keeps_exact_reserved_pair[both]. The repair's evidence is the other fourteen cases, which
fail at the base.
"""
import json

import pytest

from g6.core.ledger import canonical
from g6.harness.workflow import policy
from g6.harness.workflow._store import _settlement_seen, _settling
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
    # LEAD NOTE (fu4, one atomic session state): the approval reaches the ledger BEFORE its one state publication,
    # so the snapshot taken inside append is the prior (absent) state; the kept reserved position is the single
    # published document (the same position 0 / next_seq 1 / event_count 1 the old reserved pair held).
    assert reserved[0] == (None, None)
    kept = json.loads(snapshot(record)[0])
    assert snapshot(record)[1] is None
    assert kept["index"] == dict(schema="workflow_session_v1", session_id=SESSION, next_seq=1, current_task=TASK,
                                 closed=False)
    assert kept["accounting"]["event_count"] == 1
    assert len(record.approval_events(APPROVAL["approval_sha256"], task=TASK)) == 1
    assert_next_write(record, run, 1)


@pytest.mark.parametrize("prior", ["absent", "index_only", "both"])
def test_clean_refusal_restores_exact_prior_pair(record, monkeypatch, prior):
    run = started(record)
    state, _ = files(record)
    legacy = state.with_name(SESSION + policy.SESSION_SUFFIX)
    if prior != "absent":
        assert hook(record, run).status == "written"
        if prior == "index_only":
            # LEAD NOTE (fu4, one atomic session state): the single document has no accounting half to unlink, so
            # an index-only history is a genuine legacy index file (exact noncanonical bytes) with no usage file.
            legacy.write_bytes(b" \n" + canonical(json.loads(state.read_bytes())["index"]).encode() + b" \n")
            state.unlink()
        for path in files(record):
            if path.exists():
                path.write_bytes(b" \n" + path.read_bytes() + b" \n")
    before = snapshot(record)
    legacy_before = legacy.read_bytes() if legacy.exists() else None

    def refuse(candidate):
        raise EventRefused("a clean refusal before any record write")

    with monkeypatch.context() as patch:
        patch.setattr(record, "append", refuse)
        result = approval(record, run)
    assert result.status == "missing" and result.missing == ("envelope_invalid",)
    assert snapshot(record) == before
    assert (legacy.read_bytes() if legacy.exists() else None) == legacy_before
    # An index-only history has no usage file until the next writer rebuilds accounting from its events.
    following = hook(record, run)
    assert following.status == "written" and following.seq == (0 if prior == "absent" else 1)


# LEAD NOTE (fu4, one atomic session state): RETIRED nodes. Their failure modes are impossible by design: a refused
# approval stores nothing and now publishes nothing, so there is no restore, aside, marker or accounting file whose
# move/write/cleanup could fault or be held. The same outcomes (no half-written session; exact whole state; the
# next writer continues at the right position) are asserted in tests/harness/test_improvement_fu4_repair1.py:
#   test_each_restore_fault_keeps_exact_reserved_pair[move_aside|accounting|index_restore|cleanup_aside-*] (11)
#     -> test_refused_approval_writes_nothing (no state mutation, exact bytes, bound task kept) and
#        test_every_atomic_write_boundary_keeps_exact_old_or_new[*] (a fault at each OS mutation of the one
#        publication keeps exact old or new bytes, coupled counters, no temp, next reservation continues)
#   test_held_accounting_keeps_exact_reserved_pair[absent|both]
#     -> test_reader_holding_state_during_approval_never_observes_a_mix (a reader held across an approval: exact
#        bytes kept, index and accounting coherent, next write works) and test_refused_approval_writes_nothing
#   test_held_aside_at_cleanup_keeps_exact_reserved_pair
#     -> test_reader_holding_state_during_approval_never_observes_a_mix and
#        test_leftover_files_never_rewind_moved_on_session (leftover part/restore files never become authority;
#        the next open keeps the exact current state and writing goes on)
