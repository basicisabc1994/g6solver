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
from contextlib import contextmanager, nullcontext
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
    thread: threading.Thread | None = None


class _Request:
    """One backend context. Contexts of one meter opened inside each other are one family: they share the outermost
    one's count of sends (``root.noted``) and its ledger, so each unit of that count is explained once, as the send
    of one admitted ticket or as a child's imported send, whichever context exits first."""

    __slots__ = ("meter", "parent", "tickets", "finish", "closed", "root", "members", "noted", "explained", "charged")

    def __init__(self, meter, parent, tickets):
        self.meter, self.parent, self.tickets, self.closed = meter, parent, tickets, False
        self.finish: Callable = lambda ticket, **_: None
        self.root, self.members = self, []      # what follows is read on the root only
        self.noted: Callable[[], int] = lambda: 0
        self.explained = 0                      # units of the count read as a ticket's send or charged as imports
        self.charged = 0                        # requests this family charged: reservations, imports, quiet attempts

    def waiting(self):
        """The admitted tickets of this family whose fate is not recorded yet."""
        return [ticket for member in self.root.members for ticket in member.tickets
                if ticket.observed and not ticket.settled]


class _Work:
    """One independent opening; copied guards retain this opening's lifetime and ledger."""

    def __init__(self, meter):
        self.meter, self.closed = meter, False
        self.orphans = 0
        self.roots: list[_Request] = []


_ACTIVE: ContextVar[tuple[object, ...]] = ContextVar("g6_shared_budget_active", default=())
_WORK: ContextVar[tuple[_Work, ...]] = ContextVar("g6_shared_budget_work", default=())
_REQUEST: ContextVar[_Request | None] = ContextVar("g6_shared_budget_request", default=None)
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
        self._last_time = self._start
        self._deadline = self._start + ceilings.seconds
        self._meter_id = digest(["g6.shared_budget.v1", uuid.uuid4().hex])
        self._lock = threading.RLock()
        self._works: set[_Work] = set()
        self._work_seen = False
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
        return max(0.0, self._now() - self._start)

    def _now(self) -> float:
        with self._lock:
            self._last_time = max(self._last_time, self._clock())
            return self._last_time

    def _active_work(self):
        return next((work for work in reversed(_WORK.get()) if work.meter is self and not work.closed), None)

    def _guard(self):
        # Capture the scope itself: another independent opening cannot replace or close it.
        work = self._active_work()
        return lambda: self._before_send(work)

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
                    and not self._pending and not self._running and not self._works and self._now() <= self.deadline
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
            now = self._now()
            if now >= self.deadline or self.deadline - now < minimum_seconds:
                self._limit("time", self.elapsed_seconds, self.ceilings.seconds, "refused")
                raise BudgetRefused("G6_E_BUDGET_EXHAUSTED: time")

    @contextmanager
    def work(self, *, minimum_seconds: float, cleanup_confirmed: bool = False):
        """Before/end snapshots, including a refused start. Host exceptions propagate unchanged.

        cleanup_confirmed is a trusted supervisor's fact, never inferred from returning normally.
        Guards retained from this opening become inert when its work scope closes.
        """
        if self._active_work() is not None:
            with self.stage(minimum_seconds=minimum_seconds):
                yield self
            return
        work = _Work(self)
        with self._lock:
            self._cleanup_confirmed = False
            self.snapshot()
            self._works.add(work)
            self._work_seen = True
        _ACTIVE.set((*_ACTIVE.get(), self))
        _WORK.set((*_WORK.get(), work))
        normal = False
        def noted():
            return 0
        try:
            self.require_time(minimum_seconds)
            with counting(before_call=self._guard()) as noted:
                yield self
            normal = True
        except BaseException:
            self._tainted = True
            raise
        finally:
            with self._lock:
                work.closed = True
                self._works.remove(work)
                _WORK.set(tuple(scope for scope in _WORK.get() if scope is not work))
                _ACTIVE.set(tuple(meter for meter in _ACTIVE.get() if meter is not self))
                self._cleanup_confirmed = normal and cleanup_confirmed and not self._works
                if not cleanup_confirmed or self._pending or self._running:
                    self._tainted = True
                # What this opening's count holds beyond the sends admitted outside a backend context, and beyond
                # the reconciled backend counts, is a child's send, including imports after a backend closed.
                self._requests += max(0, noted() - work.orphans - sum(root.explained for root in work.roots))
                self.observe_overruns()
                self.snapshot(complete=normal and cleanup_confirmed)

    @contextmanager
    def stage(self, *, minimum_seconds: float):
        if self._active_work() is None:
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
            data["seconds"] = max(0.0, self._now() - ticket.started)
        return self._write("request_observed", data)

    def reserve_request(self, *, purpose: str = "other", family: str = "unknown",
                        minimum_seconds: float = 0.0) -> RequestReservation:
        if purpose not in _PURPOSES or family not in _FAMILIES:
            raise ValueError("unsupported request attribution")
        with self._lock:
            ticket = RequestReservation(digest(["g6.request.v1", uuid.uuid4().hex]), purpose, family, self._now())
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

    def _before_send(self, work):
        """Existing counter invokes this before increment/send; repeated scopes share one Note.

        Admission is this meter's own fact: each admitted note gets its own ticket, charged here. Whether a later
        guard then refuses the note is read afterwards, from the count of the backend context's family."""
        with self._lock:
            if (work is not None and work.closed) or (work is None and self._work_seen):
                return
            note = noting()
            if note is not None and note in self._notes:
                return
            member = _REQUEST.get()
            while member is not None and (member.meter is not self or member.closed):
                member = member.parent
            if member is None:
                # No open backend context of this meter holds the note (an outer meter around another meter's
                # request, or a note beside any context): nothing would read its fate, so it is settled here.
                ticket = self.reserve_request()
                self._admit(ticket, note)
                if work is not None:
                    work.orphans += 1
                self._mark_sent(ticket)
                self.settle_request(ticket)
                return
            root, thread = member.root, threading.current_thread()
            for other in root.members:
                for earlier in list(other.tickets):
                    # A thread notes again, or ends, only after its last note met its fate: read that fate now.
                    if earlier.observed and not earlier.settled and (
                            earlier.thread is thread or not earlier.thread.is_alive()):
                        other.finish(earlier, final=False)
            ticket = member.tickets[0]
            if ticket.observed or ticket.settled:
                ticket = self.reserve_request(purpose=ticket.purpose, family=ticket.family)
                member.tickets.append(ticket)
                root.charged += 1
            ticket.thread, ticket.noted_before = thread, root.noted()
            self._admit(ticket, note)

    def _admit(self, ticket, note):
        # A later observer can still refuse this note; this guard's own refusal is known here and now.
        ticket.observed = True
        try:
            self.require_time(0)
        except BudgetRefused:
            self.refuse(ticket)
            raise
        ticket.invoked = True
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
        outer = _REQUEST.get()
        while outer is not None and (outer.meter is not self or outer.closed or outer.root.closed):
            outer = outer.parent
        tickets = [self.reserve_request(purpose=purpose, family=family)]
        member = _Request(self, _REQUEST.get(), tickets)
        root = member.root = member if outer is None else outer.root
        with self._lock:
            charged_before = root.charged
            root.charged += 1
            root.members.append(member)
            work = self._active_work()
            if root is member and work is not None:
                work.roots.append(root)
        old_usage, usage_read, metered = None, False, None
        body_failed = False
        def finish(ticket, *, read_usage=True, final=True):
            nonlocal old_usage
            if ticket.settled:
                return
            provider = None
            if ticket.observed and not ticket.sent:
                # The count rises once for each note that passed every guard and for each child's imported send.
                # A unit that arrived after this ticket was admitted and that nothing else explains is read as its
                # send. Before the context exits, a unit another waiting ticket could claim is left undecided.
                count = root.noted()
                fresh = count - root.explained if count > ticket.noted_before else 0
                rivals = 0 if final else sum(
                    other is not ticket and other.noted_before < count for other in root.waiting())
                if fresh > rivals:
                    root.explained += 1
                    self._mark_sent(ticket)
                elif fresh > 0:
                    return
            try:
                if read_usage and usage_read:
                    try:
                        usage = getattr(inner, "last_usage", None)
                        provider = ({k: v for k, v in usage.items() if k in _TOKENS and accepts("U", v)}
                                    if isinstance(usage, Mapping) and usage is not old_usage else None)
                        old_usage = usage
                    except BaseException:
                        if not body_failed:
                            raise
                        with self._lock:
                            self._unknown.update(_TOKENS)
            finally:
                if ticket.observed and not ticket.sent:
                    self.refuse(ticket)
                else:
                    self.settle_request(ticket, usage=provider if ticket.sent else None)
        member.finish = finish
        context = _REQUEST.set(member)
        try:
            old_usage = getattr(inner, "last_usage", None)
            usage_read = True
            # Local character/time limits supplement the original shared pre-send guard.
            remaining = self.deadline - self._now()
            if remaining <= 0:
                self.refuse(tickets[0])
                self.require_time(0)
            metered = MeteredCaller(inner, Budget(max_model_calls=max(1, self.ceilings.requests - self.requests + 1),
                max_wall_clock_s=remaining, max_output_chars=max_output_chars), clock=self._now)
            if self._last_time >= self.deadline:
                # MeteredCaller read the clock once more, for its own start. A deadline reached at that reading is
                # refused like one reached at the reading above: no reading of the entry lets the body start late.
                self.refuse(tickets[0])
                self.require_time(0)
            # A context inside another of this meter opens no second count: one send would be two units.
            with (counting(before_call=self._guard()) if root is member else nullcontext(root.noted)) as root.noted:
                try:
                    yield metered
                except BaseException:
                    body_failed = True
                    raise
        finally:
            _REQUEST.reset(context)
            try:
                if metered is not None and metered.calls:
                    tickets[0].invoked = True
                with self._lock:
                    for ticket in list(tickets):
                        finish(ticket)
            finally:
                with self._lock:
                    # Even an unreadable usage property cannot leave a pending reservation.
                    for ticket in list(tickets):
                        finish(ticket, read_usage=False)
                    member.closed = True
                    # Imported scoped counts have no per-send observer: what the family's count holds beyond its
                    # sent tickets, and beyond the tickets still waiting in a context that is open, is charged
                    # once, here. Quiet callers' attempts are counted by MeteredCaller; neither may disappear.
                    imports = max(0, root.noted() - root.explained - len(root.waiting()))
                    root.explained += imports
                    extra = max(imports, (metered.calls if metered is not None else 0) - (root.charged - charged_before))
                    root.charged += extra
                    self._requests += extra
                    self.observe_overruns()
