# SPDX-License-Identifier: Apache-2.0
"""Bounded, immutable observations of a caller-selected session; no artifact reads.

completion_hook delivers summary() at prompts and blocking Stops and records each with write().
"""
from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from types import MappingProxyType

from g6.core.ledger import canonical
from g6.harness.workflow.diagnose import RESULTS, RULES
from g6.harness.workflow.typed_schema import accepts
from g6.harness.workflow.typed_writer import WriteResult

MAX_EVENTS = 2000
MAX_SECONDS = 1.0
INVENTORIES = ("requirements", "predictions", "checks", "hypotheses", "retained", "control", "budget", "tool_use")
# W2A-P3: only the recheck join treats these diagnose/registry spellings alike.
_OBSERVABLE_JOIN = MappingProxyType({
    "accepted_check_at_base_commit": "accepted_check_at_base_commit",
    "next_run_after_the_setup_is_changed": "next_run_after_setup_is_changed",
    "next_review_after_the_answer": "next_review_after_answer",
    "next_round_after_the_intent_is_stated": "next_round_after_intent_stated",
})


@dataclass(frozen=True)
class Requirements:
    total: int | None = None
    with_executed_check: int | None = None
    not_established: tuple[str, ...] | None = None


@dataclass(frozen=True)
class Predictions:
    made: int | None = None
    checked: int | None = None
    failed: int | None = None
    failed_not_rechecked: tuple[str, ...] | None = None
    failed_not_rechecked_count: int | None = None


@dataclass(frozen=True)
class Checks:
    executed: int | None = None
    findings_open: int | None = None
    repaired: int | None = None
    repeated_unchanged: int | None = None


@dataclass(frozen=True)
class Hypotheses:
    standing: int | None = None
    refuted: int | None = None


@dataclass(frozen=True)
class Retained:
    retrieved: int | None = None
    executed: int | None = None
    findings: int | None = None


@dataclass(frozen=True)
class SelfView:
    status: str = "unavailable"
    events_read: int = 0
    requirements: Requirements = Requirements()
    predictions: Predictions = Predictions()
    checks: Checks = Checks()
    hypotheses: Hypotheses = Hypotheses()
    retained: Retained = Retained()
    mode: str = "unknown"
    outside_scope: str = "unknown"
    action: str = "unknown"
    budget: str = "unknown"
    not_observed: tuple[str, ...] = INVENTORIES
    bounds: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    truncated: bool = False

    @property
    def canonical_bytes(self) -> bytes:
        return canonical(asdict(self)).encode("utf-8")

    @property
    def view_sha256(self) -> str:
        return hashlib.sha256(self.canonical_bytes).hexdigest()


def _empty_history(repository_id):
    return ()


class _TimeBound(Exception):
    pass


def _budget(data):
    if data.get("complete") is not True:
        return "unknown"
    ratios = []
    for used, maximum in (("requests", "max_requests"), ("runs", "max_runs"), ("seconds", "max_seconds"),
                          ("input_tokens", "max_input_tokens"), ("output_tokens", "max_output_tokens")):
        if maximum not in data:
            if used in ("requests", "runs", "seconds"):
                return "unknown"
            continue
        cap, value = data[maximum], data.get(used)
        if not accepts("N", cap) or not accepts("N", value):
            return "unknown"
        ratios.append(value / cap if cap else math.inf)
    ratio = max(ratios)
    return "exhausted" if ratio >= 1 else "low" if ratio >= .8 else "ample"


def _hypothesis_id(value):
    return type(value) is str and len(value) == 32 and all(char in "0123456789abcdef" for char in value)


def _prediction_counts(events, checkpoint):
    """W2A-P: read only diagnose's closed fields, never expose their values.

    ProjectRecord.events preserves append order within a run. Reassessments are
    observations, not an invitation to infer or write a missing reassessment.
    """
    rules = {rule.name: rule for rule in RULES}
    explanations = {code for rule in RULES for code, _ in rule.explanations}
    observations = {expected for rule in RULES for _, expected in rule.explanations}
    # The session frame binds the task/run, even if foreign rows precede it.
    frame = next((e for e in events if e.kind == "session_open" and e.data.get("w_version") == 1), None)
    if frame is None:
        frame = next((e for e in events if e.data.get("w_version") == 1), events[0] if events else None)
    binding = (getattr(frame, "task", None), getattr(frame, "run", None))
    predictions, reassessments, checks = {}, {}, {}
    unreadable, sources = set(), set()
    observed = False
    for index, event in enumerate(events):
        checkpoint()
        if (getattr(event, "task", None), getattr(event, "run", None)) != binding:
            continue
        data = event.data
        if event.kind in ("prediction", "hypothesis_reassessed"):
            ident = data.get("hypothesis")
            readable = _hypothesis_id(ident)
            if event.kind == "prediction":
                rule = rules.get(data.get("rule")) if type(data.get("rule")) is str else None
                readable = (readable and rule is not None and
                            (data.get("explanation"), data.get("expected")) in rule.explanations and
                            data.get("observable") == rule.check["observable"])
            else:
                readable = (readable and data.get("result") in RESULTS and
                            ("standing" not in data or
                             (type(data["standing"]) is str and data["standing"] in explanations)))
            if not readable:
                unreadable.update(("predictions", "hypotheses"))
                continue
            observed = True
            if event.kind == "prediction":
                predictions.setdefault(ident, []).append(event)
            else:
                reassessments[ident] = (index, event)
        elif event.kind == "check_observed":
            result = data.get("result")
            hash(result)  # Preserve the unavailable view for unhashable results.
            if type(result) is not str:
                unreadable.update(("predictions", "hypotheses"))
                continue
            if result not in observations:
                continue
            # Both the existing direct id and W2b's SHA-256(UTF-8 id) join.
            ident, observable = data.get("hypothesis"), data.get("observable")
            if type(ident) is str and type(observable) is str:
                observable = _OBSERVABLE_JOIN.get(observable, observable)
                if observable in _OBSERVABLE_JOIN.values():
                    checks[(ident, observable)] = index

    if any(ident not in predictions for ident in reassessments):
        unreadable.update(("predictions", "hypotheses"))
        return Predictions(), Hypotheses(), set(), unreadable, False
    if not observed:
        return Predictions(), Hypotheses(), sources, unreadable, False
    checked = failed = standing = refuted = 0
    unrechecked = []
    for ident, recorded in predictions.items():
        checkpoint()
        own = recorded[0]  # reassess's own explanation is the first recorded.
        sources.update(event.event_id for event in recorded)
        latest = reassessments.get(ident)
        result = latest[1].data["result"] if latest else "unresolved"
        if latest:
            sources.add(latest[1].event_id)
        checked += result in ("retained", "revised", "retired")
        failed += result in ("revised", "retired")
        standing += result != "retired"
        refuted += result == "retired"
        if result in ("revised", "retired"):
            hashed = hashlib.sha256(ident.encode("utf-8")).hexdigest()
            observable = _OBSERVABLE_JOIN[own.data["observable"]]
            recheck = max(checks.get((ident, observable), -1), checks.get((hashed, observable), -1))
            if recheck <= latest[0]:
                # Only event ids may leave this reducer, never the legacy id.
                unrechecked.append(own.event_id)
    return (Predictions(len(predictions), checked, failed, tuple(unrechecked[:50]), len(unrechecked)),
            Hypotheses(standing, refuted), sources, unreadable, True)


def self_view(events, history=_empty_history, *, clock) -> SelfView:
    """Read a materialized sequence from ProjectRecord.events(task=..., run=...).

    The caller must preselect one session. Reads/callbacks must be nonblocking;
    Python cannot preempt a blocked callback without adding a worker lifecycle.
    History is read-only and cannot add prior-session counts to this session.
    """
    try:
        if isinstance(events, (str, bytes, bytearray, memoryview)) or not isinstance(events, Sequence):
            return SelfView()
        began = clock()

        def late():
            reading = clock()
            reading_finite = math.isfinite(reading)
            began_finite = math.isfinite(began)
            return not reading_finite or not began_finite or reading - began >= MAX_SECONDS

        bounds = ["events"] if len(events) > MAX_EVENTS else []
        selected = events[-MAX_EVENTS:]
        repository = selected[0].project if selected else ""
        history(repository)  # Availability only: outcomes are not this session's executions.
        held = []
        sessions = set()
        for event in selected:
            if late():
                return SelfView(status="partial", events_read=len(held), bounds=(*bounds, "time"))
            if not accepts("H", event.event_id) or event.project != repository:
                return SelfView()
            session = event.data.get("session_id")
            if session is not None:
                if not accepts("H", session):
                    return SelfView()
                sessions.add(session)
            if len(sessions) > 1:
                return SelfView()
            held.append(event)
        def checkpoint():
            if late():
                raise _TimeBound
        try:
            result = _reduce(held, tuple(bounds), checkpoint)
        except _TimeBound:
            return SelfView(status="partial", events_read=len(held), bounds=tuple(dict.fromkeys([*bounds, "time"])))
        if late() and "time" not in result.bounds:
            timed_bounds = tuple(name for name in ("events", "time", "record_storage", "record_events")
                                 if name == "time" or name in result.bounds)
            return SelfView(status="partial", events_read=len(held), bounds=timed_bounds)
        return result
    except Exception:
        return SelfView()


def _reduce(events, bounds, checkpoint):
    from g6.harness.session_frame import effective_review_meters
    from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
    from g6.harness.workflow.record import ProjectRecord

    by_id = {event.event_id: event for event in events}
    positions = {event.event_id: index for index, event in enumerate(events)}
    # Mode decisions are proposals. Only effective review readings establish
    # what ran, including a slow replacement after a provisional fast decision.
    # Read labels through the shared reader; never infer validity from raw rows.
    review_modes, runs = {}, set()
    for event in events:
        if event.kind != "budget_snapshot" or event.data.get("scope") != "review":
            continue
        checkpoint()
        binding = (event.project, getattr(event, "task", None), getattr(event, "run", None))
        if binding in runs or None in binding:
            continue
        runs.add(binding)
        try:
            readings, status = effective_review_meters(ProjectRecord(binding[0]), binding[1], binding[2])
        except Exception:
            continue
        if status is not None:
            continue
        for reading in readings:
            checkpoint()
            ceilings = tuple(reading.data.get(key) for key in ("max_seconds", "max_requests", "max_runs"))
            if ceilings == (FAST_REVIEW.seconds, FAST_REVIEW.requests, FAST_REVIEW.runs):
                review_modes[reading.event_id] = "fast"
            elif ceilings == (SLOW_REVIEW.seconds, SLOW_REVIEW.requests, SLOW_REVIEW.runs):
                review_modes[reading.event_id] = "slow"
    observed, sources = set(), set()
    prediction_counts, hypothesis_counts, prediction_sources, unreadable, prediction_observed = _prediction_counts(
        events, checkpoint)
    sources.update(prediction_sources)
    if prediction_observed:
        observed.update(("predictions", "hypotheses"))
    requirements = {}
    requirement_rows = 0
    inventory = None
    inventory_id = None
    latest = {}
    executed = {}
    authorities = []
    retrieved, reused, retained_findings = set(), set(), set()
    findings, repaired = {}, set()
    repeated = None
    record_bounds = set()
    reuse_observed = False
    mode = scope = action = budget = "unknown"

    def source(event):
        sources.add(event.event_id)

    def latest_source(event):
        if event.kind in latest:
            sources.discard(latest[event.kind])
        latest[event.kind] = event.event_id
        source(event)

    def earlier(ident, event, kind):
        other = by_id.get(ident)
        return other if other and other.kind == kind and positions[ident] < positions[event.event_id] else None

    for event in events:
        checkpoint()
        data, kind = event.data, event.kind
        if type(data.get("w_version")) is not int or data["w_version"] != 1:
            continue
        if kind == "requirement_inventory" and accepts("U", data.get("count")):
            inventory = data
            inventory_id = event.event_id
            requirements = {}
            requirement_rows = 0
            observed.add("requirements")
            latest_source(event)
        elif kind == "intent_requirement" and accepts("H", data.get("requirement_sha256")):
            if inventory is not None and data.get("inventory_event", inventory_id) == inventory_id:
                requirement_rows += 1
                if data.get("valid", True) is True:
                    requirements[data["requirement_sha256"]] = event
        elif kind == "check_recorded":
            observed.add("checks")
            if (data.get("completed") is True and data.get("verdict") in ("passed", "failed") and
                    accepts("H", data.get("check_sha256"))):
                executed[event.event_id] = event
                source(event)
                check = data["check_sha256"]
                if data["verdict"] == "passed" and data.get("side") == "patch":
                    for ident, finding in list(findings.items()):
                        if finding == check:
                            repaired.add(ident)
                            del findings[ident]
        elif kind == "authority_decision":
            authorities.append(event)
            check = earlier(data.get("patch_check_event"), event, "check_recorded")
            if (check and check.event_id in executed and check.data["check_sha256"] == data.get("check_sha256") and
                    check.data.get("side") == "patch" and check.data["verdict"] == "failed" and
                    data.get("admitted") is True and data.get("disposition") == "finding"):
                findings[event.event_id] = data["check_sha256"]
                source(event)
        elif kind == "memory_retrieved":
            observed.add("retained")
            if data.get("admitted") is True:
                retrieved.add(event.event_id)
                source(event)
        elif kind == "memory_reused":
            reuse_observed = True
            observed.add("retained")
            retrieval = earlier(data.get("retrieval_event"), event, "memory_retrieved")
            check = earlier(data.get("check_event"), event, "check_recorded")
            if (retrieval and retrieval.event_id in retrieved and check and check.event_id in executed and
                    data.get("complete") is True and
                    data.get("check_sha256") == retrieval.data.get("check_sha256") == check.data["check_sha256"]):
                reused.add(data["check_event"])
                source(event)
                if data.get("result") == "finding":
                    retained_findings.add(data["check_event"])
        elif kind == "mode_selected" and data.get("mode") in ("fast", "slow"):
            observed.add("control")
            mode = "unknown"
            latest_source(event)
        elif kind == "competence_assessed":
            observed.add("control")
            if data.get("reason") in ("unknown", "version_mismatch"):
                scope = "unknown"
            elif type(data.get("outside_scope")) is bool:
                scope = "yes" if data["outside_scope"] else "no"
            latest_source(event)
        elif kind == "control_decision" and data.get("action") in ("proceed", "slow", "advise", "ask", "defer", "cannot_complete"):
            observed.add("control")
            action = data["action"]
            latest_source(event)
        elif kind == "budget_snapshot" and data.get("scope") == "session":
            observed.add("budget")
            budget = _budget(data)
            latest_source(event)
        elif kind == "budget_snapshot" and data.get("scope") == "review":
            mode = review_modes.get(event.event_id, "unknown")
            if mode != "unknown":
                observed.add("control")
                source(event)
        elif (kind == "loop_observed" and type(data.get("unchanged_patch")) is bool and
              accepts("U", data.get("repeats"))):
            repeated = data["repeats"] if data["unchanged_patch"] else 0
            if kind in latest:
                sources.discard(latest[kind])
            latest[kind] = event.event_id
            if repeated:
                source(event)
        elif kind == "limit_reached" and data.get("category") in ("storage", "events"):
            record_bounds.add("record_" + data["category"])
        elif kind == "protected_tool" and data.get("status") == "observed":
            observed.add("tool_use")

    checked_requirements, established = set(), set()
    for event in authorities:
        checkpoint()
        data = event.data
        check = earlier(data.get("patch_check_event"), event, "check_recorded")
        requirement = data.get("requirement_sha256")
        if (accepts("H", requirement) and requirement in requirements and check and check.event_id in executed and
                check.data["check_sha256"] == data.get("check_sha256")):
            checked_requirements.add(requirement)
            source(event)
            if (data.get("admitted") is True and data.get("disposition") == "positive" and
                    check.data.get("side") == "patch" and check.data["verdict"] == "passed"):
                established.add(requirement)
    for ident in findings:
        checkpoint()
        requirement = by_id[ident].data.get("requirement_sha256")
        if accepts("H", requirement):
            established.discard(requirement)
    req = Requirements()
    if inventory is not None:
        for event in requirements.values():
            source(event)
        req = Requirements(len(requirements), len(checked_requirements) if "checks" in observed else None,
                           tuple(sorted(set(requirements) - established)))
        if inventory.get("status") != "complete" or requirement_rows != inventory["count"]:
            observed.discard("requirements")
            req = Requirements(inventory["count"], len(checked_requirements) if "checks" in observed else None, None)

    bounds = (*bounds, *(name for name in ("record_storage", "record_events") if name in record_bounds))
    missing = tuple(name for name in INVENTORIES if name not in observed or name in unreadable)
    source_ids = tuple(event.event_id for event in reversed(events) if event.event_id in sources)
    # Duplicate occurrence ids cannot inflate the bounded source trace.
    source_ids = tuple(dict.fromkeys(source_ids))
    return SelfView(status="partial" if bounds or missing else "complete", events_read=len(events),
                    requirements=req,
                    predictions=prediction_counts,
                    checks=Checks(len(executed), len(findings) if authorities else None,
                                  len(repaired) if authorities else None, repeated)
                    if "checks" in observed else Checks(),
                    hypotheses=hypothesis_counts,
                    retained=Retained(len(retrieved), len(reused) if reuse_observed else None,
                                      len(retained_findings) if reuse_observed else None)
                    if "retained" in observed else Retained(),
                    mode=mode, outside_scope=scope, action=action, budget=budget,
                    not_observed=missing, bounds=bounds, sources=source_ids[:50], truncated=len(source_ids) > 50)


def _number(value):
    return str(value) if accepts("U", value) else "unknown"


def _count(value):
    return _number(len(value)) if type(value) is tuple and all(accepts("H", item) for item in value) else "unknown"


def _literal(value, allowed):
    return value if type(value) is str and value in allowed else "unknown"


def summary(view) -> str:
    """One fixed template; even a fabricated SelfView cannot inject string content."""
    try:
        r, p, c, h, k = view.requirements, view.predictions, view.checks, view.hypotheses, view.retained
        text = (
            "G6's record of this session.\n"
            f"Status {_literal(view.status, ('complete', 'partial', 'unavailable'))}. "
            f"Requirements {_number(r.total)}; checked {_number(r.with_executed_check)}; not established {_count(r.not_established)}.\n"
            f"Predictions {_number(p.made)}; checked {_number(p.checked)}; failed {_number(p.failed)}; unrechecked {_number(p.failed_not_rechecked_count)}.\n"
            f"Checks {_number(c.executed)}; open {_number(c.findings_open)}; repaired {_number(c.repaired)}; repeated {_number(c.repeated_unchanged)}.\n"
            f"Hypotheses standing {_number(h.standing)}; refuted {_number(h.refuted)}. "
            f"Retained retrieved {_number(k.retrieved)}; executed {_number(k.executed)}; findings {_number(k.findings)}.\n"
            f"Mode {_literal(view.mode, ('fast', 'slow'))}; outside scope {_literal(view.outside_scope, ('yes', 'no'))}; "
            f"action {_literal(view.action, ('proceed', 'slow', 'advise', 'ask', 'defer', 'cannot_complete'))}; "
            f"budget {_literal(view.budget, ('ample', 'low', 'exhausted'))}.\n"
            "Not observed: " + (",".join(name for name in INVENTORIES if name in view.not_observed) or "none") + "."
        )
        # Safe integers can be long; keep the template intact by replacing oversized counts.
        if len(text) > 600:
            return summary(SelfView(status=view.status))
        return text
    except Exception:
        return summary(SelfView())


def write(boundary, view, *, point, delivered, summary) -> WriteResult:
    """At most one typed write; completion_hook delivers the fixed text without an artifact."""
    try:
        data = dict(point=point, view_sha256=view.view_sha256, status=view.status, events_read=view.events_read,
                    sources=view.sources, truncated=view.truncated, delivered=delivered, summary_chars=0)
        if delivered != "none":
            expected = globals()["summary"](view)
            if type(summary) is not str or summary != expected:
                return WriteResult("missing", missing=("field_type",))
            data.update(summary_sha256=hashlib.sha256(summary.encode("utf-8")).hexdigest(), summary_chars=len(summary))
        return boundary.write("self_view", data)
    except Exception:
        return WriteResult("missing", missing=("internal_error",))
