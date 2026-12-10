# SPDX-License-Identifier: Apache-2.0
"""Pure writer decisions and injected failures; disk integration lives in test_typed_writer.py."""
import errno
import os
import stat
from contextlib import contextmanager, nullcontext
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


class _ChainPath(type(Path())):
    """An in-memory run chain's path: its stat follows the chain, not the disk."""


def chain_path(exists, name="unused/run.jsonl", unreadable=lambda: False):
    """LEAD NOTE (fu4 repair 1 completion): ordinary writers and withdrawals now prove a run by os.stat of its
    chain path. This path answers that stat: a regular file while ``exists()``, ENOENT when the chain is absent,
    and another errno (EACCES) when ``unreadable()``."""
    path = _ChainPath(name)
    path.chain_exists, path.chain_unreadable = exists, unreadable
    return path


class _OsWithChainStat:
    """typed_writer's ``os`` with a path-aware stat for in-memory chains; everything else is the real module.

    ``fake(path)`` may answer a stat for a test's injected file system (return a result or raise); it returns
    None for paths it does not model, which then reach the real ``os.stat``."""

    def __init__(self, fake=None):
        self._fake = fake

    def __getattr__(self, name):
        return getattr(os, name)

    def _answer(self, real, path, *args, **kwargs):
        if isinstance(path, _ChainPath):
            if path.chain_unreadable():
                raise PermissionError(errno.EACCES, "injected unreadable run chain")
            if not path.chain_exists():
                raise FileNotFoundError(errno.ENOENT, "no such run chain")
            return SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_size=0)
        if self._fake is not None:
            answer = self._fake(path)
            if answer is not None:
                return answer
        return real(path, *args, **kwargs)

    def stat(self, path, *args, **kwargs):
        return self._answer(os.stat, path, *args, **kwargs)

    # LEAD NOTE 2026-12-10 (w4c fu4 r2, ruling A): the doubles model os.lstat as they model os.stat.
    def lstat(self, path, *args, **kwargs):
        return self._answer(os.lstat, path, *args, **kwargs)


def install_chain_stat(monkeypatch, fake=None):
    monkeypatch.setattr(tw, "os", _OsWithChainStat(fake))


def send(record=None, **kwargs):
    return tw.append_typed(record, TASK, RUN, "hook_observed", session_id=SESSION, phase="unknown",
                           data={"event": "stop", "input_schema": "valid"}, **kwargs)


@pytest.fixture
def memory_writer(monkeypatch):
    # No filesystem substitute for integration tests: this fixture isolates the writer's decisions and call order.
    events, log, published = [], [], set()
    # LEAD NOTE (fu4 repair 1 completion): a session index always names its current task; the withdrawal reads it.
    state = dict(next_seq=0, closed=False, current_task=TASK)
    usage = dict(schema="workflow_session_usage_v1", session_id=SESSION, event_count=0, new_bytes=0, runs=[])
    def stored_approvals():
        return {(e.data["session_id"], e.data["seq"]) for e in events if e.kind == "candidate_approval"}
    def append(event):
        log.append("append")
        if stored_approvals() - published:
            # pytest.fail is a BaseException: the writer's own failure handling cannot absorb a broken invariant.
            pytest.fail("a stored approval was not published before the next append")
        if event.kind == "candidate_approval":
            # Lead note (fu4): an approval reaches the ledger FIRST; its one atomic state publication follows.
            if state["next_seq"] != event.data["seq"]:
                pytest.fail("an approval is appended at the unpublished next position")
        else:
            assert state["next_seq"] == event.data["seq"] + 1  # ordinary events: reserve before append
        events.append(event)
        return True
    def publish(path, index, accounting, *, admitted=False):
        # Stands in for typed_writer.write_state: one atomic publication of index and accounting together.
        log.append("publish")
        if admitted:
            # Only the approval path publishes an admitted proposal: exactly one per stored approval (whichever
            # record stored it), none on a refusal (a refused approval stores nothing to publish).
            position = (path.name[:64], index["next_seq"] - 1)
            if position not in stored_approvals() - published:
                pytest.fail("exactly one state publication per stored approval, and none on a refusal")
            published.add(position)
        state.update(next_seq=index["next_seq"], closed=index["closed"])
        usage.update(accounting)
    def entries():
        return [{"id": e.event_id, "body": e.to_body()} for e in [start, *events]]
    @contextmanager
    def strict_read(write=False):
        # The writer's strict absence proof for a failed approval append reads the same in-memory chain.
        yield SimpleNamespace(entries=entries)
    from tests.workflow.kit import event as make_event
    start = make_event(RUN, "run_started")
    record = SimpleNamespace(project=PROJECT, root=Path("unused"), append=append,
                             run_chain=lambda *args: SimpleNamespace(exists=lambda: True, entries=entries,
                                                                     path=chain_path(lambda: True), open=strict_read))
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
    monkeypatch.setattr(tw, "write_state", publish)
    monkeypatch.setattr(tw, "_new_bytes", lambda *args: 1000)
    monkeypatch.setattr(tw, "close_session", lambda *args: state.update(closed=True))
    install_chain_stat(monkeypatch)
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


def test_typed_writer_releases_index_before_run_and_keeps_gate(memory_writer, monkeypatch):
    from contextlib import contextmanager
    from g6.harness.workflow import _store, session_store
    record, *_ = memory_writer
    stack, seen = [], []
    @contextmanager
    def ordered(path):
        rank = 3 if path.name.endswith("writer") else 4 if path.name.endswith(".json") else 5
        assert not stack or stack[-1] < rank
        stack.append(rank)
        seen.append(tuple(stack))
        try:
            yield
        finally:
            stack.pop()
    for module in (tw, session_store, _store):
        monkeypatch.setattr(module, "_locked", ordered)
    old_chain = record.run_chain
    def chain(*args):
        result = old_chain(*args)
        entries = result.entries
        def read():
            with _store._locked(Path("unused/run.jsonl")):
                return entries()
        result.entries = read
        return result
    monkeypatch.setattr(record, "run_chain", chain)
    append = record.append
    def write(event):
        with _store._locked(Path("unused/run.jsonl")):
            return append(event)
    monkeypatch.setattr(record, "append", write)
    assert send(record).status == "written"
    assert (3, 4) in seen and (3, 5) in seen and not stack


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
    assert "sequence_gap" in events[-1].missing
    assert events[-1].data["meter_complete"] is True and state["closed"] is True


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
            from tests.workflow.kit import event as make_event
            start = make_event(run, "run_started", task=task)
            return [{"id": start.event_id, "body": start.to_body()}]
        # LEAD NOTE (fu4 repair 1 completion): the writer proves the run by os.stat of its chain path.
        return SimpleNamespace(exists=lambda: True, entries=entries, path=chain_path(lambda: True))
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


def test_incomplete_close_retry_cannot_change_supplied_flags(memory_writer):
    record, events, state, log = memory_writer
    payload = {"turn_count": 1, "entry_count": 0, "event_count": 1,
               "inventories_complete": True, "meter_complete": True, "end": "normal"}
    first = tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=payload)
    assert "count_mismatch" in first.missing
    state["closed"] = False
    payload.update(inventories_complete=False, meter_complete=False)
    result = tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=payload,
                             occurrence_id=first.occurrence_id)
    assert result.missing == ("retry_mismatch",) and state["closed"] is False


def test_identical_incomplete_close_retry_preserves_the_callers_flags(memory_writer):
    # V-1: rewriting either supplied completeness flag loses retry identity.
    record, events, state, _ = memory_writer
    payload = dict(turn_count=0, entry_count=0, event_count=99,
                   inventories_complete=True, meter_complete=True, end="normal")
    first = tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=payload)
    assert first.status == "written" and "count_mismatch" in first.missing
    retry = tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=payload,
                            occurrence_id=first.occurrence_id)
    assert retry.status == "duplicate" and len(events) == 1
    changed = {**payload, "meter_complete": False}
    assert tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=changed,
                           occurrence_id=first.occurrence_id).missing == ("retry_mismatch",)


def test_retry_precedes_clock_bound_but_new_occurrence_still_has_bound(memory_writer, monkeypatch):
    # V-2/W07: lookup must precede the future bound, but supplied at remains retry identity.
    record, events, state, _ = memory_writer
    monkeypatch.setattr(tw, "now", lambda: at(300))
    first = send(record, at=at(300))
    monkeypatch.setattr(tw, "now", lambda: at())
    assert send(record, at=at(300), occurrence_id=first.occurrence_id).status == "duplicate"
    assert send(record, at=at(301), occurrence_id=first.occurrence_id).missing == ("retry_mismatch",)
    assert send(record, at=at(300)).missing == ("envelope_invalid",)
    assert state["next_seq"] == 1


def test_empty_run_refused_before_reservation(memory_writer, monkeypatch):
    # V-3: existence without a run_started entry must spend nothing.
    record, events, state, log = memory_writer
    monkeypatch.setattr(record, "run_chain", lambda *args: SimpleNamespace(exists=lambda: True, entries=lambda: []))
    assert send(record).missing == ("envelope_invalid",)
    assert events == [] and state["next_seq"] == 0 and "reserve" not in log and "append" not in log


@pytest.mark.parametrize("sources", [("notes.txt",), (workflow_source(PROJECT), "notes.txt"),
    (workflow_source(PROJECT), workflow_source(PROJECT)), (workflow_source("f" * 64),)])
def test_typed_event_sources_are_exactly_the_writer_source(sources):
    # V-4: neither free names, duplicates nor another project's source belongs here.
    with pytest.raises(EventRefused):
        Event(PROJECT, TASK, RUN, "c" * 64, "hook_observed", at(), "host_observed", sources, "", "",
              data=sample("hook_observed"))


@pytest.mark.parametrize("stamp", ["2026-9-1T3:4:5Z", "2026-11-01t09:00:00z", "\u0662\u0660\u0662\u0666-11-01T09:00:00Z"])
def test_typed_event_itself_requires_canonical_time_and_legacy_keeps_its_rule(stamp):
    # V-5: strptime alone admits these three noncanonical spellings.
    with pytest.raises(EventRefused):
        Event(PROJECT, TASK, RUN, "c" * 64, "hook_observed", stamp, "host_observed",
              (workflow_source(PROJECT),), "", "", data=sample("hook_observed"))
    legacy = Event(PROJECT, TASK, RUN, "c" * 64, "hook_observed", stamp, "host_observed",
                   ("historical.name",), "", "", data={})
    assert legacy.at == stamp


def test_index_ahead_of_accounting_recovers_as_charged_gaps(memory_writer, monkeypatch):
    # V-6/W08: accepting the mismatch without conservative reconciliation understates reservations.
    record, events, state, _ = memory_writer
    state["next_seq"] = 2
    charges = []
    reserve = tw.reserve_sequence
    def charged(*args, accounting):
        charges.append(dict(accounting))
        return reserve(*args, accounting=accounting)
    monkeypatch.setattr(tw, "reserve_sequence", charged)
    assert send(record).seq == 2
    assert charges[0]["event_count"] == 3
    close = dict(turn_count=0, entry_count=0, event_count=2,
                 inventories_complete=True, meter_complete=True, end="normal")
    result = tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=close)
    assert result.status == "written" and "sequence_gap" in result.missing and state["closed"]


def test_unappended_default_reservation_leaves_gap_and_allows_incomplete_close(memory_writer, monkeypatch):
    # V-6: the real helper must charge a no-append reservation without making the writer unusable.
    from g6.harness.workflow import session_store as ss
    record, events, state, _ = memory_writer
    usage = tw.load_accounting(record, SESSION)
    def write(path, index, accounting, *, admitted=False):
        # Lead note (fu4): one atomic state document replaces the index/usage pair (was ss.write_whole).
        state.update(index)
        usage.update(accounting)
    monkeypatch.setattr(ss, "admit", lambda path: None)
    monkeypatch.setattr(ss, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(ss, "load_session", lambda *args: dict(state))
    monkeypatch.setattr(ss, "load_accounting", lambda *args: dict(usage))
    monkeypatch.setattr(ss, "write_state", write)
    monkeypatch.setattr(tw, "load_accounting", lambda *args: dict(usage))
    monkeypatch.setattr(tw, "reserve_sequence", ss.reserve_sequence)
    assert send(record).seq == 0
    charged_bytes, runs = usage["new_bytes"], list(usage["runs"])
    assert ss.reserve_sequence(record, SESSION, TASK) == 1
    assert usage["event_count"] == 2 and usage["new_bytes"] == charged_bytes and usage["runs"] == runs
    assert send(record).seq == 2
    close = dict(turn_count=0, entry_count=0, event_count=3,
                 inventories_complete=True, meter_complete=True, end="normal")
    result = tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=close)
    assert result.status == "written" and "sequence_gap" in result.missing and state["closed"]
    assert [e.data["seq"] for e in events] == [0, 2, 3]


def test_storage_marker_stops_smaller_facts_but_allows_reserved_markers_and_close(memory_writer, monkeypatch):
    # V-13: a smaller subsequent fact must not reopen the ordinary allowance.
    record, events, state, _ = memory_writer
    monkeypatch.setattr(tw, "MAX_BYTES", tw.RESERVE_BYTES + 5000)
    monkeypatch.setattr(tw, "_new_bytes", lambda *args: 6000)
    assert send(record).missing == ("storage_limit",)
    monkeypatch.setattr(tw, "_new_bytes", lambda *args: 1)
    # Enlarge only the ordinary cap to isolate the durable stop from arithmetic.
    monkeypatch.setattr(tw, "MAX_BYTES", tw.MAX_BYTES + 50000)
    assert send(record).missing == ("storage_limit",) and len(events) == 2
    marker = {k: v for k, v in sample("limit_reached").items() if k not in tw.schema.COMMON}
    assert tw.append_typed(record, TASK, RUN, "limit_reached", session_id=SESSION,
                           phase="unknown", data=marker).status == "written"
    close = dict(turn_count=0, entry_count=0, event_count=4,
                 inventories_complete=True, meter_complete=True, end="normal")
    assert "storage_limit" in tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION,
                                              phase="unknown", data=close).missing


def test_writer_markers_have_own_provenance_time_and_no_refused_call_digests(memory_writer, monkeypatch):
    # V-17: dataclasses.replace must not attribute a writer marker to a person/refused artifact.
    record, events, state, _ = memory_writer
    monkeypatch.setattr(tw, "now", lambda: at(300))
    monkeypatch.setattr(tw, "MAX_BYTES", tw.RESERVE_BYTES + 1)
    result = send(record, provenance="person_confirmed", at=at(), baseline_sha256="d" * 64,
                  artifact_sha256="e" * 64, invocation_id="f" * 64, elapsed_ms=123,
                  refs=(Ref("manifest", "b" * 64, "c" * 64),))
    assert result.missing == ("storage_limit",) and len(events) == 2
    for marker in events:
        assert marker.provenance == "host_observed" and marker.at == at(300)
        assert marker.baseline_sha256 == marker.artifact_sha256 == "" and marker.refs == ()
        assert "invocation_id" not in marker.data and "elapsed_ms" not in marker.data


@pytest.mark.parametrize("kind,missing", [("hook_observed", "storage_limit"), ("budget_snapshot", "terminal_event")])
def test_missing_envelope_names_are_specific_to_the_kind(kind, missing):
    # S07/S08: neither arbitrary optional names nor another kind's incomplete code belongs here.
    with pytest.raises(EventRefused):
        Event(PROJECT, TASK, RUN, "c" * 64, kind, at(), "host_observed", (workflow_source(PROJECT),),
              "", "", data=sample(kind), missing=(missing,))


def test_noncurrent_version_cannot_fall_back_to_legacy_validation():
    # R01: a version key selects typed validation even when its value is not 1.
    with pytest.raises(EventRefused):
        Event(PROJECT, TASK, RUN, "c" * 64, "hook_observed", at(), "host_observed", (workflow_source(PROJECT),),
              "", "", data={**sample("hook_observed"), "w_version": 2, "label": "planted prose"})


def test_two_sessions_in_one_run_have_independent_scans():
    # W16: the production scanner must exclude the other session, including its bytes and seq.
    from tests.workflow.kit import event
    own = event(RUN, "hook_observed", "own", data={**sample("hook_observed"), "session_id": SESSION, "seq": 0})
    other = event(RUN, "hook_observed", "other", data={**own.data, "session_id": "d" * 64, "seq": 0})
    rows = [{"body": e.to_body()} for e in (own, other)]
    assert REAL_HELD(None, SESSION, {(TASK, RUN): rows}) == ([own], tw._line_bytes(rows[0]))
    assert REAL_HELD(None, "d" * 64, {(TASK, RUN): rows}) == ([other], tw._line_bytes(rows[1]))


@pytest.mark.parametrize("bound", ["events", "bytes"])
def test_close_cannot_spend_beyond_either_absolute_bound(memory_writer, monkeypatch, bound):
    # W13: even the final close is subject to the absolute caps.
    record, events, state, _ = memory_writer
    assert send(record).status == "written"
    if bound == "events":
        monkeypatch.setattr(tw, "MAX_EVENTS", 1)
    else:
        monkeypatch.setattr(tw, "MAX_BYTES", 1016 + 1000 + 15)
    payload = dict(turn_count=0, entry_count=0, event_count=2,
                   inventories_complete=True, meter_complete=True, end="normal")
    result = tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=payload)
    assert result.missing == ("append_failed",) and state["next_seq"] == 1 and len(events) == 1


def test_external_marker_preserves_half_byte_reserve(memory_writer, monkeypatch):
    # W12: a marker fitting MAX_BYTES but spending the close's half-reserve is refused.
    record, events, state, _ = memory_writer
    assert send(record).status == "written"
    monkeypatch.setattr(tw, "MAX_BYTES", tw.RESERVE_BYTES + 5000)
    monkeypatch.setattr(tw, "_new_bytes", lambda record, event, *args: 40000 if event.kind == "limit_reached" and
                            "storage_limit" not in event.missing else 1000)
    payload = {k: v for k, v in sample("limit_reached").items() if k not in tw.schema.COMMON}
    result = tw.append_typed(record, TASK, RUN, "limit_reached", session_id=SESSION, phase="unknown", data=payload)
    assert result.missing == ("storage_limit",)
    assert [e.kind for e in events] == ["hook_observed", "budget_snapshot", "limit_reached"]
    assert "storage_limit" in events[-1].missing


def test_duplicate_reserved_positions_are_refused(memory_writer):
    # W23: both positions are below next_seq; only the uniqueness guard can refuse them.
    record, events, state, _ = memory_writer
    assert send(record).status == send(record).status == "written"
    import dataclasses
    events[1] = dataclasses.replace(events[1], data={**events[1].data, "seq": 0})
    assert send(record).missing == ("session_invalid",) and state["next_seq"] == 2


def test_every_append_charges_chain_position_growth_margin(memory_writer, monkeypatch):
    # W01: accounting includes the 16 bytes even when the cached sequence has only one digit.
    record, events, state, _ = memory_writer
    charges = []
    reserve = tw.reserve_sequence
    def charged(*args, accounting):
        charges.append(accounting.copy())
        return reserve(*args, accounting=accounting)
    monkeypatch.setattr(tw, "reserve_sequence", charged)
    assert send(record).status == "written"
    assert charges[0]["new_bytes"] == 1016


def test_marker_bound_includes_growth_margin(memory_writer, monkeypatch):
    # W24: one byte short of marker + margin cannot append the marker.
    record, events, state, _ = memory_writer
    payload = {k: v for k, v in sample("budget_snapshot").items() if k not in tw.schema.COMMON}
    assert tw.append_typed(record, TASK, RUN, "budget_snapshot", session_id=SESSION,
                           phase="unknown", data=payload).status == "written"
    monkeypatch.setattr(tw, "_new_bytes", lambda *args: 64521)
    monkeypatch.setattr(tw, "MAX_BYTES", 1016 + 64521 + 15)
    assert send(record).missing == ("append_failed",) and len(events) == 1


def test_marker_bound_uses_bytes_after_its_new_budget_anchor(memory_writer, monkeypatch):
    # W20: the anchor fits, but anchor + marker does not; stale pre-anchor bytes admit too much.
    record, events, state, _ = memory_writer
    monkeypatch.setattr(tw, "MAX_BYTES", 66000)
    monkeypatch.setattr(tw, "_new_bytes", lambda record, event, *args: 65000 if event.kind == "limit_reached" else 3000)
    assert send(record).missing == ("append_failed",)
    assert [e.kind for e in events] == ["budget_snapshot"] and state["next_seq"] == 1


def test_ordinary_bound_includes_chain_position_margin(memory_writer, monkeypatch):
    # W24: the fact fits only if its 16-byte growth allowance is wrongly dropped.
    record, events, state, _ = memory_writer
    monkeypatch.setattr(tw, "MAX_BYTES", tw.RESERVE_BYTES + 1015)
    assert send(record).missing == ("storage_limit",)
    assert [e.kind for e in events] == ["budget_snapshot", "limit_reached"]


@pytest.mark.parametrize("kind,refs", [("competence_tally", ()),
    ("hook_observed", (Ref("manifest", "b" * 64, "c" * 64),))])
def test_release_base_reader_refuses_new_source_fields_and_ref_kinds(memory_writer, monkeypatch, kind, refs):
    # Read-only git show: demonstrate the older reader's limit using an event this branch's writer produced.
    import subprocess
    import sys
    from types import ModuleType
    record, events, state, _ = memory_writer
    payload = {k: v for k, v in sample(kind).items() if k not in tw.schema.COMMON}
    assert tw.append_typed(record, TASK, RUN, kind, session_id=SESSION, phase="unknown", data=payload,
                           refs=refs).status == "written"
    old = ModuleType("g6.harness.workflow._w5_release_reader")
    monkeypatch.setitem(sys.modules, old.__name__, old)
    source = subprocess.run(["git", "show", "1744ed40:src/g6/harness/workflow/record.py"],
                            check=True, capture_output=True).stdout
    exec(compile(source, "1744ed40/record.py", "exec"), old.__dict__)
    reader = old.ProjectRecord.__new__(old.ProjectRecord)
    reader.tasks = lambda: (TASK,)
    reader.runs = lambda task: (RUN,)
    reader.run_chain = record.run_chain
    with pytest.raises(old.EventRefused):
        reader.events()


def test_retry_compares_canonical_number_bytes(memory_writer):
    # D-5: Python mapping equality loses the stored difference between 1 and 1.0.
    record, events, state, _ = memory_writer
    payload = {k: v for k, v in sample("entry_finished").items() if k not in tw.schema.COMMON}
    payload["seconds"] = 1
    first = tw.append_typed(record, TASK, RUN, "entry_finished", session_id=SESSION, phase="unknown", data=payload)
    result = tw.append_typed(record, TASK, RUN, "entry_finished", session_id=SESSION, phase="unknown",
                             data={**payload, "seconds": 1.0}, occurrence_id=first.occurrence_id)
    assert result.missing == ("retry_mismatch",)
    assert len(events) == state["next_seq"] == 1


@pytest.mark.parametrize("stamp", [20261129, b"2026-11-29T00:00:00Z", object()])
def test_nontext_time_is_envelope_invalid(memory_writer, stamp):
    # D-5: a TypeError from strptime must not become internal_error.
    assert send(memory_writer[0], at=stamp).missing == ("envelope_invalid",)


@pytest.mark.parametrize("damage", [ValueError("damaged json"), UnicodeError("damaged bytes")])
def test_close_retry_with_damaged_index_names_session(memory_writer, monkeypatch, damage):
    record, events, state, _ = memory_writer
    payload = dict(turn_count=0, entry_count=0, event_count=1,
                   inventories_complete=True, meter_complete=True, end="normal")
    first = tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=payload)
    def fail(*args):
        raise damage
    monkeypatch.setattr(tw, "close_session", fail)
    result = tw.append_typed(record, TASK, RUN, "session_close", session_id=SESSION, phase="unknown", data=payload,
                             occurrence_id=first.occurrence_id)
    assert result.status == "duplicate" or result.missing == ("session_invalid",)


@pytest.mark.parametrize("step", ["read", "append"])
def test_busy_chain_lock_keeps_lock_code_and_reserved_gap(memory_writer, monkeypatch, step):
    # D-4: exercise the real Chain.open translation, with no disk or 5-second wait.
    from contextlib import contextmanager
    from g6.harness.workflow import _store
    record, events, state, _ = memory_writer
    chain = _store.Chain(Path("unused/run.jsonl"))
    @contextmanager
    def busy(path):
        raise TimeoutError("timed out waiting for lock")
        yield
    monkeypatch.setattr(_store, "_locked", busy)
    monkeypatch.setattr(chain, "exists", lambda: True)
    monkeypatch.setattr(_store, "admit", lambda path: None)
    if step == "read":
        monkeypatch.setattr(record, "run_chain", lambda *args: chain)
    else:
        monkeypatch.setattr(record, "append", lambda event: chain.append(event.kind, event.event_id, event.to_body()))
    assert send(record).missing == ("lock_failed",)
    assert state["next_seq"] == (step == "append") and events == []


def test_storage_budget_selection_uses_greatest_session_position(memory_writer, monkeypatch):
    # D-8: reversed cross-run enumeration must not select an older snapshot.
    import dataclasses
    record, events, state, _ = memory_writer
    payload = {k: v for k, v in sample("budget_snapshot").items() if k not in tw.schema.COMMON}
    for _ in range(2):
        assert tw.append_typed(record, TASK, RUN, "budget_snapshot", session_id=SESSION,
                               phase="unknown", data=payload).status == "written"
    events[1] = dataclasses.replace(events[1], run="d" * 32)
    newest = events[1].event_id
    monkeypatch.setattr(tw, "_held", lambda *args: (list(reversed(events)), 2000))
    monkeypatch.setattr(tw, "MAX_EVENTS", 102)
    assert send(record).missing == ("storage_limit",)
    assert events[-1].data["budget_event"] == newest


def test_small_year_canonical_time_does_not_use_platform_padding(memory_writer, monkeypatch):
    # D-8: simulate the libc spelling on Linux while running on any platform.
    from datetime import datetime
    from g6.harness.workflow import record as rec
    class Unpadded(datetime):
        def strftime(self, fmt):
            return super().strftime(fmt).lstrip("0")
    monkeypatch.setattr(tw, "datetime", Unpadded)
    monkeypatch.setattr(rec, "datetime", Unpadded)
    assert send(memory_writer[0], at="0001-01-01T00:00:00Z").status == "written"


def test_short_hypothesis_id_requires_sha256():
    # D-8: preserve H; next-stage callers must digest their shorter id.
    from g6.core.cloud_consent import sha256
    payload = sample("check_observed")
    payload["hypothesis"] = "b" * 32
    assert tw.schema.validate("check_observed", payload) == ("field_type",)
    payload["hypothesis"] = sha256(payload["hypothesis"])
    assert tw.schema.validate("check_observed", payload) == ()


@pytest.mark.parametrize("deleted_scope", ["run", "project"])
def test_rl_h_writer_takes_back_reservation_after_removal(memory_writer, monkeypatch, deleted_scope):
    record, events, state, log = memory_writer
    real = tw.reserve_sequence
    alive = [True]
    original_chain = record.run_chain
    def chain(*args):
        result = original_chain(*args)
        result.exists = lambda: alive[0]
        # LEAD NOTE (fu4 repair 1 completion): the removed run's chain stat gives ENOENT after the reservation.
        result.path = chain_path(lambda: alive[0])
        return result
    monkeypatch.setattr(record, "run_chain", chain)
    def reserve(*args, **kwargs):
        seq = real(*args, **kwargs)
        alive[0] = False
        return seq
    monkeypatch.setattr(tw, "reserve_sequence", reserve)
    result = send(record)
    assert result.missing == ("envelope_invalid",) and events == []


def test_rl_h_writer_checked_before_removal_has_files_for_deletion(memory_writer, monkeypatch):
    record, events, state, log = memory_writer
    checks = []
    chain = record.run_chain
    # LEAD NOTE (fu4 repair 1 completion, ruling 3): after the reservation the writer proves the run by os.stat
    # of its chain path (the stat seam), not exists(). Track the locks so the order can be checked: the chain
    # read and the stat happen under the writer gate, so before any removal, which must take that gate.
    order, held = [], []
    def observed(*args):
        value = chain(*args)
        value.exists = lambda: checks.append(state["next_seq"]) or True
        value.path = chain_path(lambda: order.append(("stat", tuple(held))) or value.exists())
        entries = value.entries
        value.entries = lambda: order.append(("read", tuple(held))) or entries()
        return value
    @contextmanager
    def tracked(path):
        held.append(path.name)
        order.append(("lock", path.name))
        try:
            yield
        finally:
            held.pop()
            order.append(("release", path.name))
    monkeypatch.setattr(record, "run_chain", observed)
    monkeypatch.setattr(tw, "_locked", tracked)
    assert send(record).status == "written"
    assert checks[-1] == 1 and len(checks) >= 2
    gate = SESSION + "writer"
    with tw._locked(Path("unused") / gate):
        order.append(("removal", tuple(held)))  # a deletion's removal takes the writer gate first
    taken, released, removal = (order.index(("lock", gate)), order.index(("release", gate)),
                                order.index(("removal", (gate,))))
    stats = [i for i, row in enumerate(order) if row[0] == "stat"]
    reads = [i for i, row in enumerate(order) if row[0] == "read"]
    assert stats and reads
    assert all(gate in order[i][1] and taken < i < released < removal for i in stats + reads), order
