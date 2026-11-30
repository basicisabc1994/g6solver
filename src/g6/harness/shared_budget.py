# SPDX-License-Identifier: Apache-2.0
"""One bounded-work meter shared by stages, backend retries and supervised runner attempts.

No backend is selected or called here; backend_request() yields the existing MeteredCaller. This
module is not installed in any product path. Characters remain characters in MeteredCaller;
provider usage is the only source of token categories. Whole-client token refusal is unknown.
"""
from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from g6.core.ledger import digest
from g6.core.model_calls import counting, noting
from g6.harness.workflow.typed_schema import accepts
from g6.harness.workflow.typed_writer import WriteResult
from g6.harness.workflow_boundary import EventBoundary
from g6.reasoning.budget import Budget, BudgetExhausted, MeteredCaller


@dataclass(frozen=True)
class Ceilings:
    seconds: float
    requests: int
    runs: int

    def __post_init__(self):
        if not accepts("N", self.seconds) or self.seconds <= 0 or any(
                not accepts("U", value) for value in (self.requests, self.runs)):
            raise ValueError("finite positive time and nonnegative integer counts required")


SLOW_REVIEW = Ceilings(300, 10, 30)
FAST_REVIEW = Ceilings(60, 2, 6)
PROMPT = Ceilings(60, 1, 0)
IMPROVEMENT = Ceilings(600, 2, 200)


class BudgetRefused(BudgetExhausted):
    """The next unit was not admitted. No attempted send or run is silently discarded."""


@dataclass
class RequestReservation:
    request_id: str
    purpose: str
    family: str
    started: float
    sent: bool = False
    settled: bool = False
    observed: bool = False
    refused: bool = False
    invoked: bool = False
    noted_before: int = 0


_ACTIVE: ContextVar[tuple[object, ...]] = ContextVar("g6_shared_budget_active", default=())
_REQUEST: ContextVar[tuple[object, list, Callable, Callable] | None] = ContextVar("g6_shared_budget_request", default=None)
_PURPOSES = {"intent", "investigator", "semantic", "proposer", "critic", "other"}
_FAMILIES = {"codex", "claude", "unknown"}
_TOKENS = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_tokens")


class SharedBudget:
    """Create once per bounded piece of work. stage() yields this same object, never a new meter.

    Existing counting(before_call) carries the pre-send guard into ordinary child threads.
    Child processes must reserve_run and settle_run through their trusted supervisor; this
    object starts no process and cannot observe arbitrary child/client sends automatically.
    """

    def __init__(self, ceilings: Ceilings, boundary: EventBoundary, *, scope: str = "review",
                 clock: Callable[[], float] = time.monotonic):
        if scope not in ("prompt", "review", "improvement"):
            raise ValueError("unsupported budget scope")
        # Custom owner bounds may narrow these fixed ceilings, never enlarge them.
        maximum = {"prompt": PROMPT, "review": SLOW_REVIEW, "improvement": IMPROVEMENT}[scope]
        if ceilings.seconds > maximum.seconds or ceilings.requests > maximum.requests or ceilings.runs > maximum.runs:
            raise ValueError("bounded-work ceilings exceed the fixed maximum")
        self._ceilings, self._boundary, self._scope, self._clock = ceilings, boundary, scope, clock
        self._start = clock()
        self._deadline = self._start + ceilings.seconds
        self._meter_id = digest(["g6.shared_budget.v1", uuid.uuid4().hex])
        self._lock = threading.RLock()
        self._requests, self._runs = 0, 0
        self._pending: dict[str, RequestReservation] = {}
        self._running: set[str] = set()
        self._notes: set[object] = set()
        self._tainted = False
        self._cleanup_confirmed = False
        self._budget_event = ""
        self._overruns: set[str] = set()
        self._tokens: dict[str, int] = {}
        self._unknown: set[str] = set()
        self.writes: list[WriteResult] = []

    @property
    def boundary(self) -> EventBoundary:
        return self._boundary

    @property
    def scope(self) -> str:
        return self._scope

    @property
    def meter_id(self) -> str:
        return self._meter_id

    @property
    def ceilings(self) -> Ceilings:
        return self._ceilings

    @property
    def deadline(self) -> float:
        return self._deadline

    @property
    def requests(self) -> int:
        return self._requests

    @property
    def runs(self) -> int:
        return self._runs

    @property
    def elapsed_seconds(self) -> float:
        return max(0.0, self._clock() - self._start)

    @property
    def token_capability(self) -> str:
        return "unknown"

    def _write(self, kind, data):
        result = self.boundary.write(kind, data)
        self.writes.append(result)
        return result

    def snapshot(self, *, complete: bool = False) -> WriteResult:
        with self._lock:
            data = dict(scope=self.scope, meter_id=self.meter_id, max_requests=self.ceilings.requests,
                max_seconds=self.ceilings.seconds, max_runs=self.ceilings.runs, requests=self.requests,
                runs=self.runs, seconds=self.elapsed_seconds, complete=bool(complete and self._cleanup_confirmed and not self._tainted
                    and not self._pending and not self._running and self._clock() <= self.deadline
                    and all(r.status in ("written", "duplicate") for r in self.writes)))
            for name in ("input_tokens", "output_tokens"):
                if name in self._tokens and name not in self._unknown and not self._pending:
                    data[name] = self._tokens[name]
            result = self._write("budget_snapshot", data)
            if result.status in ("written", "duplicate"):
                self._budget_event = result.event_id
            return result

    def _limit(self, category, position, cap, action):
        if not self._budget_event:
            self.snapshot()
        if self._budget_event:
            self._write("limit_reached", dict(budget_event=self._budget_event, category=category,
                position=position, cap=cap, action=action, meter_source="g6"))

    def require_time(self, minimum_seconds: float) -> None:
        if not accepts("N", minimum_seconds):
            raise ValueError("nonnegative finite minimum time required")
        with self._lock:
            if self._clock() >= self.deadline or self.deadline - self._clock() < minimum_seconds:
                self._limit("time", self.elapsed_seconds, self.ceilings.seconds, "refused")
                raise BudgetRefused("G6_E_BUDGET_EXHAUSTED: time")

    @contextmanager
    def work(self, *, minimum_seconds: float, cleanup_confirmed: bool = False):
        """Before/end snapshots, including a refused start. Host exceptions propagate unchanged.

        cleanup_confirmed is a trusted supervisor's fact, never inferred from returning normally.
        Late work keeps its guard and draws on the original meter after this context closes.
        """
        outer = self not in _ACTIVE.get()
        if not outer:
            with self.stage(minimum_seconds=minimum_seconds):
                yield self
            return
        self._cleanup_confirmed = False
        self.snapshot()
        token = _ACTIVE.set((*_ACTIVE.get(), self))
        normal = False
        try:
            self.require_time(minimum_seconds)
            with counting(before_call=self._before_send):
                yield self
            normal = True
        except BaseException:
            self._tainted = True
            raise
        finally:
            _ACTIVE.reset(token)
            self._cleanup_confirmed = normal and cleanup_confirmed
            if not cleanup_confirmed or self._pending or self._running:
                self._tainted = True
            self.observe_overruns()
            self.snapshot(complete=normal and cleanup_confirmed)

    @contextmanager
    def stage(self, *, minimum_seconds: float):
        if self not in _ACTIVE.get():
            raise ValueError("a child stage requires its original active work scope")
        self.require_time(minimum_seconds)
        try:
            yield self
        except BaseException:
            self._tainted = True
            raise

    def _request_event(self, ticket, stage, usage=None):
        data = dict(request_id=ticket.request_id, stage=stage, purpose=ticket.purpose, family=ticket.family,
                    accounting="provider" if usage else "unavailable")
        if usage:
            data.update(usage)
        if stage == "settled":
            data["seconds"] = max(0.0, self._clock() - ticket.started)
        return self._write("request_observed", data)

    def reserve_request(self, *, purpose: str = "other", family: str = "unknown",
                        minimum_seconds: float = 0.0) -> RequestReservation:
        if purpose not in _PURPOSES or family not in _FAMILIES:
            raise ValueError("unsupported request attribution")
        with self._lock:
            ticket = RequestReservation(digest(["g6.request.v1", uuid.uuid4().hex]), purpose, family, self._clock())
            try:
                self.require_time(minimum_seconds)
                if self.requests >= self.ceilings.requests:
                    self._limit("requests", self.requests, self.ceilings.requests, "refused")
                    raise BudgetRefused("G6_E_BUDGET_EXHAUSTED: requests")
            except BudgetRefused:
                self._request_event(ticket, "refused")
                self._request_event(ticket, "settled")
                ticket.settled = True
                raise
            self._requests += 1
            self._cleanup_confirmed = False
            self._pending[ticket.request_id] = ticket
            self._request_event(ticket, "reserved")
            return ticket

    def _owned(self, ticket):
        if self._pending.get(ticket.request_id) is not ticket or ticket.settled:
            raise ValueError("request reservation is not pending on this meter")

    def sent(self, ticket: RequestReservation) -> None:
        with self._lock:
            self._owned(ticket)
            if ticket.sent:
                raise ValueError("request was already sent")
            self.require_time(0)
            self._mark_sent(ticket)

    def _mark_sent(self, ticket):
        # An already observed note is still a send if its backend returned after the deadline.
        with self._lock:
            ticket.sent = True
            self._request_event(ticket, "sent")

    def settle_request(self, ticket: RequestReservation, *, usage: Mapping[str, int] | None = None) -> None:
        if usage is not None and (not isinstance(usage, Mapping) or any(
                k not in _TOKENS or not accepts("U", v) for k, v in usage.items())):
            raise ValueError("only provider token categories are accepted")
        with self._lock:
            self._owned(ticket)
            if usage and not ticket.sent:
                raise ValueError("provider usage requires an observed send")
            self._request_event(ticket, "settled", usage)
            if not ticket.refused and (ticket.invoked or ticket.sent):
                for name in _TOKENS:
                    if usage is not None and name in usage:
                        self._tokens[name] = self._tokens.get(name, 0) + usage[name]
                    else:
                        self._unknown.add(name)
            ticket.settled = True
            del self._pending[ticket.request_id]
            self.observe_overruns()

    def refuse(self, ticket: RequestReservation) -> None:
        with self._lock:
            self._owned(ticket)
            if ticket.sent:
                raise ValueError("a sent request cannot be reclassified as refused")
            ticket.refused = True
            self._request_event(ticket, "refused")
            self.settle_request(ticket)

    def reserve_run(self, *, minimum_seconds: float) -> str:
        with self._lock:
            self.require_time(minimum_seconds)
            if self.runs >= self.ceilings.runs:
                self._limit("runs", self.runs, self.ceilings.runs, "refused")
                raise BudgetRefused("G6_E_BUDGET_EXHAUSTED: runs")
            self._runs += 1
            self._cleanup_confirmed = False
            ticket = digest(["g6.runner_attempt.v1", uuid.uuid4().hex])
            self._running.add(ticket)
            return ticket

    def settle_run(self, ticket: str, *, cleanup_confirmed: bool) -> None:
        with self._lock:
            if ticket not in self._running:
                raise ValueError("runner attempt is not pending on this meter")
            if cleanup_confirmed:
                self._running.remove(ticket)
            else:
                self._tainted = True
            self.observe_overruns()

    def observe_overruns(self) -> None:
        with self._lock:
            for category, position, cap in (("time", self.elapsed_seconds, self.ceilings.seconds),
                    ("requests", self.requests, self.ceilings.requests), ("runs", self.runs, self.ceilings.runs)):
                if position > cap and category not in self._overruns:
                    self._overruns.add(category)
                    self._tainted = True
                    self._limit(category, position, cap, "breach")

    def _before_send(self):
        """Existing counter invokes this before increment/send; repeated scopes share one Note."""
        with self._lock:
            note = noting()
            if note is not None and note in self._notes:
                return
            context = _REQUEST.get()
            tickets = context[1] if context is not None and context[0] is self else []
            if tickets and tickets[-1].observed and not tickets[-1].settled:
                context[3](tickets[-1])  # settle against the count BEFORE this next note
            if tickets and not tickets[-1].observed and not tickets[-1].settled:
                ticket = tickets[-1]
            else:
                ticket = self.reserve_request(purpose=tickets[0].purpose if tickets else "other",
                                              family=tickets[0].family if tickets else "unknown")
                tickets.append(ticket)
            # A later observer can still refuse this note. The request context reads counting's
            # admitted total on return before emitting a sent fact; reserve now, not after send.
            self.require_time(0)
            ticket.observed = True
            ticket.invoked = True
            ticket.noted_before = context[2]() if context is not None and context[0] is self else 0
            if note is not None:
                self._notes.add(note)

    @contextmanager
    def backend_request(self, inner, *, max_output_chars: int, purpose: str = "other", family: str = "unknown"):
        """One backend attempt, with reservation and settlement around an existing caller.

        Enter once per actual backend attempt, inside any retry loop. The yielded
        MeteredCaller must stay inside this context; no new model-caller class is added.
        Backends note each send through core.model_calls; unnoted work has no sent fact.
        """
        if purpose not in _PURPOSES or family not in _FAMILIES or not accepts("U", max_output_chars) or max_output_chars < 1:
            raise ValueError("valid request attribution and character bound required")
        tickets = [self.reserve_request(purpose=purpose, family=family)]
        old_usage, usage_read, metered = None, False, None
        def noted_count():
            return 0
        def finish(ticket, *, read_usage=True):
            nonlocal old_usage
            if ticket.settled:
                return
            provider = None
            try:
                if ticket.observed and noted_count() > ticket.noted_before:
                    self._mark_sent(ticket)
                if read_usage and usage_read:
                    usage = getattr(inner, "last_usage", None)
                    provider = ({k: v for k, v in usage.items() if k in _TOKENS and accepts("U", v)}
                                if isinstance(usage, Mapping) and usage is not old_usage else None)
                    old_usage = usage
            finally:
                if ticket.observed and not ticket.sent:
                    self.refuse(ticket)
                else:
                    self.settle_request(ticket, usage=provider if ticket.sent else None)
        context = _REQUEST.set((self, tickets, lambda: noted_count(), finish))
        try:
            old_usage = getattr(inner, "last_usage", None)
            usage_read = True
            # Local character/time limits supplement the original shared pre-send guard.
            remaining = self.deadline - self._clock()
            if remaining <= 0:
                self.refuse(tickets[0])
                self.require_time(0)
            metered = MeteredCaller(inner, Budget(max_model_calls=max(1, self.ceilings.requests - self.requests + 1),
                max_wall_clock_s=remaining, max_output_chars=max_output_chars), clock=self._clock)
            with counting(before_call=self._before_send) as noted_count:
                yield metered
        finally:
            _REQUEST.reset(context)
            try:
                if metered is not None and metered.calls:
                    tickets[0].invoked = True
                for ticket in tickets:
                    finish(ticket)
            finally:
                # Even an unreadable usage property cannot leave a pending reservation.
                for ticket in tickets:
                    finish(ticket, read_usage=False)
                with self._lock:
                    # Imported scoped counts have no per-send observer. Quiet callers' attempts
                    # are counted by MeteredCaller; neither may disappear at context exit.
                    self._requests += max(0, noted_count() - sum(t.sent for t in tickets),
                                          (metered.calls if metered is not None else 0) - len(tickets))
                    self.observe_overruns()
