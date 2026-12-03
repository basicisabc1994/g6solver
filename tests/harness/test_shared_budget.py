# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""W4 (10-12): one offline request boundary and one original budget."""
import threading

import pytest

from g6.harness import shared_budget  # noqa: F401
from tests.harness.w4_kit import Clock, boundary, typed_events  # noqa: F401


def budget(boundary, clock, **kwargs):
    from g6.harness.shared_budget import SharedBudget, FAST_REVIEW
    return SharedBudget(FAST_REVIEW, boundary, clock=clock, **kwargs)


def test_fixed_ceilings_and_nested_stages_share_original_deadline_counts(boundary):
    """Creating a new child's counter or deadline fails this."""
    from g6.harness.shared_budget import SLOW_REVIEW, FAST_REVIEW, PROMPT, BudgetRefused
    assert (SLOW_REVIEW.seconds, SLOW_REVIEW.requests, SLOW_REVIEW.runs) == (300, 10, 30)
    assert (FAST_REVIEW.seconds, FAST_REVIEW.requests, FAST_REVIEW.runs) == (60, 2, 6)
    assert (PROMPT.seconds, PROMPT.requests, PROMPT.runs) == (60, 1, 0)
    clock = Clock()
    parent = budget(boundary, clock)
    deadline = parent.deadline
    with parent.work(minimum_seconds=1, cleanup_confirmed=True):
        with parent.stage(minimum_seconds=1) as child:
            assert child is parent and child.deadline == deadline
            for _ in range(6):
                ticket = child.reserve_run(minimum_seconds=1)
                child.settle_run(ticket, cleanup_confirmed=True)
        with pytest.raises(BudgetRefused):
            parent.reserve_run(minimum_seconds=1)
        for _ in range(2):
            ticket = parent.reserve_request()
            parent.sent(ticket)
            parent.settle_request(ticket)
        with pytest.raises(BudgetRefused):
            parent.reserve_request()
    assert parent.requests == 2 and parent.runs == 6 and parent.deadline == deadline
    assert all(r.status == "written" for r in parent.writes), parent.writes
    assert len([e for e in typed_events(boundary) if e.kind == "budget_snapshot"]) == 2


def test_insufficient_minimum_time_refuses_before_start(boundary):
    """Starting below a declared minimum fails this."""
    from g6.harness.shared_budget import BudgetRefused
    clock = Clock()
    shared = budget(boundary, clock)
    clock.now = 59
    with pytest.raises(BudgetRefused):
        with shared.work(minimum_seconds=2, cleanup_confirmed=True):
            pytest.fail("work started")
    assert typed_events(boundary)[-2].data["action"] == "refused"


def test_unknown_tokens_are_missing_never_character_estimates(boundary):
    """Treating characters or unknown tokens as measured token zero fails this."""
    shared = budget(boundary, Clock())
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        ticket = shared.reserve_request()
        shared.sent(ticket)
        shared.settle_request(ticket)
    end = typed_events(boundary)[-1]
    assert "input_tokens" not in end.data and "output_tokens" not in end.data
    assert {"input_tokens", "output_tokens"} <= set(end.missing)
    assert shared.token_capability == "unknown"


def test_provider_tokens_only_and_unknown_category_stays_unknown(boundary):
    """Summing partial usage as if it were complete fails this."""
    shared = budget(boundary, Clock())
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        for usage in ({"input_tokens": 3, "output_tokens": 2, "cached_input_tokens": 1}, {"output_tokens": 4}):
            ticket = shared.reserve_request(purpose="critic", family="codex")
            shared.sent(ticket)
            shared.settle_request(ticket, usage=usage)
    events = typed_events(boundary)
    assert "input_tokens" not in events[-1].data and events[-1].data["output_tokens"] == 6
    settlements = [e for e in events if e.kind == "request_observed" and e.data["stage"] == "settled"]
    assert settlements[0].data["accounting"] == "provider"
    assert settlements[0].data["cached_input_tokens"] == 1


@pytest.mark.parametrize("error_name", ["ContainmentFailure", "ExecutionInterrupted"])
def test_interruption_propagates_identical_exception_and_end_is_incomplete(boundary, error_name):
    """Swallowing containment/interruption or completing cleanup fails this."""
    from g6.core import component_process
    shared = budget(boundary, Clock())
    error = getattr(component_process, error_name)("synthetic interruption")
    with pytest.raises(type(error)) as caught:
        with shared.work(minimum_seconds=1, cleanup_confirmed=True):
            raise error
    assert caught.value is error
    assert typed_events(boundary)[-1].data["complete"] is False


def test_unconfirmed_cleanup_and_pending_children_keep_time_open(boundary):
    """Closing while child cleanup is unknown or freezing elapsed time fails this."""
    clock = Clock()
    shared = budget(boundary, clock)
    with shared.work(minimum_seconds=1, cleanup_confirmed=False):
        run = shared.reserve_run(minimum_seconds=1)
    assert typed_events(boundary)[-1].data["complete"] is False
    clock.now = 70
    shared.settle_run(run, cleanup_confirmed=False)
    assert shared.elapsed_seconds == 70
    shared.snapshot(complete=True)
    assert typed_events(boundary)[-1].data["complete"] is False


def test_refusal_settles_and_observed_overrun_is_separate(boundary):
    """Dropping refused settlements or conflating refusal with observed overrun fails this."""
    from g6.harness.shared_budget import BudgetRefused
    clock = Clock()
    shared = budget(boundary, clock)
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        request = shared.reserve_request()
        shared.refuse(request)
        clock.now = 61
        shared.observe_overruns()
        with pytest.raises(BudgetRefused):
            shared.reserve_request()
    events = typed_events(boundary)
    stages = [e.data["stage"] for e in events if e.kind == "request_observed"]
    assert stages == ["reserved", "refused", "settled", "refused", "settled"]
    actions = [e.data["action"] for e in events if e.kind == "limit_reached"]
    assert "breach" in actions and "refused" in actions
    assert all(r.status == "written" for r in shared.writes), shared.writes


def test_backend_meter_and_presend_guard_charge_every_retry_once(boundary):
    """Resetting a meter at a child stage or charging a nested observer twice fails this."""
    from g6.core.model_calls import note_model_call
    from g6.harness.shared_budget import BudgetRefused
    class ScriptedBoundary:
        def complete(self, system, user, *, max_tokens):
            note_model_call()
            return "scripted"
    shared = budget(boundary, Clock())
    backend = ScriptedBoundary()
    metered_calls = 0
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        with shared.stage(minimum_seconds=1):
            with shared.backend_request(backend, max_output_chars=100) as caller:
                assert caller.complete("", "", max_tokens=4) == "scripted"
                metered_calls += caller.calls
        with shared.backend_request(backend, max_output_chars=100) as caller:
            assert caller.complete("", "", max_tokens=4) == "scripted"
            metered_calls += caller.calls
        with pytest.raises(BudgetRefused):
            with shared.backend_request(backend, max_output_chars=100):
                pytest.fail("an exhausted request started")
    assert shared.requests == 2
    stages = [e.data["stage"] for e in typed_events(boundary) if e.kind == "request_observed"]
    assert stages == ["reserved", "sent", "settled"] * 2 + ["refused", "settled"]
    assert metered_calls == 2


def test_failed_backend_is_settled_without_swallowing_error(boundary):
    """Dropping failed attempts or replacing a provider exception fails this."""
    from g6.core.model_calls import note_model_call
    error = RuntimeError("scripted failure")
    class FailingBoundary:
        def complete(self, system, user, *, max_tokens):
            note_model_call()
            raise error
    shared = budget(boundary, Clock())
    with pytest.raises(RuntimeError) as caught:
        with shared.work(minimum_seconds=1, cleanup_confirmed=True):
            with shared.backend_request(FailingBoundary(), max_output_chars=100) as caller:
                caller.complete("", "", max_tokens=4)
    assert caught.value is error and shared.requests == 1
    assert [e.data["stage"] for e in typed_events(boundary) if e.kind == "request_observed"] == [
        "reserved", "sent", "settled"]


def test_late_thread_remains_on_original_guard_after_parent_scope_closes(boundary):
    """Losing the guard with the parent's context or making late work free fails this."""
    from g6.core.model_calls import note_model_call
    clock = Clock()
    shared = budget(boundary, clock)
    proceed, done = threading.Event(), threading.Event()
    errors = []
    def late():
        proceed.wait(5)
        try:
            note_model_call()
        except BaseException as error:
            errors.append(error)
        finally:
            done.set()
    thread = None
    try:
        with shared.work(minimum_seconds=1, cleanup_confirmed=False):
            thread = threading.Thread(target=late)
            thread.start()
        proceed.set()
        assert done.wait(5)
        assert not errors and shared.requests == 1
        assert typed_events(boundary)[1].data["complete"] is False
    finally:
        proceed.set()
        if thread is not None:
            thread.join(5)
