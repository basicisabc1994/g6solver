# SPDX-License-Identifier: Apache-2.0
"""Refused approval restore journals survive faults, process cuts and Windows readers."""
import os
import json
from datetime import UTC, datetime, timedelta

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow._store import RecordUnreadable
from g6.harness.workflow.record import EventRefused, ProjectRecord
from g6.harness.workflow.session_store import load_accounting, load_session, session_path
from g6.harness.workflow.typed_writer import append_typed
from tests.workflow.kit import PROJECT, TASK, started

SESSION = "d" * 64
APPROVAL = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result="approved",
                generation=0, approval_sha256="a" * 64)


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


# LEAD NOTE (fu4, one atomic session state): RETIRED nodes. Their failure modes are impossible by design: a refused
# approval stores nothing and publishes nothing, so there is no restore intent (marker), aside, accounting/index
# restore or cleanup step to fault, cut or hold. The same outcomes are asserted in
# tests/harness/test_improvement_fu4_repair1.py:
#   test_every_restore_boundary_recovers_a_whole_pair[fault|crash-marker|aside|accounting|index|aside_cleanup|
#   marker_cleanup] (12)
#     -> test_refused_approval_writes_nothing (a refusal mutates nothing: exact bytes, no replace, no temp) and
#        test_every_atomic_write_boundary_keeps_exact_old_or_new[*] (an OSError or a process cut at every OS
#        mutation of the one publication: exact old or new, readable, coupled counters, no leftover temp, the next
#        reservation continues) and test_stored_approval_keeps_position_when_publication_fails_and_next_run_differs
#        [*-close] (the session still closes after an interrupted publication)
#   test_held_files_hide_unresolved_pair_and_recover[holders0..3-<every step>] (24)
#     -> test_reader_holding_state_during_approval_never_observes_a_mix (a reader held across an approval: exact bytes,
#        coherent index and accounting, the next write works) and
#        test_partial_project_deletion_with_a_held_legacy_peer_never_rewinds (held peers never rewind the state)


@pytest.mark.parametrize("operation", ["delete", "expire"])
def test_lifecycle_removes_stranded_restore_ownership(record, monkeypatch, operation):
    run = started(record)
    assert hook(record, run).status == "written"
    # LEAD NOTE (fu4, one atomic session state): no restore journal exists any more. The stranded write a killed
    # process can leave is the unpublished <session>.state.json.part temp (it carries this task's bytes); no Python
    # finally block runs after a kill, so it is placed directly. Lifecycle must still remove it with the session.
    index, _ = pair(record)
    stranded = index.with_name(index.name + policy.PART)
    stranded.write_bytes(index.read_bytes())
    assert stranded.exists()
    if operation == "delete":
        assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    else:
        old = datetime.now(UTC) - timedelta(days=200)
        for path in pair(record) + tuple(pending(record)) + (stranded,):
            if path.exists():
                os.utime(path, (old.timestamp(), old.timestamp()))
        lifecycle.expire(PROJECT, now=datetime.now(UTC) + timedelta(days=400))
    assert pending(record) == []
    assert not stranded.exists()
    assert not any(TASK.encode() in p.read_bytes() for p in pair(record) if p.exists())


# LEAD NOTE (fu4, one atomic session state): RETIRED nodes (no restore intent or marker exists by design):
#   test_intent_is_exclusive_synced_and_binds_exact_pair_before_move
#     -> tests/harness/test_improvement_fu4_repair1.py::test_refused_approval_writes_nothing (the refusal leaves the
#        exact prior bytes, performs no replace and leaves no temp or pending file)
#   test_marker_sync_failure_leaves_the_exact_reservation_and_no_intent
#     -> tests/harness/test_improvement_fu4_repair1.py::test_every_atomic_write_boundary_keeps_exact_old_or_new
#        [OSError-False-fsync] (a sync failure before publication leaves the exact prior state, no temp, and the
#        next writer continues)


@pytest.mark.parametrize("damage", ["digest", "aside", "aside_type"])
def test_damaged_intent_exposes_unknown_until_valid_recovery_material_returns(record, monkeypatch, damage):
    run = started(record)
    assert hook(record, run).status == "written"
    before = snapshot(record)
    reserved = []

    def refuse(candidate):
        reserved.append(snapshot(record))
        raise EventRefused("clean refusal")

    with monkeypatch.context() as patch:
        patch.setattr(record, "append", refuse)
        append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown", data=APPROVAL)
    # LEAD NOTE (fu4, one atomic session state): there is no restore intent; the only recovery material is the
    # single published <session>.state.json. The same three kinds of damage (a wrong binding value, a foreign
    # path-like name, a wrong type) are applied to it; it is then returned valid by hand (production copies nothing).
    index, _ = pair(record)
    valid = index.read_bytes()
    damaged = json.loads(valid)
    if damage == "digest":
        damaged["index"]["session_id"] = "0" * 64
    elif damage == "aside":
        damaged["accounting"]["runs"][0][0] = "../foreign.part"
    else:
        damaged["accounting"]["runs"][0][0] = 7
    index.write_text(json.dumps(damaged), encoding="utf-8")
    mixed = snapshot(record)
    for read in (lambda: load_session(record, SESSION, TASK), lambda: load_accounting(record, SESSION)):
        with pytest.raises(RecordUnreadable):
            read()
    result = hook(record, run)
    assert result.status == "missing" and result.missing == ("record_unreadable",)
    assert snapshot(record) == mixed
    index.write_bytes(valid)
    load_session(record, SESSION, TASK)
    assert snapshot(record) in (before, reserved[0]) and pending(record) == []
    assert hook(record, run).status == "written"
