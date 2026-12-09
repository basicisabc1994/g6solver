# SPDX-License-Identifier: Apache-2.0
"""Approval retries, refused reservations and receipt codes at the public writers."""
from dataclasses import replace
from pathlib import Path

import pytest

from g6.core.storage import state_path
from g6.harness.workflow._store import RecordOff
from g6.harness.workflow.record import ApprovalExists, EventRefused, ProjectRecord
from g6.harness.workflow.session_store import load_accounting, load_session, session_path
from g6.harness.workflow.typed_writer import append_typed
from tests.harness.test_improvement_repair1 import Crash
from tests.workflow.kit import PROJECT, TASK, event, started

RECEIPT, SESSION = "a" * 64, "d" * 64
INVALID = ["", None, 0, False, [], {}, {"a": 1}, "a" * 201, float("nan"), [["a"]],
           "A" * 64, 1, True, 1.5, (), "bad", "a" * 63, "a" * 65]


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def locator():
    return state_path("improvement", "record_approvals", RECEIPT + ".json")


def approval(run, native="first", receipt=RECEIPT):
    return event(run, "candidate_approval", native,
                 data=dict(result="approved", approval_sha256=receipt, generation=0))


def typed_approval(record, run, **kwargs):
    return append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown",
                        data=dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person",
                                  result="approved", generation=0, approval_sha256=RECEIPT), **kwargs)


@pytest.mark.parametrize("crash", [False, True])
def test_identical_approval_retry_writes_nothing(record, monkeypatch, crash):
    run = started(record)
    first = approval(run)
    write = record._write

    def crash_after_event(chain, candidate):
        write(chain, candidate)
        raise Crash()

    if crash:
        with monkeypatch.context() as patch:
            patch.setattr(record, "_write", crash_after_event)
            with pytest.raises(Crash):
                record.append(first)
    else:
        assert record.append(first) is True
    chain = record.run_chain(TASK, run)
    before, binding = chain.path.read_bytes(), locator().read_bytes()
    assert record.append(first) is False
    assert chain.path.read_bytes() == before
    assert locator().read_bytes() == binding
    assert len(record.approval_events(RECEIPT, task=TASK)) == 1


def test_different_event_for_receipt_is_still_refused(record):
    run = started(record)
    assert record.append(approval(run))
    before, binding = record.run_chain(TASK, run).path.read_bytes(), locator().read_bytes()
    with pytest.raises(ApprovalExists) as refused:
        record.append(approval(run, "second"))
    assert refused.value.code == "G6_E_WORKFLOW_APPROVAL_EXISTS"
    assert record.run_chain(TASK, run).path.read_bytes() == before
    assert locator().read_bytes() == binding


@pytest.mark.parametrize("change", ["timestamp", "receipt", "numeric_bytes"])
def test_same_id_different_approval_bytes_are_refused(record, change):
    run = started(record)
    first = approval(run)
    assert record.append(first)
    if change == "timestamp":
        second = replace(first, at="2026-11-01T09:00:01Z")
    else:
        key, value = ("approval_sha256", "e" * 64) if change == "receipt" else ("generation", 0.0)
        second = replace(first, data={**first.data, key: value})
    before, binding = record.run_chain(TASK, run).path.read_bytes(), locator().read_bytes()
    with pytest.raises(EventRefused) as refused:
        record.append(second)
    assert refused.value.code == "G6_E_WORKFLOW_EVENT_ID_CONFLICT"
    assert record.run_chain(TASK, run).path.read_bytes() == before
    assert locator().read_bytes() == binding
    assert not locator().with_name("e" * 64 + ".json").exists()


@pytest.mark.parametrize("refusal", ["approval_exists", "record_unreadable", "event_refused", "record_off"])
def test_refused_approval_withdraws_reservation_and_session_closes_complete(record, monkeypatch, refusal):
    run = started(record)
    assert typed_approval(record, run).status == "written"
    before = record.run_chain(TASK, run).path.read_bytes()
    binding = locator().read_bytes()
    state = load_session(record, SESSION, TASK)
    usage = load_accounting(record, SESSION)
    read = Path.read_bytes

    def unreadable(file):
        if file == locator():
            raise PermissionError("injected locator read refusal")
        return read(file)

    def refuse(candidate):
        if refusal == "record_off":
            raise RecordOff("injected refusal")
        raise EventRefused("injected refusal")

    with monkeypatch.context() as patch:
        if refusal == "record_unreadable":
            patch.setattr(Path, "read_bytes", unreadable)
        elif refusal in ("event_refused", "record_off"):
            patch.setattr(record, "append", refuse)
        result = typed_approval(record, run)
    codes = {"approval_exists": "G6_E_WORKFLOW_APPROVAL_EXISTS", "record_unreadable": "record_unreadable",
             "event_refused": "envelope_invalid", "record_off": "G6_E_WORKFLOW_RECORD_OFF"}
    assert result.status == ("off" if refusal == "record_off" else "missing")
    assert result.missing == (codes[refusal],)
    assert record.run_chain(TASK, run).path.read_bytes() == before
    assert locator().read_bytes() == binding
    assert load_session(record, SESSION, TASK) == state
    assert load_accounting(record, SESSION) == usage
    closed = append_typed(record, TASK, run, "session_close", session_id=SESSION, phase="unknown",
                          data=dict(turn_count=0, entry_count=0, event_count=2, inventories_complete=True,
                                    meter_complete=True, end="normal"))
    assert closed.status == "written" and closed.seq == 1
    # LEAD NOTE 2026-12-09 (w4c fu2 r3, review 3): absent OPTIONAL names may be listed; no required name and no
    # writer code (sequence_gap, count_mismatch, storage_limit, ...) may be missing.
    assert set(closed.missing) <= {"invocation_id", "elapsed_ms", "terminal_event"}, closed.missing


@pytest.mark.parametrize("typed_shape", [False, True])
@pytest.mark.parametrize("value", INVALID)
def test_all_invalid_receipts_have_one_code_before_store_access(record, monkeypatch, typed_shape, value):
    run = started(record)
    before = record.run_chain(TASK, run).path.read_bytes()
    data = dict(result="approved", approval_sha256=value)
    if typed_shape:
        data.update(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", generation=0,
                    w_version=1, session_id=SESSION, seq=0, phase="unknown")

    def no_store_access(*args):
        pytest.fail("receipt validation must precede run lookup")

    with monkeypatch.context() as patch:
        patch.setattr(record, "run_chain", no_store_access)
        with pytest.raises(EventRefused) as refused:
            record.append(event(run, "candidate_approval", "invalid", data=data))
    assert getattr(refused.value, "code", None) == "field_type"
    assert record.run_chain(TASK, run).path.read_bytes() == before
    assert not state_path("improvement", "record_approvals").exists()
    assert not session_path(record, SESSION).exists()
