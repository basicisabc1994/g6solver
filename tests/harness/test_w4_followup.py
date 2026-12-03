# SPDX-License-Identifier: Apache-2.0
"""Review-4 regressions and controls; all sends and receipts are offline."""
# ruff: noqa: F811
import contextvars
import threading
from contextlib import nullcontext

import pytest

from g6.core import model_calls
from g6.core.model_calls import counting, note_child_model_calls, note_model_call
from g6.harness.shared_budget import FAST_REVIEW, BudgetRefused, SharedBudget
from tests.harness.test_w4_repair import observed_budget  # noqa: F401
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401


@pytest.mark.parametrize("outer_first", [True, False], ids=["outer_first", "lifo_control"])
@pytest.mark.parametrize("with_work", [False, True], ids=["standalone", "inside_work"])
def test_backend_exit_preserves_other_meter_ticket_family(observed_budget, outer_first, with_work):
    """Resetting to an entry token loses the survivor's tickets and double-charges its next send."""
    def exercise():
        from g6.harness import shared_budget as sb

        first, events = observed_budget
        second = SharedBudget(FAST_REVIEW, first.boundary, clock=first._clock)
        meters = [first, second]
        early, last = (0, 1) if outer_first else (1, 0)
        survivor = meters[last]
        work = survivor.work(minimum_seconds=0, cleanup_confirmed=True) if with_work else nullcontext()
        before = model_calls.model_calls()
        with work:
            contexts = [meter.backend_request(object(), max_output_chars=100) for meter in meters]
            for context in contexts:
                context.__enter__()
            note_model_call()
            contexts[early].__exit__(None, None, None)
            note_model_call()
            with pytest.raises(BudgetRefused, match="^G6_E_BUDGET_EXHAUSTED: requests$"):
                note_model_call()
            contexts[last].__exit__(None, None, None)
        breaches = [data for kind, data in events if kind == "limit_reached" and data["action"] == "breach"]
        assert (survivor.requests, survivor._tainted, len(survivor._pending), len(breaches)) == (2, False, 0, 0)
        assert meters[early].requests == 1 and not meters[early]._pending
        assert model_calls.model_calls() == before + 2
        if with_work:
            end = [data for kind, data in events if kind == "budget_snapshot"
                   and data["meter_id"] == survivor.meter_id][-1]
            assert end["complete"]
        assert not model_calls._scopes.get() and not sb._COUNTS.get() and sb._REQUEST.get() is None

    contextvars.Context().run(exercise)


@pytest.mark.parametrize("later_order", [(1, 2), (2, 1)], ids=["middle_then_last", "last_then_middle"])
def test_three_backend_meters_keep_both_surviving_families(observed_budget, later_order):
    """Dropping either survivor after the first exit duplicates a later send during reconciliation."""
    def exercise():
        from g6.harness import shared_budget as sb

        first, events = observed_budget
        meters = [SharedBudget(type(FAST_REVIEW)(60, 3, 6), first.boundary, clock=first._clock)
                  for _ in range(3)]
        contexts = [meter.backend_request(object(), max_output_chars=100) for meter in meters]
        before = model_calls.model_calls()
        for context in contexts:
            context.__enter__()
        note_model_call()
        contexts[0].__exit__(None, None, None)
        note_model_call()  # Both remaining live families own this send.
        early, last = later_order
        contexts[early].__exit__(None, None, None)
        note_model_call()
        with pytest.raises(BudgetRefused, match="^G6_E_BUDGET_EXHAUSTED: requests$"):
            note_model_call()
        contexts[last].__exit__(None, None, None)
        assert [(meter.requests, meter._tainted, len(meter._pending)) for meter in meters] == [
            (1 if index == 0 else 2 if index == early else 3, False, 0) for index in range(3)]
        assert not [data for kind, data in events if kind == "limit_reached" and data["action"] == "breach"]
        assert model_calls.model_calls() == before + 3
        assert not model_calls._scopes.get() and not sb._COUNTS.get() and sb._REQUEST.get() is None

    contextvars.Context().run(exercise)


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
            member = _REQUEST.get()[-1]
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


@pytest.mark.parametrize("foreign", [False, True], ids=["control_plain", "foreign"])
@pytest.mark.parametrize("foreign_first", [False, True], ids=["drain", "foreign_exit"])
def test_foreign_counter_overlap_refuses_before_losing_guards(observed_budget, foreign, foreign_first):
    """Removing the foreign-scope check permits an unreserved note or a falsely complete end."""
    def exercise():
        first, events = observed_budget
        second = SharedBudget(FAST_REVIEW, first.boundary, clock=first._clock)
        one = first.work(minimum_seconds=0, cleanup_confirmed=True)
        two = second.work(minimum_seconds=0, cleanup_confirmed=True)
        one.__enter__()
        external = counting() if foreign else None
        if external is not None:
            external.__enter__()
        two.__enter__()
        scopes = model_calls._scopes.get()
        try:
            if foreign:
                with pytest.raises(BudgetRefused, match="G6_E_COUNTER_SCOPE_ORDER:.*foreign core scope"):
                    one.__exit__(None, None, None)
                assert model_calls._scopes.get() == scopes
                assert first._tainted and second._tainted
                if foreign_first:
                    external.__exit__(None, None, None)
                    external = None
                    # The foreign reset removed live B's guard. Ended A's remaining
                    # guard is inert; B must still refuse its lost-scope completion.
                    note_model_call()
                else:
                    with pytest.raises(BudgetRefused, match="G6_E_COUNTER_SCOPE_ORDER"):
                        note_model_call()
                assert (first.requests, second.requests) == (0, 0)
                second.snapshot(complete=True)
                ends = [data for kind, data in events if kind == "budget_snapshot"]
                assert all(not data["complete"] for data in ends)
                before_drain = model_calls._scopes.get()
                if foreign_first:
                    with pytest.raises(BudgetRefused, match="G6_E_COUNTER_SCOPE_ORDER"):
                        two.__exit__(None, None, None)
                else:
                    # B itself can exit safely. Retained refused A must not force a
                    # second refusal that interrupts the host's foreign-scope cleanup.
                    two.__exit__(None, None, None)
                # A safe B reset may remove B, but never the still-live foreign scope.
                if not foreign_first:
                    assert model_calls._scopes.get() == scopes[:-1]
                else:
                    assert model_calls._scopes.get() == before_drain
            else:
                one.__exit__(None, None, None)
                note_model_call()
                note_model_call()
                with pytest.raises(BudgetRefused, match="G6_E_BUDGET_EXHAUSTED: requests"):
                    note_model_call()
                two.__exit__(None, None, None)
                assert second.requests == 2
                assert not model_calls._scopes.get()
        finally:
            # Dispose of deliberately refused generators in their owning context, after all
            # user scopes have ended; no note is made during this test-only cleanup.
            for context in (two, one):
                try:
                    context.__exit__(None, None, None)
                except BudgetRefused:
                    pass
            if external is not None:
                external.__exit__(None, None, None)
            from g6.harness import shared_budget as sb
            for entry in reversed(sb._COUNTS.get()):
                if not entry.drained:
                    entry.counter.__exit__(None, None, None)
                    entry.drained = True
                    sb._REFUSED_COUNTS.pop(id(entry), None)
            sb._COUNTS.set(())
            model_calls._scopes.set(())
    contextvars.Context().run(exercise)


@pytest.mark.parametrize("lost", [False, True], ids=["control_lifo", "foreign_reset"])
def test_lost_work_refuses_completion_without_resetting_later_guard(observed_budget, lost):
    """A missing own guard forbids completion without poisoning unrelated later work."""
    from g6.harness import shared_budget as sb

    def exercise():
        shared, events = observed_budget
        retained = set(sb._REFUSED_COUNTS)
        enclosing = counting()
        enclosing.__enter__()
        work = shared.work(minimum_seconds=0, cleanup_confirmed=True)
        work.__enter__()
        if lost:
            enclosing.__exit__(None, None, None)
        admitted = 0
        for _ in range(3):
            try:
                note_model_call()
                admitted += 1
            except BudgetRefused:
                pass
        later = SharedBudget(FAST_REVIEW, shared.boundary, clock=shared._clock)
        try:
            with later.work(minimum_seconds=0, cleanup_confirmed=True):
                scopes = model_calls._scopes.get()
                error = None
                try:
                    work.__exit__(None, None, None)
                except BudgetRefused as exc:
                    error = str(exc)
                assert model_calls._scopes.get() == scopes
                assert not later._tainted
                note_model_call()
                note_model_call()
                with pytest.raises(BudgetRefused, match="G6_E_BUDGET_EXHAUSTED: requests"):
                    note_model_call()
            end = [data for kind, data in events
                   if kind == "budget_snapshot" and data["meter_id"] == shared.meter_id][-1]
            if lost:
                assert error and error.startswith("G6_E_COUNTER_SCOPE_ORDER"), error
                assert shared._tainted and not end["complete"]
                assert (admitted, shared.requests) == (3, 0)
            else:
                assert error is None and end["complete"]
                assert (admitted, shared.requests) == (2, 2)
            assert later.requests == 2 and not later._pending
        finally:
            if not lost:
                enclosing.__exit__(None, None, None)
            # All test work has ended; only now dispose our retained core generators.
            for key in set(sb._REFUSED_COUNTS) - retained:
                entry = sb._REFUSED_COUNTS.pop(key)
                if not entry.drained:
                    entry.counter.__exit__(None, None, None)
                    entry.drained = True

    contextvars.Context().run(exercise)


@pytest.mark.parametrize("refused", [False, True], ids=["control_clean", "child_refusal"])
def test_child_refusal_leaves_drained_parent_inert_and_untainted(observed_budget, refused):
    """A copied sibling may still note after the parent drains and another child refuses."""
    from g6.harness import shared_budget as sb

    def exercise():
        parent, events = observed_budget
        child = SharedBudget(FAST_REVIEW, parent.boundary, clock=parent._clock)
        with parent.work(minimum_seconds=0, cleanup_confirmed=True):
            sibling_context = contextvars.copy_context()
            child_context = contextvars.copy_context()
            parent_entry = sb._COUNTS.get()[-1]
        assert parent_entry.drained and not parent._tainted

        def child_work():
            retained = set(sb._REFUSED_COUNTS)
            try:
                if refused:
                    work = child.work(minimum_seconds=0, cleanup_confirmed=True)
                    work.__enter__()
                    with counting():
                        with pytest.raises(BudgetRefused, match="G6_E_COUNTER_SCOPE_ORDER"):
                            work.__exit__(None, None, None)
                else:
                    with child.work(minimum_seconds=0, cleanup_confirmed=True):
                        note_model_call()
            finally:
                for key in set(sb._REFUSED_COUNTS) - retained:
                    entry = sb._REFUSED_COUNTS.pop(key)
                    if not entry.drained:
                        entry.counter.__exit__(None, None, None)
                        entry.drained = True

        child_context.run(child_work)
        sibling_context.run(note_model_call)
        assert not parent_entry.refused and not parent._tainted
        assert parent.requests == 0 and not parent._pending
        assert child._tainted is refused
        end = [data for kind, data in events
               if kind == "budget_snapshot" and data["meter_id"] == parent.meter_id][-1]
        assert end["complete"]

    contextvars.Context().run(exercise)


@pytest.mark.parametrize("backend_closed", [False, True], ids=["control_live", "closed"])
@pytest.mark.parametrize("sibling", [False, True], ids=["child_work", "sibling"])
def test_preexisting_family_subtracts_only_this_works_overlap(observed_budget, backend_closed, sibling):
    """Family growth outside the work must not hide its three later imported sends."""
    shared, events = observed_budget
    shared = SharedBudget(type(FAST_REVIEW)(60, 5, 6), shared.boundary, clock=shared._clock)
    entered, release, imported = threading.Event(), threading.Event(), threading.Event()
    errors = []

    def child():
        try:
            if sibling:
                assert release.wait(3)
                note_child_model_calls(scoped=2, process=2)
                imported.set()
            else:
                with shared.work(minimum_seconds=0, cleanup_confirmed=True):
                    entered.set()
                    assert release.wait(3)
                    note_child_model_calls(scoped=3, process=3)
        except BaseException as error:
            errors.append(error)

    backend = shared.backend_request(object(), max_output_chars=100)
    backend.__enter__()
    thread = threading.Thread(target=child)
    thread.start()
    try:
        if sibling:
            with shared.work(minimum_seconds=0, cleanup_confirmed=True):
                release.set()
                assert imported.wait(3)
                if backend_closed:
                    backend.__exit__(None, None, None)
                    backend = None
                note_child_model_calls(scoped=3, process=3)
        else:
            assert entered.wait(3)
            note_child_model_calls(scoped=2, process=2)
            if backend_closed:
                backend.__exit__(None, None, None)
                backend = None
            release.set()
        thread.join(3)
        assert not thread.is_alive() and not errors, errors
    finally:
        release.set()
        thread.join(3)
        if backend is not None:
            backend.__exit__(None, None, None)
    assert shared.requests == 6 and not shared._pending
    end = [data for kind, data in events if kind == "budget_snapshot"][-1]
    assert end["complete"] is False


@pytest.mark.parametrize("refused", [False, True], ids=["control_clean", "refused"])
def test_refused_counter_collection_cannot_reset_later_live_work(observed_budget, refused):
    """Dropping a refused counter must not defer its unsafe reset to garbage collection."""
    import gc
    from g6.harness import shared_budget as sb

    shared, _ = observed_budget
    previous_scopes, previous_counts = model_calls._scopes.get(), sb._COUNTS.get()
    retained = set(sb._REFUSED_COUNTS)

    def refuse_then_restore():
        one = shared.work(minimum_seconds=0)
        second = SharedBudget(FAST_REVIEW, shared.boundary, clock=shared._clock)
        two = second.work(minimum_seconds=0)
        one.__enter__()
        with counting():
            two.__enter__()
            with pytest.raises(BudgetRefused, match="G6_E_COUNTER_SCOPE_ORDER"):
                one.__exit__(None, None, None)
            two.__exit__(None, None, None)
        model_calls._scopes.set(previous_scopes)
        sb._COUNTS.set(previous_counts)

    if refused:
        refuse_then_restore()
    live = SharedBudget(FAST_REVIEW, shared.boundary, clock=shared._clock)
    with live.work(minimum_seconds=0, cleanup_confirmed=True):
        gc.collect()
        note_model_call()
        note_model_call()
        with pytest.raises(BudgetRefused, match="G6_E_BUDGET_EXHAUSTED: requests"):
            note_model_call()
    assert live.requests == 2
    # No scopes from this test remain live; explicitly dispose of its retained refusals.
    for key in set(sb._REFUSED_COUNTS) - retained:
        entry = sb._REFUSED_COUNTS.pop(key)
        entry.counter.__exit__(None, None, None)
        entry.drained = True
    model_calls._scopes.set(previous_scopes)


@pytest.mark.parametrize("history", ["control", "abandoned", "refused"])
def test_old_work_collection_preserves_later_guards(observed_budget, history):
    """Finalizing a detached old opening must not poison or reset ordinary later work."""
    import gc
    from g6.harness import shared_budget as sb

    def exercise():
        first, events = observed_budget
        retained = set(sb._REFUSED_COUNTS)
        variables = (model_calls._scopes, sb._COUNTS, sb._WORK, sb._ACTIVE, sb._REQUEST)
        before = [variable.get() for variable in variables]
        old = None
        if history != "control":
            enclosing = counting()
            enclosing.__enter__()
            one = first.work(minimum_seconds=0, cleanup_confirmed=True)
            one.__enter__()
            if history == "refused":
                with counting():
                    with pytest.raises(BudgetRefused, match="G6_E_COUNTER_SCOPE_ORDER"):
                        one.__exit__(None, None, None)
            # The host's enclosing core scope has ended, but the old work's generator
            # survives until collection. No live foreign scope remains to cross.
            enclosing.__exit__(None, None, None)
            old = [one]
            old.append(old)
            del one
        live = SharedBudget(FAST_REVIEW, first.boundary, clock=first._clock)
        with live.work(minimum_seconds=0, cleanup_confirmed=True):
            old = None
            gc.collect()
            assert not first._works
            note_model_call()
            note_model_call()
            with pytest.raises(BudgetRefused, match="G6_E_BUDGET_EXHAUSTED: requests"):
                note_model_call()
        assert live.requests == 2 and not live._pending
        end = [data for kind, data in events if kind == "budget_snapshot"
               and data["meter_id"] == live.meter_id][-1]
        assert end["complete"] is True
        # No work from this test is live; dispose retained counters in their owning context.
        for key in set(sb._REFUSED_COUNTS) - retained:
            entry = sb._REFUSED_COUNTS.pop(key)
            if not entry.drained:
                entry.counter.__exit__(None, None, None)
                entry.drained = True
        for variable, value in zip(variables, before):
            variable.set(value)

    contextvars.Context().run(exercise)


@pytest.mark.parametrize("deferred", [False, True], ids=["control_drained", "closed_deferred"])
@pytest.mark.parametrize("drain_first", [False, True], ids=["before_drain", "after_drain"])
def test_ended_parent_is_immune_to_child_refusal(observed_budget, deferred, drain_first):
    """Normal exit ends the guard even when another meter delays its counter drain."""
    from g6.harness import shared_budget as sb

    def exercise():
        parent, events = observed_budget
        blocker = SharedBudget(FAST_REVIEW, parent.boundary, clock=parent._clock)
        child = SharedBudget(FAST_REVIEW, parent.boundary, clock=parent._clock)
        parent_work = parent.work(minimum_seconds=0, cleanup_confirmed=True)
        blocker_work = blocker.work(minimum_seconds=0, cleanup_confirmed=True)
        parent_work.__enter__()
        entry = sb._COUNTS.get()[-1]
        sibling, copied_child = contextvars.copy_context(), contextvars.copy_context()
        if deferred:
            blocker_work.__enter__()
        blocker_open = deferred
        parent_work.__exit__(None, None, None)
        assert entry.closing and entry.drained is not deferred
        assert not parent._works and not parent._tainted

        def refuse_child():
            retained = set(sb._REFUSED_COUNTS)
            try:
                work = child.work(minimum_seconds=0, cleanup_confirmed=True)
                work.__enter__()
                with counting():
                    with pytest.raises(BudgetRefused, match="G6_E_COUNTER_SCOPE_ORDER"):
                        work.__exit__(None, None, None)
            finally:
                # Dispose only this child's counters, in their owning context after exit.
                for key in set(sb._REFUSED_COUNTS) - retained:
                    owned = sb._REFUSED_COUNTS[key]
                    if owned.meter is child:
                        owned.counter.__exit__(None, None, None)
                        owned.drained = True
                        sb._REFUSED_COUNTS.pop(key)

        try:
            copied_child.run(refuse_child)
            if blocker_open and drain_first:
                blocker_work.__exit__(None, None, None)
                blocker_open = False
            sibling.run(note_model_call)
            assert not entry.refused and not parent._tainted
            assert parent.requests == 0 and not parent._pending
            assert child._tainted and not child._works
            end = [data for kind, data in events
                   if kind == "budget_snapshot" and data["meter_id"] == parent.meter_id][-1]
            assert end["complete"]
            if blocker_open:
                note_model_call()
                note_model_call()
                with pytest.raises(BudgetRefused, match="G6_E_BUDGET_EXHAUSTED: requests"):
                    note_model_call()
                assert blocker.requests == 2 and not blocker._tainted
        finally:
            if blocker_open:
                blocker_work.__exit__(None, None, None)

    contextvars.Context().run(exercise)


@pytest.mark.parametrize("first_refuses", [False, True], ids=["control_clean", "live_refusal"])
@pytest.mark.parametrize("drain_first", [False, True], ids=["before_drain", "after_drain"])
def test_parent_ends_between_two_child_refusals(observed_budget, first_refuses, drain_first):
    """Three meters: a parent's ended guard ignores even an earlier live refusal."""
    from g6.harness import shared_budget as sb

    def exercise():
        parent, events = observed_budget
        children = [SharedBudget(FAST_REVIEW, parent.boundary, clock=parent._clock) for _ in range(2)]
        parent_work = parent.work(minimum_seconds=0, cleanup_confirmed=True)
        blocker = children[1].work(minimum_seconds=0, cleanup_confirmed=True)
        parent_work.__enter__()
        entry = sb._COUNTS.get()[-1]
        sibling = contextvars.copy_context()
        contexts = [contextvars.copy_context(), contextvars.copy_context()]

        def child_exit(meter, refused):
            retained = set(sb._REFUSED_COUNTS)
            work = meter.work(minimum_seconds=0, cleanup_confirmed=True)
            work.__enter__()
            try:
                if refused:
                    with counting():
                        with pytest.raises(BudgetRefused, match="G6_E_COUNTER_SCOPE_ORDER"):
                            work.__exit__(None, None, None)
                else:
                    work.__exit__(None, None, None)
            finally:
                for key in set(sb._REFUSED_COUNTS) - retained:
                    owned = sb._REFUSED_COUNTS[key]
                    if owned.meter is meter:
                        owned.counter.__exit__(None, None, None)
                        owned.drained = True
                        sb._REFUSED_COUNTS.pop(key)

        contexts[0].run(child_exit, children[0], first_refuses)
        assert entry.refused is first_refuses and parent._tainted is first_refuses
        blocker.__enter__()
        blocker_open = True
        parent_work.__exit__(None, None, None)
        assert entry.closing and not entry.drained and not parent._works
        try:
            contexts[1].run(child_exit, children[1], True)
            if drain_first:
                blocker.__exit__(None, None, None)
                blocker_open = False
            sibling.run(note_model_call)
            assert entry.refused is first_refuses and parent._tainted is first_refuses
            assert parent.requests == 0 and not parent._pending
            end = [data for kind, data in events
                   if kind == "budget_snapshot" and data["meter_id"] == parent.meter_id][-1]
            assert end["complete"] is not first_refuses
            # Each requested child refusal still fails; the ended parent's guard is inert.
            assert children[0]._tainted is first_refuses and children[1]._tainted
        finally:
            if blocker_open:
                blocker.__exit__(None, None, None)
            sb._REFUSED_COUNTS.pop(id(entry), None)

    contextvars.Context().run(exercise)
