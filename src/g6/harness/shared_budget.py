# SPDX-License-Identifier: Apache-2.0
"""One bounded-work meter shared by stages, backend retries and supervised runner attempts.

No backend is selected or called here; backend_request() yields the existing MeteredCaller. This
module opens readings in bound Stop and MCP review frames; stages do not draw on it yet.
Characters remain characters in MeteredCaller;
provider usage is the only source of token categories. Whole-client token refusal is unknown.
"""
from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable, Mapping
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar, Token
from dataclasses import dataclass

from g6.core import model_calls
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

    __slots__ = ("meter", "tickets", "finish", "closed", "root", "members", "noted", "explained", "charged")

    def __init__(self, meter, tickets):
        self.meter, self.tickets, self.closed = meter, tickets, False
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
        self.noted: Callable[[], int] = lambda: 0
        self.preexisting: dict[_Request, int | None] = {}


_ACTIVE: ContextVar[tuple[object, ...]] = ContextVar("g6_shared_budget_active", default=())
_WORK: ContextVar[tuple[_Work, ...]] = ContextVar("g6_shared_budget_work", default=())
_REQUEST: ContextVar[tuple[_Request, ...] | None] = ContextVar("g6_shared_budget_request", default=None)
_PURPOSES = {"intent", "investigator", "semantic", "proposer", "critic", "other"}
_FAMILIES = {"codex", "claude", "unknown"}
_TOKENS = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_tokens")


@dataclass
class _Count:
    counter: object
    owner: ContextVar
    token: Token
    scopes: tuple
    meter: SharedBudget
    opening: _Work | _Request
    closing: bool = False
    drained: bool = False
    refused: bool = False


_COUNTS: ContextVar[tuple[_Count, ...]] = ContextVar("g6_shared_budget_counts", default=())
# Detached or refused core generators must not perform unchecked resets during garbage collection.
# Retain them unless an ownership-checked, scope-checked drain can close them safely.
_REFUSED_COUNTS: dict[int, _Count] = {}


@contextmanager
def _counting(before_call, meter, opening):
    """Defer an outer counter's reset until this module's counters above it have exited.

    Normally closed work guards are already inert. A separate token checks context ownership so a
    copied child context never unwinds its parent's deferred counters.
    Crossing a foreign core scope refuses before reset and leaves affected live guards refusing
    further notes until their openings end. Their meters cannot report a complete end.
    Detached or refused core generators remain retained until a safe drain; abandoning the context does
    not certify cleanup or permit their unchecked garbage-collection reset.
    """
    def guarded():
        if entry.opening.closed:
            return
        if entry.refused:
            raise BudgetRefused("G6_E_COUNTER_SCOPE_ORDER: cannot reset across a live foreign core scope")
        before_call()

    def refuse(stack):
        for affected in stack:
            if not affected.drained and (affected is entry or not affected.opening.closed):
                affected.refused = True
                affected.meter._tainted = True
                _REFUSED_COUNTS[id(affected)] = affected
        raise BudgetRefused("G6_E_COUNTER_SCOPE_ORDER: cannot reset across a live foreign core scope")

    counter = counting(before_call=guarded)
    noted = counter.__enter__()
    owner = ContextVar("g6_shared_counter_owner")
    entry = _Count(counter, owner, owner.set(None), model_calls._scopes.get(), meter, opening)
    _COUNTS.set((*_COUNTS.get(), entry))
    try:
        yield noted
    finally:
        entry.closing = True
        stack = _COUNTS.get()
        # An earlier host reset can detach an abandoned opening. Its retained generator
        # must never reset this context later, or poison unrelated live work on collection.
        live = model_calls._scopes.get()
        if entry.scopes[-1] not in live:
            refuse((entry,))  # Lost accounting cannot certify completion or reset later scopes.
        for abandoned in stack:
            if (abandoned.closing and abandoned.scopes[-1] not in live
                    and (abandoned is not entry or not abandoned.refused)):
                _REFUSED_COUNTS[id(abandoned)] = abandoned
                stack = tuple(item for item in stack if item is not abandoned)
        if entry not in stack:
            _REFUSED_COUNTS[id(entry)] = entry
        _COUNTS.set(stack)
        # A foreign scope between this opening and a later one can reset away that later guard.
        if entry in stack:
            later = stack[stack.index(entry) + 1:]
            expected = (*entry.scopes, *(item.scopes[-1] for item in later if not item.drained))
            if model_calls._scopes.get() != expected:
                refuse(stack)
        while stack and stack[-1].closing:
            current = stack[-1]
            if not current.drained:
                try:
                    current.owner.reset(current.token)
                except ValueError:  # inherited from a different execution context
                    break
                # Keep ownership available if a foreign scope prevents this deferred drain.
                current.token = current.owner.set(None)
                if model_calls._scopes.get() != current.scopes:
                    if current.refused and current is not entry:
                        break  # Retain the unsafe old drain without refusing this safe exit.
                    refuse(stack)
                current.owner.reset(current.token)
            stack = stack[:-1]
            _COUNTS.set(stack)
            if not current.drained:
                current.drained = True
                current.counter.__exit__(None, None, None)
                _REFUSED_COUNTS.pop(id(current), None)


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

    def _guard(self, standalone=None):
        # Capture the scope itself: another independent opening cannot replace or close it.
        work = self._active_work()
        return lambda: self._before_send(work, standalone)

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
        """Before/end snapshots, including a refused start. Supported scopes preserve host exceptions.

        cleanup_confirmed is a trusted supervisor's fact, never inferred from returning normally.
        Guards retained from a supported opening become inert when its work scope closes.
        Work counters unwind in opening order's reverse even when work exits out of order.
        A foreign core counter crossing that order refuses with G6_E_COUNTER_SCOPE_ORDER;
        affected live guards refuse notes until their openings end; affected work ends remain incomplete.
        Pre-existing backend families own only counts overlapping this work's counter;
        that overlap is frozen at backend closure, excluding sibling-only and later imports.
        """
        if self._active_work() is not None:
            with self.stage(minimum_seconds=minimum_seconds):
                yield self
            return
        work = _Work(self)
        with self._lock:
            seen = set()
            for member in reversed(_REQUEST.get() or ()):
                root = member.root
                if member.meter is self and not root.closed and root not in seen:
                    work.preexisting[root] = None
                    seen.add(root)
            self._cleanup_confirmed = False
            self.snapshot()
            self._works.add(work)
        _ACTIVE.set((*_ACTIVE.get(), self))
        _WORK.set((*_WORK.get(), work))
        normal = False
        def noted():
            return 0
        try:
            self.require_time(minimum_seconds)
            with _counting(self._guard(), self, work) as noted:
                work.noted = noted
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
                # While a pre-existing family remains open, every work count also belongs to it.
                # Closure freezes only THIS work's overlap, never the family's sibling counts.
                preexisting = sum(noted() if overlap is None else overlap
                                  for overlap in work.preexisting.values())
                self._requests += max(0, noted() - work.orphans - sum(root.explained for root in work.roots)
                                      - preexisting)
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

    def _before_send(self, work, standalone=None):
        """Existing counter invokes this before increment/send; repeated scopes share one Note.

        Admission is this meter's own fact: each admitted note gets its own ticket, charged here. Whether a later
        guard then refuses the note is read afterwards, from the count of the backend context's family."""
        with self._lock:
            if (work is not None and work.closed) or (work is None and (standalone is None or standalone.closed)):
                return
            note = noting()
            if note is not None and note in self._notes:
                return
            member = next((member for member in reversed(_REQUEST.get() or ())
                           if member.meter is self and not member.closed), None)
            thread = threading.current_thread()
            finishing = []
            for other in member.root.members if member is not None else ():
                for earlier in list(other.tickets):
                    # A thread notes again, or ends, only after its last note met its fate: read that fate now.
                    if earlier.observed and not earlier.settled and (
                            earlier.thread is thread or not earlier.thread.is_alive()):
                        finishing.append((other, earlier))
        # Receipt getters are backend code: they may wait for another thread to enter this guard.
        for other, earlier in finishing:
            other.finish(earlier, final=False)
        with self._lock:
            if (work is not None and work.closed) or (work is None and (standalone is None or standalone.closed)):
                return
            if note is not None and note in self._notes:
                return
            # The backend may have closed while its receipt was being read outside the lock.
            member = next((member for member in reversed(_REQUEST.get() or ())
                           if member.meter is self and not member.closed), None)
            if member is None:
                # No open backend owns this note's fate; settle it here.
                ticket = self.reserve_request()
                self._admit(ticket, note)
                if work is not None:
                    work.orphans += 1
                self._mark_sent(ticket)
                self.settle_request(ticket)
                return
            root = member.root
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
        A standalone guard lives until its own backend opening closes, independently of work openings.
        Receipt properties and mapping copies run outside the meter lock, serialized per opening.
        """
        if purpose not in _PURPOSES or family not in _FAMILIES or not accepts("U", max_output_chars) or max_output_chars < 1:
            raise ValueError("valid request attribution and character bound required")
        outer = next((member for member in reversed(_REQUEST.get() or ())
                      if member.meter is self and not member.closed and not member.root.closed), None)
        tickets = [self.reserve_request(purpose=purpose, family=family)]
        member = _Request(self, tickets)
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
        finish_lock = threading.Lock()
        def finish(ticket, *, read_usage=True, final=True):
            nonlocal old_usage
            # An observer must not wait on a receipt getter which might itself be joining this thread.
            # Exit waits outside the meter lock; observers leave an in-flight read to its current owner.
            if not finish_lock.acquire(blocking=final):
                return
            try:
                with self._lock:
                    if ticket.settled:
                        return
                    provider = None
                    if ticket.observed and not ticket.sent:
                        # Each note that passed every guard or child's imported send adds one unit.
                        # Leave a unit undecided before exit when another waiting ticket could claim it.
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
                    with self._lock:
                        if ticket.observed and not ticket.sent:
                            self.refuse(ticket)
                        else:
                            self.settle_request(ticket, usage=provider if ticket.sent else None)
            finally:
                finish_lock.release()
        member.finish = finish
        _REQUEST.set((*(_REQUEST.get() or ()), member))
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
            with (_counting(self._guard(member), self, member) if root is member else nullcontext(root.noted)) as root.noted:
                try:
                    yield metered
                except BaseException:
                    body_failed = True
                    raise
        finally:
            # Remove only this opening; token reset would discard later live backends.
            # The tuple belongs to this context, while each member retains its family ledger.
            _REQUEST.set(tuple(other for other in (_REQUEST.get() or ()) if other is not member) or None)
            try:
                if metered is not None and metered.calls:
                    tickets[0].invoked = True
                for ticket in list(tickets):
                    finish(ticket)
            finally:
                # Even an unreadable usage property cannot leave a pending reservation.
                while True:
                    with self._lock:
                        unfinished = [ticket for ticket in tickets if not ticket.settled]
                        if not unfinished:
                            # Close atomically with the final drain: a guard cannot append an unowned ticket.
                            # Imported totals bypass observers. Sample the family and its work
                            # overlaps together, so a child import cannot straddle this boundary.
                            with model_calls._lock:
                                member.closed = True
                                count = root.noted()
                                if root is member:
                                    for work in self._works:
                                        if root in work.preexisting:
                                            work.preexisting[root] = work.noted()
                            # Unexplained counts beyond waiting tickets are imports; quiet caller attempts
                            # beyond what the family already charged are retained too.
                            imports = max(0, count - root.explained - len(root.waiting()))
                            root.explained += imports
                            extra = max(imports, (metered.calls if metered is not None else 0)
                                        - (root.charged - charged_before))
                            root.charged += extra
                            self._requests += extra
                            self.observe_overruns()
                            break
                    for ticket in unfinished:
                        finish(ticket, read_usage=False)
