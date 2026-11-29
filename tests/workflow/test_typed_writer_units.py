# SPDX-License-Identifier: Apache-2.0
"""Pure writer decisions and injected failures; disk integration lives in test_typed_writer.py."""
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness.workflow import typed_writer as tw
from g6.harness.workflow.record import Event, event_id, workflow_source
from tests.workflow.kit import PROJECT, TASK, at
from tests.workflow.w5_contract_fixture import sample

SESSION = "a" * 64
RUN = "b" * 32


def send(record=None, **kwargs):
    return tw.append_typed(record, TASK, RUN, "hook_observed", session_id=SESSION, phase="unknown",
                           data={"event": "stop", "input_schema": "valid"}, **kwargs)


@pytest.fixture
def memory_writer(monkeypatch):
    # No filesystem substitute for integration tests: this fixture isolates the writer's decisions and call order.
    events, log = [], []
    state = dict(next_seq=0, closed=False)
    def append(event):
        log.append("append")
        assert state["next_seq"] == event.data["seq"] + 1
        events.append(event)
        return True
    record = SimpleNamespace(project=PROJECT, root=Path("unused"), append=append)
    def lock(path):
        log.append("lock")
        return nullcontext()
    def reserve(*args):
        log.append("reserve")
        seq = state["next_seq"]
        state["next_seq"] += 1
        return seq
    monkeypatch.setattr(tw, "_locked", lock)
    monkeypatch.setattr(tw, "admit", lambda path: None)
    monkeypatch.setattr(tw, "_held", lambda *args: (list(events), 1000 * len(events)))
    monkeypatch.setattr(tw, "load_session", lambda *args: dict(state))
    monkeypatch.setattr(tw, "reserve_sequence", reserve)
    monkeypatch.setattr(tw, "_new_bytes", lambda *args: 1000)
    monkeypatch.setattr(tw, "close_session", lambda *args: state.update(closed=True))
    return record, events, state, log


def test_off_and_validation_do_not_touch_a_record(monkeypatch):
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    assert send().status == "off"
    assert send().missing == ("G6_E_WORKFLOW_RECORD_OFF",)
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    assert tw.append_typed(None, TASK, RUN, "arbitrary", session_id=SESSION, phase="unknown", data={}).missing == (
        "unknown_kind",)
    assert send(occurrence_id="prose").missing == ("envelope_invalid",)


def test_unique_occurrences_retry_and_reserve_before_append(memory_writer):
    record, events, state, log = memory_writer
    first = send(record)
    assert first.status == "written" and first.seq == 0
    assert log.index("reserve") < log.index("append")
    duplicate = send(record, occurrence_id=first.occurrence_id)
    second = send(record)
    assert duplicate.status == "duplicate" and duplicate.event_id == first.event_id
    assert duplicate.seq == first.seq and state["next_seq"] == 2
    assert second.event_id != first.event_id and second.seq == 1
    assert first.event_id == event_id(RUN, "hook_observed", first.occurrence_id)


@pytest.mark.parametrize("where,error,code", [
    ("_locked", OSError("private lock"), "lock_failed"),
    ("load_session", ValueError("private decode"), "session_invalid"),
    ("_held", tw.RecordUnreadable("private"), "record_unreadable"),
    ("reserve_sequence", PermissionError("private disk"), "append_failed"),
    ("reserve_sequence", RuntimeError("private failure"), "internal_error"),
])
def test_failures_are_closed_results(memory_writer, monkeypatch, where, error, code):
    record, *_ = memory_writer
    def fail(*args):
        raise error
    monkeypatch.setattr(tw, where, fail)
    result = send(record)
    assert result.status == "missing" and result.missing == (code,)
    assert "private" not in repr(result)


def test_append_failure_leaves_gap_and_close_cannot_claim_complete(memory_writer, monkeypatch):
    record, events, state, log = memory_writer
    original = record.append
    def fail(event):
        raise OSError("private disk")
    monkeypatch.setattr(record, "append", fail)
    assert send(record).missing == ("append_failed",)
    monkeypatch.setattr(record, "append", original)
    assert send(record).seq == 1
    close = sample("session_close")
    for name in ("w_version", "session_id", "seq", "phase"):
        close.pop(name)
    close.update(inventories_complete=True, meter_complete=True, event_count=2, turn_count=0, entry_count=0)
    result = tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=close)
    assert result.status == "written" and "sequence_gap" in result.missing
    assert events[-1].data["inventories_complete"] is False
    assert events[-1].data["meter_complete"] is False and state["closed"] is True


@pytest.mark.parametrize("bound", ["events", "storage"])
def test_storage_marker_and_incomplete_budget_fit_reserve(memory_writer, monkeypatch, bound):
    record, events, state, log = memory_writer
    if bound == "events":
        monkeypatch.setattr(tw, "MAX_EVENTS", 101)
        assert send(record).status == "written"
    else:
        monkeypatch.setattr(tw, "MAX_BYTES", tw.RESERVE_BYTES + 1)
    result = send(record)
    assert result.status == "missing" and result.missing == ("storage_limit",)
    assert [e.kind for e in events[-2:]] == ["budget_snapshot", "limit_reached"]
    assert events[-1].data["category"] == bound
    assert events[-1].data["budget_event"] == events[-2].event_id
    assert events[-2].data["complete"] is False
    assert "execution_meter_unavailable" in events[-2].missing
    assert send(record).missing == ("storage_limit",)
    assert sum(e.kind == "limit_reached" for e in events) == 1


def test_missing_index_or_reused_sequence_refuses_new_facts(memory_writer):
    record, events, state, log = memory_writer
    assert send(record).status == "written"
    state["next_seq"] = 0
    assert send(record).missing == ("session_invalid",)


def test_gap_check_does_not_allocate_a_list_of_reserved_positions():
    assert tw._incomplete([], 2**53 - 1, {"event_count": 1, "turn_count": 0, "entry_count": 0}) == ("sequence_gap",)


def test_old_and_typed_events_keep_envelope_and_registered_source():
    data = sample("competence_tally")
    typed = Event(PROJECT, TASK, RUN, "c" * 64, "competence_tally", at(), "host_observed",
                  (workflow_source(PROJECT),), "", "", data=data)
    assert Event.from_body(typed.to_body()) == typed
    assert typed.data["source"] == "execution"


def test_full_reserve_or_failure_to_write_marker_returns_missing(memory_writer, monkeypatch):
    record, events, state, log = memory_writer
    monkeypatch.setattr(tw, "MAX_BYTES", 1)
    result = send(record)
    assert result.status == "missing" and result.missing == ("storage_limit",)
    assert events == []


def test_failed_index_close_does_not_reopen_an_appended_close(memory_writer, monkeypatch):
    record, events, state, log = memory_writer
    payload = {"turn_count": 0, "entry_count": 0, "event_count": 1,
               "inventories_complete": True, "meter_complete": True, "end": "normal"}
    def fail(*args):
        raise OSError("index close failed")
    monkeypatch.setattr(tw, "close_session", fail)
    result = tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=payload)
    assert result.status == "missing" and events[-1].kind == "session_close"
    assert send(record).missing == ("session_closed",)


def test_nonfatal_path_never_formats_an_exception_value(memory_writer, monkeypatch):
    record, *_ = memory_writer
    class Unprintable(ValueError):
        def __str__(self):
            raise RuntimeError("must not format private values")
    def fail(*args):
        raise Unprintable()
    monkeypatch.setattr(tw, "reserve_sequence", fail)
    assert send(record).status == "missing"
