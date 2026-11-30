# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review w4f1: what one shared budget charges, refuses and reports. No model, no host program, no network."""
import pytest

from tests.harness.w4_kit import Clock, boundary, typed_events  # noqa: F401


def _budget(boundary, clock=None, ceilings=None, **kwargs):
    from g6.harness.shared_budget import FAST_REVIEW, SharedBudget
    return SharedBudget(ceilings or FAST_REVIEW, boundary, clock=clock or Clock(), **kwargs)


def _stages(boundary):
    return [e.data["stage"] for e in typed_events(boundary) if e.kind == "request_observed"]


class Noting:
    """A backend that notes each send, as the built-in callers do."""

    def __init__(self):
        self.sends = 0

    def complete(self, system, user, *, max_tokens):
        from g6.core.model_calls import note_model_call
        note_model_call()
        self.sends += 1
        return "offline"


class Quiet:
    """A caller that is not a built-in and notes nothing (core.model_calls: 'not counted unless it calls
    note_model_call itself')."""

    def __init__(self):
        self.sends = 0

    def complete(self, system, user, *, max_tokens):
        self.sends += 1
        return "offline"


# -- controls ---------------------------------------------------------------------------------------------------------

def test_control_a_noting_backend_cannot_send_past_the_request_ceiling(boundary):
    from g6.harness.shared_budget import BudgetRefused
    from g6.reasoning.budget import BudgetExhausted
    shared, backend = _budget(boundary), Noting()
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        with shared.backend_request(backend, max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
            caller.complete("", "", max_tokens=1)
            with pytest.raises(BudgetExhausted):          # the local meter, at the ceiling
                caller.complete("", "", max_tokens=1)
            with pytest.raises(BudgetRefused):            # the shared guard, for a send that skips the local meter
                backend.complete("", "", max_tokens=1)
        with pytest.raises(BudgetRefused):
            with shared.backend_request(backend, max_output_chars=100):
                pytest.fail("a third request started")
    assert backend.sends == 2 == shared.requests
    end = typed_events(boundary)[-1]
    assert end.kind == "budget_snapshot" and end.data["requests"] == 2 and end.data["complete"] is True


def test_control_nothing_is_admitted_at_or_after_the_deadline(boundary):
    from g6.harness.shared_budget import BudgetRefused
    clock = Clock()
    shared, backend = _budget(boundary, clock), Noting()
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        clock.now = 60                                    # exactly the limit
        with pytest.raises(BudgetRefused):
            shared.reserve_request()
        with pytest.raises(BudgetRefused):
            shared.reserve_run(minimum_seconds=0)
        with pytest.raises(BudgetRefused):
            with shared.backend_request(backend, max_output_chars=100):
                pytest.fail("a request started at the deadline")
    assert backend.sends == 0 and shared.requests == 0 and shared.runs == 0


@pytest.mark.parametrize("bad", [dict(seconds=0), dict(seconds=-1), dict(seconds=float("nan")),
                                 dict(seconds=float("inf")), dict(requests=-1), dict(requests=1.0),
                                 dict(requests=True), dict(runs=-1), dict(runs=2.5), dict(seconds=301),
                                 dict(requests=11), dict(runs=31)])
def test_control_ceilings_refuse_zero_negative_non_integer_and_enlarged_inputs(boundary, bad):
    from g6.harness.shared_budget import Ceilings, SharedBudget
    values = dict(seconds=60, requests=2, runs=6) | bad
    with pytest.raises(ValueError):
        SharedBudget(Ceilings(**values), boundary)


# -- finding B1: one backend context admits the whole ceiling again for a caller that does not note ----------------------

def test_sends_through_the_yielded_caller_never_exceed_the_request_ceiling(boundary):
    """Each backend_request builds a fresh MeteredCaller whose own call cap is the full ceiling, not what is left.
    For a caller that notes nothing, that local meter is the only bound, and it starts again in every context."""
    from g6.harness.shared_budget import FAST_REVIEW
    from g6.reasoning.budget import BudgetExhausted
    shared, backend = _budget(boundary), Quiet()
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        for _ in range(FAST_REVIEW.requests):
            # LEAD NOTE 2026-11-30 (ruling W4F-10, B1 and B2): once the meter has nothing left the next send or
            # the next context is refused. The reviewer's loop did not expect a refusal; it is the required
            # behaviour, so the loop now lets it happen and the two assertions below decide.
            try:
                with shared.backend_request(backend, max_output_chars=100) as caller:
                    for _ in range(FAST_REVIEW.requests):
                        caller.complete("", "", max_tokens=1)
            except BudgetExhausted:
                pass
    assert shared.requests == FAST_REVIEW.requests
    assert backend.sends <= FAST_REVIEW.requests, (backend.sends, shared.requests)


# -- finding B2: a supervised child's model calls reach the scope's count and are charged to nothing -----------------------

def test_model_calls_imported_from_a_supervised_child_are_charged_or_recorded_as_an_overrun(boundary):
    """core.model_calls.note_child_model_calls adds a trusted child's request-scoped sends to every open scope.
    MeteredCaller charges them; the shared count, the request events and observe_overruns do not see them."""
    from g6.core.model_calls import note_child_model_calls, note_model_call

    class Supervising:
        def complete(self, system, user, *, max_tokens):
            note_model_call()
            note_child_model_calls(scoped=5, process=5)        # five sends made by the child it ran
            return "offline"

    shared = _budget(boundary)
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        with shared.backend_request(Supervising(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
            assert caller.calls == 6                             # the existing meter counts all six
    events = typed_events(boundary)
    breaches = [e for e in events if e.kind == "limit_reached" and e.data["category"] == "requests"]
    end = events[-1].data
    assert shared.requests >= 6 or breaches, (shared.requests, end["requests"], end["complete"])


# -- finding B3: the improvement scope admits five times the requests W4 allows one proposal ---------------------------------

def test_an_improvement_budget_cannot_hold_more_requests_than_one_proposal_may_make(boundary):
    """W4 defaults: 'model requests<=2/proposal'. Every scope but prompt is checked against SLOW_REVIEW (10)."""
    from g6.harness.shared_budget import Ceilings, SharedBudget
    with pytest.raises(ValueError):
        SharedBudget(Ceilings(300, 10, 30), boundary, scope="improvement")


# -- finding B4: the deadline passing between admission and wrapping raises ValueError, not a budget refusal ---------------

def test_the_deadline_passing_inside_backend_request_is_a_budget_refusal(boundary):
    from g6.reasoning.budget import BudgetExhausted

    class Passing:
        """59.9 s until armed; then the fourth reading (the one that sizes the local meter) is the deadline."""

        def __init__(self):
            self.left = None

        def __call__(self):
            if self.left is None:
                return 0.0
            self.left -= 1
            return 59.9 if self.left > 0 else 60.0

    clock = Passing()
    shared = _budget(boundary, clock)
    clock.left = 4                        # reserve_request reads three times; the Budget is sized by the next
    with pytest.raises(BudgetExhausted):
        with shared.backend_request(Noting(), max_output_chars=100):
            pytest.fail("a request started at the deadline")


# -- finding B5: a context that sent nothing makes the measured token totals unknown ---------------------------------------

def test_a_context_that_sent_nothing_does_not_erase_measured_provider_tokens(boundary):
    """The first request reports provider usage. The second context is entered and left without a call (its
    caller found nothing to ask). The end snapshot then drops both measured totals."""

    class WithUsage(Noting):
        last_usage = None

        def complete(self, system, user, *, max_tokens):
            text = super().complete(system, user, max_tokens=max_tokens)
            self.last_usage = {"input_tokens": 3, "output_tokens": 2}
            return text

    shared, backend = _budget(boundary), WithUsage()
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        with shared.backend_request(backend, max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
        measured = shared.snapshot()
        with shared.backend_request(backend, max_output_chars=100):
            pass
    events = typed_events(boundary)
    during = next(e for e in events if e.event_id == measured.event_id).data
    assert (during["input_tokens"], during["output_tokens"]) == (3, 2)        # control: known before
    assert _stages(boundary) == ["reserved", "sent", "settled", "reserved", "settled"]
    end = events[-1].data
    assert (end.get("input_tokens"), end.get("output_tokens")) == (3, 2), end


# -- finding B6: a note refused by a later guard, then a retry: the sent fact and the usage land on the wrong request --------

def test_the_request_that_was_sent_keeps_its_sent_fact_and_its_provider_usage(boundary):
    from g6.core.model_calls import counting, note_model_call

    class Refused(RuntimeError):
        pass

    def deny():
        raise Refused("a guard inside refuses this note")

    class Retrying:
        last_usage = None

        def complete(self, system, user, *, max_tokens):
            try:
                with counting(before_call=deny):
                    note_model_call()                    # first attempt: refused before it is sent
            except Refused:
                pass
            note_model_call()                            # second attempt: sent
            self.last_usage = {"input_tokens": 3, "output_tokens": 2}
            return "offline"

    shared = _budget(boundary)
    with shared.backend_request(Retrying(), max_output_chars=100) as caller:
        caller.complete("", "", max_tokens=1)
    observed = [e for e in typed_events(boundary) if e.kind == "request_observed"]
    first, second = dict.fromkeys(e.data["request_id"] for e in observed)
    by_request = {key: [e.data["stage"] for e in observed if e.data["request_id"] == key] for key in (first, second)}
    assert by_request[first] == ["reserved", "refused", "settled"], by_request
    assert by_request[second] == ["reserved", "sent", "settled"], by_request
    settled = [e.data for e in observed if e.data["stage"] == "settled" and e.data["request_id"] == second]
    assert settled[0]["accounting"] == "provider" and settled[0]["input_tokens"] == 3


# -- finding B8 (contract): meter_id, scope and boundary are named read-only and are plain attributes -----------------------

@pytest.mark.parametrize("name,value", [("meter_id", "0" * 64), ("scope", "prompt"), ("boundary", None)])
def test_what_the_contract_calls_read_only_cannot_be_reassigned(boundary, name, value):
    """Contract: 'SharedBudget exposes read-only ceilings, deadline, requests, runs, elapsed_seconds, meter_id'.
    A stage that reassigns meter_id splits one meter's snapshots into two; one that reassigns boundary moves its
    events to another run."""
    shared = _budget(boundary)
    with pytest.raises(AttributeError):
        setattr(shared, name, value)


# -- finding B7: the end snapshot says complete while request events of this meter were not stored ---------------------------

def test_the_end_snapshot_is_not_complete_when_request_events_failed_to_store(boundary, monkeypatch):
    """W5: 'No absence is a zero without a complete inventory/meter marker.' The marker is written True here
    while every request event of the same meter came back missing."""
    from g6.harness.workflow.typed_writer import WriteResult
    from g6.harness.workflow_boundary import EventBoundary
    real = EventBoundary.write

    def flaky(self, kind, data):
        if kind == "request_observed":
            return WriteResult("missing", missing=("lock_failed",))       # the writer's own closed code
        return real(self, kind, data)

    monkeypatch.setattr(EventBoundary, "write", flaky)
    shared, backend = _budget(boundary), Noting()
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        with shared.backend_request(backend, max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert any(result.status == "missing" for result in shared.writes)
    events = typed_events(boundary)
    assert [e.kind for e in events] == ["budget_snapshot", "budget_snapshot"]
    assert events[-1].data["requests"] == 1
    assert events[-1].data["complete"] is False, events[-1].data
