# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review w4f2: what one shared budget records for a refusal, a child's sends, two threads, nesting and a second
meter. No model, no host program, no network: every backend here is a local stand-in."""
import threading

import pytest

from tests.harness.w4_kit import Clock, boundary, typed_events  # noqa: F401


def _budget(boundary, clock=None, ceilings=None, **kwargs):
    from g6.harness.shared_budget import FAST_REVIEW, SharedBudget
    return SharedBudget(ceilings or FAST_REVIEW, boundary, clock=clock or Clock(), **kwargs)


def _requests(boundary):
    """Each request's stages in order, by request, in order of first appearance."""
    observed = [e for e in typed_events(boundary) if e.kind == "request_observed"]
    return [[e.data["stage"] for e in observed if e.data["request_id"] == key]
            for key in dict.fromkeys(e.data["request_id"] for e in observed)]


class Refused(RuntimeError):
    pass


def _deny():
    raise Refused("a guard further in refuses this note")


class Noting:
    def __init__(self):
        self.sends = 0

    def complete(self, system, user, *, max_tokens):
        from g6.core.model_calls import note_model_call
        note_model_call()
        self.sends += 1
        return "offline"


# -- B1: the shared guard's own time refusal leaves no refused fact, and marks tokens unknown ----------------------------

def test_control_a_later_guards_refusal_is_recorded_as_refused(boundary):
    from g6.core.model_calls import counting, note_model_call

    class Backend:
        def complete(self, system, user, *, max_tokens):
            with counting(before_call=_deny):
                note_model_call()

    shared = _budget(boundary)
    with pytest.raises(Refused):
        with shared.backend_request(Backend(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert _requests(boundary) == [["reserved", "refused", "settled"]]


def test_a_send_refused_by_the_shared_guard_at_the_deadline_is_recorded_as_refused(boundary):
    """Contract: 'Refused reservations have both refused and settled observations.' The reservation is admitted in
    time; the deadline passes before the backend notes its send; the shared guard refuses the note (the send does
    not happen). The ticket was never marked observed, so the exit settles it as if it were a quiet call."""
    from g6.harness.shared_budget import BudgetRefused
    clock = Clock()
    shared, backend = _budget(boundary, clock), Noting()

    class Slow:
        def complete(self, system, user, *, max_tokens):
            clock.now = 61                                   # the deadline passes inside the attempt, before the send
            return backend.complete(system, user, max_tokens=max_tokens)

    with pytest.raises(BudgetRefused):
        with shared.backend_request(Slow(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert backend.sends == 0 and shared.requests == 1 and not shared._pending       # control: nothing was sent
    assert _requests(boundary) == [["reserved", "refused", "settled"]], _requests(boundary)


def test_a_send_refused_by_the_shared_guard_does_not_make_measured_tokens_unknown(boundary):
    """Same refusal after a measured request: nothing was sent, yet both measured totals leave the snapshot."""
    from g6.harness.shared_budget import BudgetRefused
    clock = Clock()
    shared, backend = _budget(boundary, clock), Noting()
    ticket = shared.reserve_request()
    shared.sent(ticket)
    shared.settle_request(ticket, usage={"input_tokens": 3, "output_tokens": 2})
    measured = shared.snapshot()
    assert measured.status == "written"

    class Slow:
        def complete(self, system, user, *, max_tokens):
            clock.now = 61
            return backend.complete(system, user, max_tokens=max_tokens)

    with pytest.raises(BudgetRefused):
        with shared.backend_request(Slow(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert backend.sends == 0
    events = typed_events(boundary)
    during = next(e for e in events if e.event_id == measured.event_id).data
    assert (during["input_tokens"], during["output_tokens"]) == (3, 2)             # control: known before
    end = typed_events(boundary)[-1] if shared.snapshot().status == "written" else None
    assert end is not None and (end.data.get("input_tokens"), end.data.get("output_tokens")) == (3, 2), end.data


# -- B2: a refused note becomes a sent fact when a supervised child's count arrives -------------------------------------

def test_control_a_refused_note_alone_stays_refused_and_charged_once(boundary):
    from g6.core.model_calls import counting, note_model_call

    class Backend:
        def complete(self, system, user, *, max_tokens):
            try:
                with counting(before_call=_deny):
                    note_model_call()
            except Refused:
                pass
            return "offline"

    shared = _budget(boundary)
    with shared.backend_request(Backend(), max_output_chars=100) as caller:
        caller.complete("", "", max_tokens=1)
    assert _requests(boundary) == [["reserved", "refused", "settled"]] and shared.requests == 1


def test_a_refused_note_followed_by_a_childs_imported_send_is_not_a_sent_fact(boundary):
    """The existing test's property ('An observer before a later refusal cannot establish a send') with one more
    fact: a supervised child's send is imported afterwards (note_child_model_calls). The per-ticket check reads
    the scope's count, which the import raised, so the refused ticket is recorded sent, and its retained charge
    absorbs the child's send: one request charged for a refused reservation plus one real send."""
    from g6.core.model_calls import counting, note_child_model_calls, note_model_call

    class Backend:
        def complete(self, system, user, *, max_tokens):
            try:
                with counting(before_call=_deny):
                    note_model_call()                        # refused before it is sent
            except Refused:
                pass
            note_child_model_calls(scoped=1, process=1)      # the child it then ran made one send
            return "offline"

    shared = _budget(boundary)
    with shared.backend_request(Backend(), max_output_chars=100) as caller:
        caller.complete("", "", max_tokens=1)
    from pathlib import Path
    contract = " ".join((Path(__file__).resolve().parents[2] / "docs/product_global_specs/w4_foundation_contract.md")
                        .read_text(encoding="utf-8").split())
    # LEAD NOTE 2026-11-30 (W4G-11, revised): `core.model_calls` shows the meter the same for this order as for one
    # plain send, so the ruling makes it a stated Limit: the ticket reads sent and exactly one request is charged, one
    # fewer than admitted plus imported. Only this assertion changed (it expected refused and 2, and its one-line
    # comment said so); the rest of the test is unchanged.
    assert (_requests(boundary), shared.requests) == ([["reserved", "sent", "settled"]], 1), (
        _requests(boundary), shared.requests)
    assert ("Limit: the count rises the same way for an admitted request that passed every guard and for a child's "
            "imported send, and `core.model_calls` gives the meter no signal between a later guard's refusal and the "
            "next import; when a later guard refuses an admitted request and a child's send is imported into the same "
            "backend context before the meter next reads that ticket's fate, the meter records the ticket `sent` and "
            "charges one request fewer than it admitted and imported.") in contract


# -- B3: two sends noted by two threads in one backend context -----------------------------------------------------------

def test_control_two_sends_one_after_the_other_are_two_sent_requests(boundary):
    from g6.core.model_calls import note_model_call

    class Backend:
        def complete(self, system, user, *, max_tokens):
            note_model_call()
            note_model_call()
            return "offline"

    shared = _budget(boundary)
    with shared.backend_request(Backend(), max_output_chars=100) as caller:
        caller.complete("", "", max_tokens=1)
    assert _requests(boundary) == [["reserved", "sent", "settled"]] * 2 and shared.requests == 2


def test_two_sends_noted_by_two_threads_are_two_sent_requests_and_no_overrun(boundary):
    """Thread A passes the shared guard (its ticket is observed) and is held just before the count is raised; the
    main thread notes its own send. The guard settles A's ticket against a count A has not reached yet: A's
    admitted send is recorded refused, and at exit the scope's two notes against one sent ticket charge a third
    request, which is recorded as a breach of a ceiling of two that two sends never crossed.

    The hold is a second observer inside thread A's scope, so the order is fixed; without it the same order needs
    a thread switch between the guard's return and core.model_calls' increment."""
    from g6.core.model_calls import counting, note_model_call
    reached, release, sends, errors = threading.Event(), threading.Event(), [], []

    def hold():
        reached.set()
        assert release.wait(10)

    def other():
        try:
            with counting(before_call=hold):
                note_model_call()
            sends.append("thread")
        except BaseException as error:  # noqa: BLE001 - reported below
            errors.append(error)

    class Backend:
        def complete(self, system, user, *, max_tokens):
            thread = threading.Thread(target=other)
            thread.start()
            try:
                assert reached.wait(10)
                note_model_call()
                sends.append("main")
            finally:
                release.set()
                thread.join(10)
            return "offline"

    shared = _budget(boundary)
    with shared.backend_request(Backend(), max_output_chars=100) as caller:
        caller.complete("", "", max_tokens=1)
    assert sorted(sends) == ["main", "thread"] and not errors          # control: both sends were admitted and made
    breaches = [e.data for e in typed_events(boundary) if e.kind == "limit_reached" and e.data["action"] == "breach"]
    assert (_requests(boundary), shared.requests, len(breaches)) == ([["reserved", "sent", "settled"]] * 2, 2, 0), (
        _requests(boundary), shared.requests, breaches)


def test_control_many_threads_never_reserve_more_than_the_ceiling(boundary):
    """Passing: reserve_request and reserve_run hold one lock; eight threads cannot admit more than the ceiling,
    and the lock is free afterwards."""
    from g6.harness.shared_budget import BudgetRefused, SLOW_REVIEW
    shared = _budget(boundary, ceilings=SLOW_REVIEW)
    start, admitted, refused = threading.Barrier(8), [], []

    def reserve():
        start.wait(10)
        for _ in range(4):
            try:
                admitted.append(shared.reserve_request())
            except BudgetRefused:
                refused.append(1)
            try:
                shared.reserve_run(minimum_seconds=0)
            except BudgetRefused:
                pass

    threads = [threading.Thread(target=reserve) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert len(admitted) == SLOW_REVIEW.requests == shared.requests and len(refused) == 32 - SLOW_REVIEW.requests
    assert shared.runs == SLOW_REVIEW.runs
    assert len({ticket.request_id for ticket in admitted}) == len(admitted)
    got = []
    probe = threading.Thread(target=lambda: got.append(shared._lock.acquire(timeout=5) and (shared._lock.release() or True)))
    probe.start()
    probe.join(10)
    assert got == [True]


# -- B4: a backend context inside a backend context charges one send three times ----------------------------------------

def test_one_send_through_a_nested_backend_context_is_not_recorded_as_an_overrun(boundary):
    """A backend whose own complete() opens backend_request on the same meter (a wrapper that meters what it
    delegates to). One send: two reservations, and then the outer exit charges the inner context's note again as
    an 'imported scoped count'. With a ceiling of two that is a recorded breach for one send."""
    shared, inner = _budget(boundary), Noting()

    class Wrapping:
        def complete(self, system, user, *, max_tokens):
            with shared.backend_request(inner, max_output_chars=100) as caller:
                return caller.complete(system, user, max_tokens=max_tokens)

    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        with shared.backend_request(Wrapping(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert inner.sends == 1
    events = typed_events(boundary)
    breaches = [e.data for e in events if e.kind == "limit_reached" and e.data["action"] == "breach"]
    assert shared.requests <= 2 and not breaches, (shared.requests, breaches)
    assert events[-1].data["complete"] is True


# -- B5: a second meter open around the first can never end complete ------------------------------------------------------

def test_control_one_meter_with_one_settled_request_ends_complete(boundary):
    shared = _budget(boundary)
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        with shared.backend_request(Noting(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert not shared._pending and typed_events(boundary)[-1].data["complete"] is True


def test_an_outer_meter_around_another_meters_request_settles_what_it_reserved(boundary):
    """An improvement budget open around a review budget (two scopes, two meters, one context). The inner
    meter's backend context settles its own ticket. The outer meter's guard also reserves one for the same note,
    in a list nobody keeps, so that reservation stays pending for good and the outer work can never end
    complete, though its only request was sent, answered and its cleanup confirmed."""
    from g6.harness.shared_budget import IMPROVEMENT
    outer = _budget(boundary, ceilings=IMPROVEMENT, scope="improvement")
    inner = _budget(boundary)
    with outer.work(minimum_seconds=1, cleanup_confirmed=True):
        with inner.work(minimum_seconds=1, cleanup_confirmed=True):
            with inner.backend_request(Noting(), max_output_chars=100) as caller:
                caller.complete("", "", max_tokens=1)
    ends = {e.data["meter_id"]: e.data for e in typed_events(boundary) if e.kind == "budget_snapshot"}
    assert ends[inner.meter_id]["complete"] is True and inner.requests == 1          # control: the inner meter
    assert outer.requests == 1                                                       # the send is charged to both
    assert not outer._pending, len(outer._pending)
    assert ends[outer.meter_id]["complete"] is True


# -- B6: an exception from the body is replaced by one from reading usage ------------------------------------------------

def test_control_a_body_exception_comes_out_unchanged(boundary):
    error = KeyError("from the body")

    class Failing:
        def complete(self, system, user, *, max_tokens):
            raise error

    shared = _budget(boundary)
    with pytest.raises(KeyError) as caught:
        with shared.backend_request(Failing(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert caught.value is error and not shared._pending


def test_a_body_exception_is_preserved_when_reading_usage_also_fails(boundary):
    """Contract: backend_request 'preserves exceptions from its body', and 'Usage reads are guarded so a raising
    property leaves no pending reservation'. The reservation is settled, but the usage error replaces the body's."""
    from g6.harness.shared_budget import _REQUEST
    error = KeyError("from the body")

    class Failing:
        reads = 0

        @property
        def last_usage(self):
            self.reads += 1
            if self.reads > 1:
                raise RuntimeError("usage cannot be read")
            return None

        def complete(self, system, user, *, max_tokens):
            raise error

    shared = _budget(boundary)
    with pytest.raises(BaseException) as caught:
        with shared.backend_request(Failing(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert not shared._pending and _REQUEST.get() is None            # control: the guarded part holds
    assert caught.value is error, repr(caught.value)


# -- controls: ownership, double settlement, a clock that jumps ---------------------------------------------------------

def test_control_a_ticket_settles_once_and_only_on_its_own_meter(boundary):
    shared, other = _budget(boundary), _budget(boundary)
    ticket = shared.reserve_request()
    with pytest.raises(ValueError):
        other.settle_request(ticket)
    with pytest.raises(ValueError):
        other.refuse(ticket)
    shared.sent(ticket)
    with pytest.raises(ValueError):
        shared.sent(ticket)
    with pytest.raises(ValueError):
        shared.refuse(ticket)                            # a sent request cannot be withdrawn
    shared.settle_request(ticket)
    with pytest.raises(ValueError):
        shared.settle_request(ticket)
    assert shared.requests == 1 and not shared._pending
    run = shared.reserve_run(minimum_seconds=0)
    with pytest.raises(ValueError):
        other.settle_run(run, cleanup_confirmed=True)
    shared.settle_run(run, cleanup_confirmed=True)
    with pytest.raises(ValueError):
        shared.settle_run(run, cleanup_confirmed=True)


def test_control_a_withdrawn_reservation_keeps_its_charge(boundary):
    from g6.harness.shared_budget import BudgetRefused
    shared = _budget(boundary)
    for _ in range(2):
        shared.refuse(shared.reserve_request())
    with pytest.raises(BudgetRefused):
        shared.reserve_request()
    assert shared.requests == 2 and not shared._pending


def test_control_a_forward_clock_jump_refuses_and_is_an_overrun(boundary):
    from g6.harness.shared_budget import BudgetRefused
    clock = Clock()
    shared = _budget(boundary, clock)
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        ticket = shared.reserve_request()
        clock.now = 10_000
        with pytest.raises(BudgetRefused):
            shared.sent(ticket)
        shared.refuse(ticket)
    events = typed_events(boundary)
    assert ("time", "breach") in [(e.data["category"], e.data["action"]) for e in events if e.kind == "limit_reached"]
    assert events[-1].data["complete"] is False


def test_a_clock_that_steps_back_does_not_refill_the_time(boundary):
    """Contract: 'Its original deadline/counts are never refilled.' With an injected clock that reads earlier than
    the start, the remaining time handed to the local meter is larger than the whole ceiling. Production uses
    time.monotonic, which cannot step back, so this is a limit of the clock argument, not of a product path."""
    clock = Clock()
    shared = _budget(boundary, clock)
    clock.now = 30
    shared.require_time(30)                              # control: half the window is left
    clock.now = -1_000
    with shared.backend_request(Noting(), max_output_chars=100) as caller:
        assert caller.budget.max_wall_clock_s <= shared.ceilings.seconds, caller.budget.max_wall_clock_s


# -- B7: two work scopes left in another order than they were entered ---------------------------------------------------

def _charged_notes(shared, count):
    """Open work on ``shared`` and note ``count`` sends with no backend context; how many the guard let through."""
    from g6.core.model_calls import note_model_call
    from g6.harness.shared_budget import BudgetRefused
    passed = 0
    with shared.work(minimum_seconds=1, cleanup_confirmed=False):
        for _ in range(count):
            try:
                note_model_call()
                passed += 1
            except BudgetRefused:
                pass
    return passed


def test_control_work_guards_every_note_and_writes_its_two_snapshots(boundary):
    shared = _budget(boundary)
    assert _charged_notes(shared, 5) == 2 == shared.requests
    assert [e.kind for e in typed_events(boundary)].count("budget_snapshot") == 2


def test_work_scopes_left_out_of_order_do_not_leave_a_closed_meter_marked_active(boundary):
    """Two generators in one thread each hold a work scope open across a yield (a streaming stage), and the
    first to start is the first to finish. ContextVar.reset restores what was there before ITS set, so after
    both have closed the first meter is left in the active tuple for good, and (the same reset in
    core.model_calls.counting) its pre-send guard is left installed. A send noted later with no work open is
    charged to the closed meter, and refused by it once its ceiling or deadline is reached; a later work() on it
    takes the nested path and writes neither its start nor its end snapshot."""
    from g6.harness.shared_budget import _ACTIVE
    first, second = _budget(boundary), _budget(boundary)

    def stream(shared):
        with shared.work(minimum_seconds=1, cleanup_confirmed=False):
            yield "open"
        yield "closed"

    one, two = stream(first), stream(second)
    assert next(one) == next(two) == "open"
    assert next(one) == "closed" and next(two) == "closed"           # left in the order they were entered
    snapshots = [e.kind for e in typed_events(boundary)].count("budget_snapshot")
    assert snapshots == 4                                             # control: a start and an end for each
    from g6.core import model_calls
    leaked = first in _ACTIVE.get()
    try:
        model_calls.note_model_call()                                 # no work scope is open any more
        stray = first.requests                                        # what the closed meter was charged for it
        _charged_notes(first, 5)
    finally:
        _ACTIVE.set(())                                               # leave nothing behind for another test
        model_calls._scopes.set(())
    after = [e.kind for e in typed_events(boundary)].count("budget_snapshot")
    assert (leaked, stray, after - snapshots) == (False, 0, 2), (leaked, stray, after - snapshots)
