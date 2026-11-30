# SPDX-License-Identifier: Apache-2.0
"""Injected OS metadata and offline boundary regressions; no temporary folders needed."""
# ruff: noqa: F811
import dataclasses
import hashlib
import io
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import protected_inventory as inventory
from tests.harness.w4_kit import Clock
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401


def metadata(**changes):
    return SimpleNamespace(**(dict(st_dev=1, st_ino=2, st_mode=0o100644, st_size=3,
                                  st_mtime_ns=4, st_ctime_ns=5, st_nlink=1) | changes))


def injected_entry(monkeypatch, *, opened=None, read=None, opening_path=None, final_path=None):
    """Exercise the real chunk reader with injected path/handle observations."""
    class Stream(io.BytesIO):
        def fileno(self):
            return 42
    paths = iter((metadata(), opening_path or metadata(), final_path or metadata()))
    handles = iter((opened or metadata(st_ctime_ns=50), read or metadata(st_ctime_ns=50)))
    monkeypatch.setattr(inventory, "resolve_destination", lambda *a: SimpleNamespace(status="plain"))
    monkeypatch.setattr(inventory, "plain_file", lambda *a: next(paths))
    monkeypatch.setattr(inventory.os, "open", lambda *a: 42)
    monkeypatch.setattr(inventory.os, "fdopen", lambda *a: Stream(b"abc"))
    original_fstat = inventory.os.fstat
    monkeypatch.setattr(inventory.os, "fstat", lambda fd: next(handles) if fd == 42 else original_fstat(fd))
    return inventory._entry(Path("installation"), "gate.py", inventory._Scan())


def test_path_and_descriptor_ctime_difference_is_accepted(monkeypatch):
    """Mutation: compare path ctime to handle ctime again; an unchanged file is refused."""
    entry = injected_entry(monkeypatch)
    assert (entry.length, entry.sha256) == (3, hashlib.sha256(b"abc").hexdigest())


@pytest.mark.parametrize("field", ["st_ino", "st_size", "st_mtime_ns", "st_dev"])
@pytest.mark.parametrize("checkpoint", ["opening", "reading", "after"])
def test_identity_drift_is_refused_at_each_checkpoint(monkeypatch, field, checkpoint):
    """Mutation: remove the chosen shared field or its checkpoint comparison."""
    changed = {field: 99}
    kwargs = {
        "opening": dict(opened=metadata(st_ctime_ns=50, **changed)),
        "reading": dict(read=metadata(st_ctime_ns=50, **changed)),
        "after": dict(final_path=metadata(**changed)),
    }[checkpoint]
    with pytest.raises(inventory.PathRefused, match={
        "opening": "while opening", "reading": "while reading", "after": "after reading"}[checkpoint]):
        injected_entry(monkeypatch, **kwargs)


@pytest.mark.parametrize("checkpoint", ["opening", "reading", "after"])
def test_like_calls_still_compare_ctime(monkeypatch, checkpoint):
    """Mutation: discard ctime from like-to-like comparisons; rewritten bytes can escape."""
    kwargs = {"opening": dict(opening_path=metadata(st_ctime_ns=99)),
              "reading": dict(read=metadata(st_ctime_ns=99)),
              "after": dict(final_path=metadata(st_ctime_ns=99))}[checkpoint]
    with pytest.raises(inventory.PathRefused, match={
        "opening": "while opening", "reading": "while reading", "after": "after reading"}[checkpoint]):
        injected_entry(monkeypatch, **kwargs)


def test_consent_discovery_contains_no_new_harness_caller():
    """Mutation: restore SharedCaller (or subclass MeteredCaller); discovery must report it."""
    from tests.core.test_consent_inventory import caller_classes
    from g6.core.consent_callers import CALLER_KINDS
    # The release already has three classified harness callers. W4 may introduce none.
    assert not {name for name in caller_classes() - CALLER_KINDS.keys() if name.startswith("g6.harness.")}


@pytest.fixture
def observed_budget(monkeypatch, memory_writer):
    from g6.harness.shared_budget import FAST_REVIEW, SharedBudget
    from g6.harness.workflow_boundary import EventBoundary
    from g6.harness.workflow.typed_schema import validate
    from tests.workflow.test_typed_writer_units import TASK, RUN, SESSION
    record, *_ = memory_writer
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    shared = SharedBudget(FAST_REVIEW, EventBoundary(record, TASK, RUN, SESSION, "unknown"), clock=Clock())
    events = []
    original = type(shared.boundary).write
    def capture(boundary, kind, data):
        # Reuse the writer's existing injected-storage unit fixture; no temp-folder workaround.
        assert validate(kind, dict(data, w_version=1, session_id=boundary.session_id,
                                   seq=0, phase=boundary.phase)) == ()
        result = original(boundary, kind, data)
        assert result.status == "written"
        events.append((kind, data))
        return result
    monkeypatch.setattr(type(shared.boundary), "write", capture)
    return shared, events


def request_stages(events):
    return [data["stage"] for kind, data in events if kind == "request_observed"]


def test_backend_scope_reserves_before_send_and_settles_retries_once(observed_budget):
    """Mutations: reserve after yield, skip the observer, or duplicate sent/settled events."""
    from g6.core.model_calls import note_model_call
    from g6.harness.shared_budget import BudgetRefused
    from g6.reasoning.budget import MeteredCaller
    shared, events = observed_budget
    class Backend:
        def complete(self, system, user, *, max_tokens):
            assert shared.requests in (1, 2) and request_stages(events)[-1] == "reserved"
            note_model_call()
            return "offline"
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        for _ in range(2):
            with shared.stage(minimum_seconds=1):
                with shared.backend_request(Backend(), max_output_chars=100) as caller:
                    assert type(caller) is MeteredCaller
                    assert caller.complete("", "", max_tokens=1) == "offline"
        with pytest.raises(BudgetRefused):
            with shared.backend_request(Backend(), max_output_chars=100):
                pytest.fail("a refused backend scope started")
    assert shared.requests == 2 and not shared._pending
    assert request_stages(events) == ["reserved", "sent", "settled"] * 2 + ["refused", "settled"]
    snapshots = [d for k, d in events if k == "budget_snapshot"]
    assert [d["complete"] for d in snapshots] == [False, True]


@pytest.mark.parametrize("refused", [False, True])
def test_backend_scope_settles_failure_or_later_guard_refusal(observed_budget, refused):
    """Mutations: omit finally settlement, swallow failure, or count a refused note as sent."""
    from g6.core.model_calls import counting, note_model_call
    shared, events = observed_budget
    error = RuntimeError("offline failure")
    def deny():
        raise error
    class Backend:
        def complete(self, system, user, *, max_tokens):
            if refused:
                with counting(before_call=deny):
                    note_model_call()
            else:
                note_model_call()
            raise error
    with pytest.raises(RuntimeError) as caught:
        with shared.backend_request(Backend(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert caught.value is error and shared.requests == 1 and not shared._pending
    assert request_stages(events) == ["reserved", "refused" if refused else "sent", "settled"]


def test_late_thread_keeps_charging_after_backend_scope_exits(observed_budget):
    """Mutation: drop the observer scope and late work bypasses the shared counter."""
    import threading
    from g6.core.model_calls import note_model_call
    shared, events = observed_budget
    proceed, done = threading.Event(), threading.Event()
    errors = []
    def late():
        try:
            assert proceed.wait(5)
            note_model_call()
        except BaseException as error:
            errors.append(error)
        finally:
            done.set()
    class Backend:
        def complete(self, system, user, *, max_tokens):
            thread.start()
            return "pending"
    thread = threading.Thread(target=late)
    try:
        with shared.work(minimum_seconds=1, cleanup_confirmed=False):
            with shared.backend_request(Backend(), max_output_chars=100) as caller:
                caller.complete("", "", max_tokens=1)
        proceed.set()
        assert done.wait(5) and not errors
        assert shared.requests == 2 and len(shared._pending) == 1
        assert request_stages(events) == ["reserved", "settled", "reserved"]
    finally:
        proceed.set()
        if thread.ident is not None:
            thread.join(5)


def test_complete_bytes_breach_stops_improvement_without_outcome(monkeypatch, memory_writer):
    """Mutation: map a bytes breach to hold_learning, or write an outcome event."""
    from g6.harness.protected_observation import record_snapshot
    from g6.harness.workflow_boundary import EventBoundary
    from g6.harness.workflow.typed_schema import validate
    from tests.workflow.test_typed_writer_units import TASK, RUN, SESSION
    record, events, *_ = memory_writer
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    boundary = EventBoundary(record, TASK, RUN, SESSION, "unknown")
    entry = inventory.ManifestEntry("gate.py", 0o100644, 3, "b" * 64)
    before = inventory.ProtectedManifest("a" * 64, (entry,), "complete")
    after = dataclasses.replace(before, entries=(dataclasses.replace(entry, sha256="c" * 64),))
    first = record_snapshot(boundary, before, moment="before")
    last = record_snapshot(boundary, after, moment="after", previous=(before, first.snapshot))
    assert first.snapshot.status == last.snapshot.status == last.breach.status == "written"
    assert [event.kind for event in events] == ["protected_snapshot", "protected_snapshot", "protected_breach"]
    assert events[-1].data["kind"] == "bytes" and events[-1].data["action"] == "stop_improvement"
    assert all(validate(event.kind, event.data) == () for event in events)


def test_hidden_retry_notes_still_draw_from_original_budget(observed_budget):
    """Mutation: stop reserving subsequent notes; a third physical send escapes the cap."""
    from g6.core.model_calls import note_model_call
    from g6.harness.shared_budget import BudgetRefused
    shared, events = observed_budget
    sent = []
    class Backend:
        def complete(self, system, user, *, max_tokens):
            for _ in range(3):
                note_model_call()
                sent.append("offline")
    with pytest.raises(BudgetRefused):
        with shared.backend_request(Backend(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert sent == ["offline"] * 2 and shared.requests == 2 and not shared._pending
    stages = request_stages(events)
    assert stages.count("reserved") == stages.count("sent") == 2
    assert stages.count("refused") == 1 and stages.count("settled") == 3


@pytest.mark.parametrize("noted", [False, True])
def test_only_new_provider_usage_on_admitted_send_is_recorded(observed_budget, noted):
    """Mutation: attach usage without an admitted send, or omit new measured usage."""
    from g6.core.model_calls import note_model_call
    shared, events = observed_budget
    class Backend:
        last_usage = None
        def complete(self, system, user, *, max_tokens):
            if noted:
                note_model_call()
            self.last_usage = {"input_tokens": 3, "output_tokens": 2, "input_chars": 100}
            return "offline"
    with shared.backend_request(Backend(), max_output_chars=100) as caller:
        caller.complete("", "", max_tokens=1)
    settled = next(d for k, d in events if k == "request_observed" and d["stage"] == "settled")
    assert settled["accounting"] == ("provider" if noted else "unavailable")
    assert (settled.get("input_tokens"), settled.get("output_tokens")) == ((3, 2) if noted else (None, None))
