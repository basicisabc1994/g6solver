# SPDX-License-Identifier: Apache-2.0
"""Review-4 regressions and controls; all sends and receipts are offline."""
# ruff: noqa: F811
import threading

import pytest

from g6.core import model_calls
from g6.core.model_calls import note_child_model_calls, note_model_call
from g6.harness.shared_budget import FAST_REVIEW, BudgetRefused, SharedBudget
from tests.harness.test_w4_repair import observed_budget  # noqa: F401
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401


@pytest.mark.parametrize("outer_first", [False, True])
def test_work_exit_keeps_remaining_guard_and_restores_counter_context(observed_budget, outer_first):
    first, events = observed_budget
    second = SharedBudget(FAST_REVIEW, first.boundary, clock=first._clock)
    previous = model_calls._scopes.get()
    contexts = [first.work(minimum_seconds=0, cleanup_confirmed=True),
                second.work(minimum_seconds=0, cleanup_confirmed=True)]
    opened = []
    try:
        for context in contexts:
            context.__enter__()
            opened.append(context)
        early, last = contexts if outer_first else reversed(contexts)
        live = second if outer_first else first
        early.__exit__(None, None, None)
        opened.remove(early)
        note_model_call()
        note_model_call()
        with pytest.raises(BudgetRefused, match="G6_E_BUDGET_EXHAUSTED: requests"):
            note_model_call()
        last.__exit__(None, None, None)
        opened.remove(last)
        end = [data for kind, data in events
               if kind == "budget_snapshot" and data["meter_id"] == live.meter_id][-1]
        assert (live.requests, end["requests"], end["complete"]) == (2, 2, True)
        assert model_calls._scopes.get() == previous
    finally:
        for context in reversed(opened):
            context.__exit__(None, None, None)
        model_calls._scopes.set(previous)


@pytest.mark.parametrize("overlap", [False, True])
def test_live_standalone_guard_is_not_revoked_by_work(observed_budget, overlap):
    shared, _ = observed_budget
    entered, proceed = threading.Event(), threading.Event()
    errors, admitted = [], []

    def standalone():
        try:
            with shared.backend_request(object(), max_output_chars=100):
                entered.set()
                assert proceed.wait(3)
                for _ in range(3):
                    try:
                        note_model_call()
                        admitted.append(1)
                    except BudgetRefused as error:
                        assert str(error) == "G6_E_BUDGET_EXHAUSTED: requests"
        except BaseException as error:
            errors.append(error)

    child = threading.Thread(target=standalone)
    child.start()
    try:
        assert entered.wait(3)
        if overlap:
            with shared.work(minimum_seconds=0, cleanup_confirmed=True):
                proceed.set()
                child.join(3)
        else:
            proceed.set()
    finally:
        proceed.set()
        child.join(3)
    assert not child.is_alive() and not errors, errors
    assert (len(admitted), shared.requests, len(shared._pending)) == (2, 2, 0)


@pytest.mark.parametrize("observer", [False, True], ids=["exit", "observer"])
@pytest.mark.parametrize("metered_child", [False, True], ids=["control", "metered_child"])
def test_receipt_getter_can_join_child_during_either_settlement(observed_budget, observer, metered_child):
    shared, events = observed_budget
    ready, release, done = threading.Event(), threading.Event(), threading.Event()
    children, errors = [], []

    class Backend:
        reads = 0

        @property
        def last_usage(self):
            self.reads += 1
            if self.reads == 1:
                return None
            release.set()
            assert done.wait(0.5), "receipt holds meter lock while waiting for child"
            return {"input_tokens": 1}

    def child_work():
        ready.set()
        try:
            assert release.wait(3)
            if metered_child:
                note_model_call()
        except BaseException as error:
            errors.append(error)
        finally:
            done.set()

    # The observer variant needs room for the original, child and next sends.
    shared = SharedBudget(type(FAST_REVIEW)(60, 3, 6), shared.boundary, clock=shared._clock)
    try:
        with shared.backend_request(Backend(), max_output_chars=100):
            note_model_call()
            child = threading.Thread(target=child_work)
            children.append(child)
            child.start()
            assert ready.wait(3)
            if observer:
                note_model_call()
    finally:
        release.set()
        for child in children:
            child.join(3)
    assert not errors and not any(child.is_alive() for child in children), errors
    assert not shared._pending
    assert shared.requests == 1 + int(observer) + int(metered_child)
    settled = [data["request_id"] for kind, data in events
               if kind == "request_observed" and data["stage"] == "settled"]
    assert len(settled) == len(set(settled)) == shared.requests


@pytest.mark.parametrize("backend_first", [False, True])
@pytest.mark.parametrize("history", [False, True])
def test_work_only_excludes_backend_sends_since_its_start(observed_budget, backend_first, history):
    shared, _ = observed_budget
    shared = SharedBudget(type(FAST_REVIEW)(60, 5, 6), shared.boundary, clock=shared._clock)
    work = shared.work(minimum_seconds=0, cleanup_confirmed=True)
    backend = shared.backend_request(object(), max_output_chars=100)
    outer, inner = (backend, work) if backend_first else (work, backend)
    with outer:
        if history:
            note_child_model_calls(scoped=1, process=1)
        with inner:
            note_model_call()
    assert not shared._pending
    assert shared.requests == 1 + int(history)


def test_closed_standalone_guard_is_inert_in_a_copied_child(observed_budget):
    shared, _ = observed_budget
    release = threading.Event()
    errors = []

    def late():
        try:
            assert release.wait(3)
            note_model_call()
        except BaseException as error:
            errors.append(error)

    with shared.backend_request(object(), max_output_chars=100):
        child = threading.Thread(target=late)
        child.start()
    before = shared.requests
    release.set()
    child.join(3)
    assert not child.is_alive() and not errors
    assert shared.requests == before and not shared._pending


@pytest.mark.parametrize("outer_first", [False, True])
def test_work_exit_keeps_an_intervening_backend_counter_live(observed_budget, outer_first):
    first, _ = observed_budget
    backend_meter = SharedBudget(FAST_REVIEW, first.boundary, clock=first._clock)
    second = SharedBudget(FAST_REVIEW, first.boundary, clock=first._clock)
    previous = model_calls._scopes.get()
    one = first.work(minimum_seconds=0, cleanup_confirmed=True)
    backend = backend_meter.backend_request(object(), max_output_chars=100)
    two = second.work(minimum_seconds=0, cleanup_confirmed=True)
    opened = []
    try:
        for context in (one, backend, two):
            context.__enter__()
            opened.append(context)
        if outer_first:
            one.__exit__(None, None, None)
            opened.remove(one)
        two.__exit__(None, None, None)
        opened.remove(two)
        note_model_call()
        note_model_call()
        with pytest.raises(BudgetRefused, match="G6_E_BUDGET_EXHAUSTED: requests"):
            note_model_call()
        backend.__exit__(None, None, None)
        opened.remove(backend)
        if not outer_first:
            one.__exit__(None, None, None)
            opened.remove(one)
        assert backend_meter.requests == 2 and not backend_meter._pending
        assert model_calls._scopes.get() == previous
    finally:
        for context in reversed(opened):
            context.__exit__(None, None, None)
        model_calls._scopes.set(previous)


def test_observer_rechecks_backend_lifetime_after_reading_receipt(observed_budget):
    shared, _ = observed_budget
    read, closed = threading.Event(), threading.Event()
    errors = []

    def send():
        try:
            note_model_call()
        except BaseException as error:
            errors.append(error)

    with shared.work(minimum_seconds=0, cleanup_confirmed=True):
        with shared.backend_request(object(), max_output_chars=100):
            first = threading.Thread(target=send)
            first.start()
            first.join(3)
            assert not first.is_alive()
            from g6.harness.shared_budget import _REQUEST
            member = _REQUEST.get()
            original = member.finish

            def finish(ticket, **kwargs):
                original(ticket, **kwargs)
                if kwargs.get("final") is False:
                    read.set()
                    assert closed.wait(3)

            member.finish = finish
            child = threading.Thread(target=send)
            child.start()
            try:
                assert read.wait(3)
            except BaseException:
                closed.set()
                child.join(3)
                raise
        closed.set()
        child.join(3)
        assert not child.is_alive() and not errors, errors
    assert shared.requests == 2 and not shared._pending


@pytest.mark.parametrize("parent_closed", [False, True])
def test_child_work_never_unwinds_an_inherited_counter(observed_budget, parent_closed):
    parent, _ = observed_budget
    child_meter = SharedBudget(FAST_REVIEW, parent.boundary, clock=parent._clock)
    release = threading.Event()
    errors = []

    def child_work():
        try:
            assert release.wait(3)
            with child_meter.work(minimum_seconds=0, cleanup_confirmed=True):
                note_model_call()
        except BaseException as error:
            errors.append(error)

    with parent.work(minimum_seconds=0, cleanup_confirmed=True):
        child = threading.Thread(target=child_work)
        child.start()
        if not parent_closed:
            release.set()
            child.join(3)
    release.set()
    child.join(3)
    assert not child.is_alive() and not errors, errors
    assert child_meter.requests == 1 and not child_meter._works


@pytest.mark.parametrize("backend_closes_early", [False, True])
@pytest.mark.parametrize("history", [0, 2])
def test_preexisting_history_cannot_hide_imports_after_backend_closes(observed_budget, backend_closes_early, history):
    shared, _ = observed_budget
    shared = SharedBudget(type(FAST_REVIEW)(60, 10, 6), shared.boundary, clock=shared._clock)
    backend = shared.backend_request(object(), max_output_chars=100)
    work = shared.work(minimum_seconds=0, cleanup_confirmed=True)
    opened = []
    previous = model_calls._scopes.get()
    try:
        backend.__enter__()
        opened.append(backend)
        note_child_model_calls(scoped=history, process=history)
        work.__enter__()
        opened.append(work)
        if backend_closes_early:
            backend.__exit__(None, None, None)
            opened.remove(backend)
        note_child_model_calls(scoped=3, process=3)
        work.__exit__(None, None, None)
        opened.remove(work)
        if not backend_closes_early:
            backend.__exit__(None, None, None)
            opened.remove(backend)
        assert shared.requests == 1 + history + 3 and not shared._pending
        assert model_calls._scopes.get() == previous
    finally:
        for context in reversed(opened):
            context.__exit__(None, None, None)
        model_calls._scopes.set(previous)
