# SPDX-License-Identifier: Apache-2.0
"""Pure writer decisions and injected failures; disk integration lives in test_typed_writer.py."""
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness.workflow import typed_writer as tw
from g6.harness.workflow.record import Event, EventRefused, Ref, event_id, workflow_source
from tests.workflow.kit import PROJECT, TASK, at
from tests.workflow.w5_contract_fixture import sample

SESSION = "a" * 64
RUN = "b" * 32
REAL_HELD, REAL_NEW_BYTES = tw._held, tw._new_bytes


def send(record=None, **kwargs):
    return tw.append_typed(record, TASK, RUN, "hook_observed", session_id=SESSION, phase="unknown",
                           data={"event": "stop", "input_schema": "valid"}, **kwargs)


@pytest.fixture
def memory_writer(monkeypatch):
    # No filesystem substitute for integration tests: this fixture isolates the writer's decisions and call order.
    events, log = [], []
    state = dict(next_seq=0, closed=False)
    usage = dict(schema="workflow_session_usage_v1", session_id=SESSION, event_count=0, new_bytes=0, runs=[])
    def append(event):
        log.append("append")
        assert state["next_seq"] == event.data["seq"] + 1
        events.append(event)
        return True
    record = SimpleNamespace(project=PROJECT, root=Path("unused"), append=append,
                             run_chain=lambda *args: SimpleNamespace(exists=lambda: True,
                                 entries=lambda: [{"id": e.event_id, "body": e.to_body()} for e in events]))
    def lock(path):
        log.append("lock")
        return nullcontext()
    def reserve(*args, accounting=None):
        log.append("reserve")
        if accounting is not None:
            usage.update(accounting)
        seq = state["next_seq"]
        state["next_seq"] += 1
        return seq
    monkeypatch.setattr(tw, "_locked", lock)
    monkeypatch.setattr(tw, "admit", lambda path: None)
    monkeypatch.setattr(tw, "_held", lambda *args: (list(events), 1000 * len(events)))
    monkeypatch.setattr(tw, "load_session", lambda *args: dict(state))
    monkeypatch.setattr(tw, "load_accounting", lambda *args: dict(usage))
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
    def fail(*args, **kwargs):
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
    assert result.status == "missing" and result.missing == ("append_failed",)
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


# R-1/R-5: neither a version key nor the additive source bridge bypasses record validation.
@pytest.mark.parametrize("change", ["large", "label", "observed", "missing", "ref", "bool", "float"])
def test_record_enforces_the_typed_contract(change):
    data = sample("hook_observed")
    extra = {}
    if change == "large":
        data = {**sample("check_recorded"), "seconds": 2**53}
    elif change == "label":
        data["label"] = "planted content"
    elif change in ("observed", "missing"):
        extra[change] = ("notes.txt",)
    elif change == "ref":
        extra["refs"] = (Ref("receipt", "notes.txt", "a" * 64),)
    else:
        data["w_version"] = True if change == "bool" else 1.0
    with pytest.raises(EventRefused):
        Event(PROJECT, TASK, RUN, "c" * 64, "check_recorded" if change == "large" else "hook_observed",
              at(), "host_observed", (workflow_source(PROJECT),), "", "", data=data, **extra)


def test_historical_source_remains_forbidden_and_large_numbers_stay_bounded():
    for data in ({"source": "execution"}, {"seconds": 2**53}):
        with pytest.raises(EventRefused):
            Event(PROJECT, TASK, RUN, "c" * 64, "competence_tally", at(), "host_observed",
                  (workflow_source(PROJECT),), "", "", data=data)


def test_cross_session_collision_does_not_reserve(memory_writer):
    record, events, state, log = memory_writer
    first = send(record)
    before = state["next_seq"]
    result = tw.append_typed(record, TASK, RUN, "hook_observed", session_id="d" * 64, phase="unknown",
                             data={"event": "stop", "input_schema": "valid"}, occurrence_id=first.occurrence_id)
    assert result.status == "missing" and result.missing == ("event_id_conflict",)
    assert state["next_seq"] == before and len(events) == 1


def test_false_append_is_never_written(memory_writer, monkeypatch):
    record, events, state, log = memory_writer
    monkeypatch.setattr(record, "append", lambda event: False)
    assert send(record).missing == ("append_failed",)
    assert events == []


@pytest.mark.parametrize("foreign", [False, True])
def test_unstarted_or_foreign_run_is_refused_before_admission(memory_writer, monkeypatch, foreign):
    from tests.workflow.kit import OTHER_TASK
    record, events, state, log = memory_writer
    monkeypatch.setattr(record, "run_chain", lambda task, run: SimpleNamespace(
        exists=lambda: task == TASK and run == RUN))
    result = tw.append_typed(record, OTHER_TASK if foreign else TASK, RUN if foreign else "f" * 32,
                             "hook_observed", session_id=SESSION, phase="unknown",
                             data={"event": "stop", "input_schema": "valid"})
    assert result.missing == ("envelope_invalid",)
    assert state["next_seq"] == 0 and log == []


def test_retry_different_data_is_a_closed_mismatch(memory_writer):
    record, events, state, log = memory_writer
    first = send(record)
    result = tw.append_typed(record, TASK, RUN, "hook_observed", session_id=SESSION, phase="unknown",
                             data={"event": "prompt", "input_schema": "valid"}, occurrence_id=first.occurrence_id)
    assert result.missing == ("retry_mismatch",) and state["next_seq"] == 1
    assert events[0].data["event"] == "stop"


@pytest.mark.parametrize("kind,label", [("limit_reached", "storage_limit"), ("budget_snapshot", "storage_budget")])
def test_caller_cannot_claim_writer_owned_ids(memory_writer, kind, label):
    from g6.core.ledger import digest
    record, events, state, log = memory_writer
    data = {k: v for k, v in sample(kind).items() if k not in tw.schema.COMMON}
    result = tw.append_typed(record, TASK, RUN, kind, session_id=SESSION, phase="unknown", data=data,
                             occurrence_id=digest([SESSION, label]))
    assert result.missing == ("reserved_event_id",) and state["next_seq"] == 0 and events == []


@pytest.mark.parametrize("stamp", ["2026-9-1T3:4:5Z", "9999-12-31T23:59:59Z", ""])
def test_time_is_canonical_and_bounded_before_reservation(memory_writer, monkeypatch, stamp):
    record, events, state, log = memory_writer
    monkeypatch.setattr(tw, "now", lambda: at())
    assert send(record, at=stamp).missing == ("envelope_invalid",)
    assert state["next_seq"] == 0 and events == []


def test_future_time_skew_boundary(memory_writer, monkeypatch):
    record, *_ = memory_writer
    monkeypatch.setattr(tw, "now", lambda: at())
    assert send(record, at=at(60)).status == "written"
    assert send(record, at=at(61)).missing == ("envelope_invalid",)


def test_old_style_entry_does_not_poison_session_scan():
    from tests.workflow.kit import event
    legacy = event(RUN, "legacy_kind", data={"w_version": 1, "session_id": SESSION})
    entry = {"body": legacy.to_body()}
    record = SimpleNamespace(tasks=lambda: (TASK,), runs=lambda task: (RUN,),
                             run_chain=lambda *args: SimpleNamespace(entries=lambda: [entry]))
    assert tw._held(record, SESSION, {(TASK, RUN): [entry]}) == ([], 0)


def test_append_reads_target_once_and_never_unrelated_runs(memory_writer, monkeypatch):
    record, events, state, log = memory_writer
    reads = []
    def chain(task, run):
        def entries():
            reads.append((task, run))
            if task != TASK:
                raise tw.RecordUnreadable("damaged unrelated run")
            return []
        return SimpleNamespace(exists=lambda: True, entries=entries)
    monkeypatch.setattr(record, "run_chain", chain)
    monkeypatch.setattr(record, "tasks", lambda: (TASK, "e" * 64), raising=False)
    monkeypatch.setattr(record, "runs", lambda task: (RUN,), raising=False)
    # Use the production scanner and byte counter; only record I/O and durable writes are injected.
    monkeypatch.setattr(tw, "_held", REAL_HELD)
    monkeypatch.setattr(tw, "_new_bytes", REAL_NEW_BYTES)
    result = send(record)
    assert result.status == "written"
    assert reads == [(TASK, RUN)]  # plus the existing append's one read on disk


def test_common_keys_and_nondigest_old_refs_are_refused(memory_writer):
    record, events, state, log = memory_writer
    assert tw.append_typed(record, TASK, RUN, "hook_observed", session_id=SESSION, phase="unknown",
        data={"event": "stop", "input_schema": "valid", "w_version": 0}).missing == ("unknown_key",)
    assert send(record, refs=(Ref("receipt", "notes.txt", "a" * 64),)).missing == ("envelope_invalid",)
    assert events == [] and state["next_seq"] == 0


def test_retried_close_settles_index(memory_writer):
    record, events, state, log = memory_writer
    payload = {"turn_count": 0, "entry_count": 0, "event_count": 1,
               "inventories_complete": True, "meter_complete": True, "end": "normal"}
    first = tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=payload)
    assert first.status == "written"
    state["closed"] = False
    retry = tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=payload,
                            occurrence_id=first.occurrence_id)
    assert retry.status == "duplicate" and state["closed"] is True and len(events) == 1


def test_external_markers_leave_room_for_storage_marker_and_close(memory_writer, monkeypatch):
    record, events, state, log = memory_writer
    monkeypatch.setattr(tw, "MAX_EVENTS", 110)
    data = {k: v for k, v in sample("limit_reached").items() if k not in tw.schema.COMMON}
    for _ in range(107):
        assert tw.append_typed(record, TASK, RUN, "limit_reached", session_id=SESSION, phase="unknown",
                               data=data).status == "written"
    result = tw.append_typed(record, TASK, RUN, "limit_reached", session_id=SESSION, phase="unknown", data=data)
    assert result.missing == ("storage_limit",)
    assert [e.kind for e in events[-2:]] == ["budget_snapshot", "limit_reached"] and len(events) == 109


def test_marker_own_byte_bound_with_existing_budget(memory_writer, monkeypatch):
    record, events, state, log = memory_writer
    data = {k: v for k, v in sample("budget_snapshot").items() if k not in tw.schema.COMMON}
    assert tw.append_typed(record, TASK, RUN, "budget_snapshot", session_id=SESSION, phase="unknown",
                           data=data).status == "written"
    monkeypatch.setattr(tw, "MAX_BYTES", 65537)
    monkeypatch.setattr(tw, "_new_bytes", lambda *args: 70000)
    assert send(record).missing == ("append_failed",)
    assert len(events) == 1


def test_external_storage_marker_and_excess_turn_count_force_incomplete():
    from tests.workflow.kit import event
    marker = event(RUN, "limit_reached", data={**sample("limit_reached"), "seq": 0, "category": "storage"})
    assert tw._incomplete([marker], 1, {"event_count": 2, "turn_count": 0, "entry_count": 0}) == ("storage_limit",)
    assert tw._incomplete([], 0, {"event_count": 1, "turn_count": 1, "entry_count": 0}) == ("count_mismatch",)


def test_scanner_skips_invalid_registered_entries_and_counts_valid_ones():
    from tests.workflow.kit import event
    good = event(RUN, "hook_observed", data=sample("hook_observed"))
    valid = {"body": good.to_body()}
    invalid = {"body": {**good.to_body(), "data": {**good.data, "label": "planted"}}}
    held, size = tw._held(None, SESSION, {(TASK, RUN): [invalid, valid]})
    # The fixture's session is a*64, matching this writer's session.
    assert held == [good] and size == tw._line_bytes(valid)


def test_retry_cannot_change_recorded_envelope(memory_writer):
    record, events, state, log = memory_writer
    first = send(record, baseline_sha256="a" * 64)
    assert send(record, occurrence_id=first.occurrence_id, baseline_sha256="b" * 64).missing == ("retry_mismatch",)
    assert state["next_seq"] == 1


def test_storage_ids_use_a_native_namespace_callers_cannot_supply(memory_writer, monkeypatch):
    from g6.core.ledger import digest
    record, events, state, log = memory_writer
    monkeypatch.setattr(tw, "MAX_BYTES", 65537)
    assert send(record).missing == ("storage_limit",)
    for entry, label in zip(events, ("storage_budget", "storage_limit")):
        assert entry.event_id != event_id(RUN, entry.kind, digest([SESSION, label]))
        assert entry.event_id == event_id(RUN, entry.kind, "workflow." + label + ":" + SESSION)


def test_incomplete_close_retry_with_stored_data_settles_index(memory_writer):
    record, events, state, log = memory_writer
    payload = {"turn_count": 1, "entry_count": 0, "event_count": 1,
               "inventories_complete": True, "meter_complete": True, "end": "normal"}
    first = tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=payload)
    assert "count_mismatch" in first.missing
    state["closed"] = False
    payload.update(inventories_complete=False, meter_complete=False)
    result = tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=payload,
                             occurrence_id=first.occurrence_id)
    assert result.status == "duplicate" and state["closed"] is True
