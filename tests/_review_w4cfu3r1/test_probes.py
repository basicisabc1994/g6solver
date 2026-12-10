"""Review 1 of w4c-fu3: probes. Production is imported only from the runner's git archive of REV.

Real ProjectRecords, typed writer, session files and OS locks. A concurrent writer is simulated by running the real
typed writer for another session at the moment our session's record append starts; nothing in the record, the
session store or the readers is replaced.
"""
import os

import pytest

from g6.harness.workflow import policy
from g6.harness.workflow.record import EventRefused, ProjectRecord
from g6.harness.workflow.session_store import load_accounting, load_session, session_path
from g6.harness.workflow.typed_writer import append_typed
from tests.workflow.kit import OTHER_TASK, PROJECT, TASK, event, started

RECEIPT, SESSION, OTHER_SESSION = "a" * 64, "d" * 64, "e" * 64
OCCURRENCE = "f" * 64
INCOMPLETE = {"sequence_gap", "count_mismatch", "storage_limit", "session_invalid"}
APPROVAL = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result="approved", generation=0,
                approval_sha256=RECEIPT)


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def approval(record, run, task=TASK, session=SESSION, occurrence=None):
    return append_typed(record, task, run, "candidate_approval", session_id=session, phase="unknown",
                        occurrence_id=occurrence, data=APPROVAL)


def hook(record, run, session=SESSION):
    return append_typed(record, TASK, run, "hook_observed", session_id=session, phase="unknown",
                        data=dict(event="prompt", input_schema="valid"))


def close(record, run, count, session=SESSION):
    return append_typed(record, TASK, run, "session_close", session_id=session, phase="unknown",
                        data=dict(turn_count=0, entry_count=0, event_count=count, inventories_complete=True,
                                  meter_complete=True, end="normal"))


def files(record, session=SESSION):
    index = session_path(record, session)
    return index, index.with_name(session + policy.SESSION_ACCOUNTING)


def snapshot(record, session=SESSION):
    return tuple(path.read_bytes() if path.exists() else None for path in files(record, session))


# -- (a)/(c) the absence check matches the event id only: another session's event with that id is read as OURS ------

def test_same_id_stored_by_another_session_is_a_conflict_not_our_stored_event(record, monkeypatch):
    """Two sessions approve with the same occurrence (so the same event id) in one run. The other session's event
    lands between our chain read and our append. Our append is refused (_EventIdConflict: same id, other bytes), so
    nothing of ours was written. fu2 guarantee: same id with different bytes -> G6_E_WORKFLOW_EVENT_ID_CONFLICT, and
    a refusal leaves no gap. typed_writer._require_approval_absent compares only entry["id"], so it treats the other
    session's event as our stored event: record_unreadable and a permanent sequence_gap in our session."""
    run = started(record)
    assert hook(record, run).status == "written"
    before = snapshot(record)
    real = ProjectRecord.append
    raced = []

    def other_session_first(self, candidate):
        if (candidate.kind == "candidate_approval" and candidate.data.get("session_id") == SESSION
                and not raced):
            raced.append(None)
            raced[0] = approval(record, run, session=OTHER_SESSION, occurrence=OCCURRENCE)
        return real(self, candidate)

    with monkeypatch.context() as patch:
        patch.setattr(ProjectRecord, "append", other_session_first)
        result = approval(record, run, occurrence=OCCURRENCE)
    assert raced and raced[0].status == "written", raced
    stored = [e for e in record.events() if e.kind == "candidate_approval"]
    assert len(stored) == 1 and stored[0].data["session_id"] == OTHER_SESSION, "only the other session's event"
    assert result.missing == ("G6_E_WORKFLOW_EVENT_ID_CONFLICT",), result
    assert snapshot(record) == before, "a refused approval left a reserved position in our session"
    closed = close(record, run, 2)
    assert closed.status == "written" and not INCOMPLETE & set(closed.missing), closed


# -- (b) a restore that cannot finish is neither the exact prior bytes nor a kept reservation -----------------------

@pytest.mark.skipif(os.name != "nt", reason="an open handle blocks unlink only on Windows")
def test_restore_is_whole_or_kept_when_a_reader_holds_the_new_accounting(record, monkeypatch):
    """The approval is the session's first event: no index, no accounting. Its reservation creates both. It is
    refused cleanly (receipt already used in OTHER_TASK) and absence is proven. A concurrent reader (e.g.
    lifecycle._session_holds' gate-busy read) holds the new accounting open, so removing it fails. _remove(missing)
    (typed_writer.py:180) has already removed the index when the accounting unlink raises: the outcome is reported
    unknown, yet the position is withdrawn in the index and kept in accounting."""
    run = started(record)
    other = started(record, "second-task", task=OTHER_TASK)
    assert record.append(event(other, "candidate_approval", "used", task=OTHER_TASK,
                               data=dict(result="approved", approval_sha256=RECEIPT)))
    index, accounting = files(record)
    assert not index.exists() and not accounting.exists()
    before = snapshot(record)
    real = ProjectRecord.append
    handles = []

    def reader_holds_accounting(self, candidate):
        if candidate.kind == "candidate_approval" and candidate.data.get("session_id") == SESSION:
            # LEAD NOTE (fu4, one atomic session state): index and accounting are one <session>.state.json,
            # published only AFTER the ledger append, so a first approval has no file yet at this point. The
            # reader holds the single state when present; when absent it records that there was nothing to hold.
            handles.append(open(index, "rb") if index.exists() else None)
        return real(self, candidate)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(ProjectRecord, "append", reader_holds_accounting)
            result = approval(record, other, task=OTHER_TASK)
    finally:
        for handle in handles:
            if handle is not None:
                handle.close()
    assert handles, "the reader never reached the approval append"
    state, usage = load_session(record, SESSION, OTHER_TASK), load_accounting(record, SESSION)
    whole = snapshot(record) == before
    kept = state["next_seq"] == 1 and usage["event_count"] == 1 and result.missing == ("record_unreadable",)
    assert whole or kept, (result, state, usage)
    assert run


# -- (d) the settlement flags never leak into ordinary readers after an unknown outcome ------------------------------

def test_settlement_flags_are_reset_after_an_unknown_outcome(record, monkeypatch):
    from g6.harness.workflow._store import _settlement_seen, _settling

    run = started(record)
    chain = record.run_chain(TASK, run).path
    original = chain.read_bytes()

    def refuse(candidate):
        chain.write_bytes(original + b"torn")
        raise EventRefused("injected refusal with a torn chain")

    with monkeypatch.context() as patch:
        patch.setattr(record, "append", refuse)
        result = approval(record, run)
    assert result.missing == ("record_unreadable",), result
    assert _settling.get() is False and _settlement_seen.get() is None
    chain.write_bytes(original)
    # An ordinary reader still treats a never-started run as empty history.
    assert record.run_chain(TASK, "0" * 32).entries() == []
    assert load_session(record, SESSION, TASK)["next_seq"] == 1
