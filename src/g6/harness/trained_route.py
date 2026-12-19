# SPDX-License-Identifier: Apache-2.0
"""The trained route consumer (W2b part 2): at a review's opening, the mode a frozen routing policy measured for the
review's feature cell, in place of the cold rule. Nothing shipped mounts a policy (``source``), so by default the cold
rule routes every review and no policy is read or written. Cold invocation links still require their own audit record.

A policy applies only when its calibration admission passes for this session's model family (recorded as
``signal_calibration`` first), its stored candidate/policy binding matches, and the policy is current:
its feature schema, candidate identity and family are this review's. A novel cell (no measured competence) keeps the
cold rule, which routes it slow. Otherwise the review takes the cheapest variant the policy froze as eligible for the
cell (eligibility, no greater false decline and no lower catch rate, was fixed when the policy was fitted); equal costs
take fast, then the lower variant digest. Nothing is fitted or learned here, and no model is called. The mode only
picks the review's existing fast or slow allowance: no check is waived and no cap is raised. Every other case keeps the
cold rule, and the reply's ``mode_route`` says which route ran and why. ``G6_LEARNED_ROUTER=off`` reads nothing.
The calibration, policy and trained mode acknowledgements must name schema-valid records read back from this review;
status alone never establishes that a policy was recorded. A finite read timeout is ``deadline`` at every stage.
"""
from __future__ import annotations

import math
import time
from contextvars import ContextVar
from importlib import import_module
from pathlib import Path

from g6.core.cloud_consent import sha256
from g6.core.component_process import ContainmentFailure, ExecutionInterrupted
from g6.core.decoder_limits import json_value
from g6.harness.workflow.typed_schema import accepts, validate

LETS_THROUGH = (ExecutionInterrupted, ContainmentFailure)

LEARNED_ROUTER = "G6_LEARNED_ROUTER"
MAX_POLICY_BYTES = 1024 * 1024
MAX_SECONDS = 1.0
VERSION = 1
OBJECTIVE = "cost_subject_to_catch_and_acceptance"
MAX_VARIANTS = 10
_STORED = ("written", "duplicate")
_KEYS = frozenset({"version", "objective", "schema_sha256", "candidate_sha256", "family", "dataset_sha256",
                   "policy_version", "trials", "cells"})
_VARIANT_KEYS = frozenset({"variant_sha256", "mode", "eligible", "cost"})
#: Python-only seam: the host's frozen routing policy file (a path), or None. Nothing shipped supplies one.
source = lambda: None   # noqa: E731
#: The route the review now opening took, until that review takes it (``taken``).
_ROUTE: ContextVar[dict | None] = ContextVar("g6_trained_route", default=None)
# The constructor's opening baseline, isolated with its pending route. No record field is added.
_WINDOW: ContextVar[tuple | None] = ContextVar("g6_review_window", default=None)


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate_key")
        result[key] = value
    return result


def _nonfinite(_):
    raise ValueError("nonfinite")


def read(path, *, clock=time.monotonic) -> tuple[str | None, dict | None, str]:
    """``(bytes digest, policy, reason)``: a bounded local read (at most 1 MiB, within one second, strict JSON);
    ``reason`` is ``read``, ``missing``, ``unreadable``, ``invalid`` or ``deadline``; the policy is None unless ``read``.
    Decode and validation must each finish within the deadline before the policy can route a review.
    Non-finite clocks are ``unreadable``; finite backward clocks are ``deadline``. Both keep the cold rule;
    finite elapsed deadlines are ``deadline`` at every stage, including exceptions, and keep the cold rule."""
    from g6.core.storage import contained, plain_file

    try:
        began = clock()
        if not math.isfinite(began):
            return None, None, "unreadable"
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - without a start clock no deadline can be established
        return None, None, "unreadable"
    previous, clock_reason = began, None

    def timely():
        nonlocal previous, clock_reason
        now = clock()
        if not math.isfinite(now):
            clock_reason = "unreadable"
        elif now < previous:
            clock_reason = "deadline"
        previous = now
        return clock_reason is None and now - began < MAX_SECONDS

    def failed():
        # The same captured monotonic deadline governs returns and exceptions.
        try:
            return "unreadable" if timely() else clock_reason or "deadline"
        except LETS_THROUGH:
            raise
        except Exception:  # noqa: BLE001 - a failed clock cannot establish elapsed time
            return "unreadable"

    try:
        target = Path(path).absolute()
        target = contained(Path(target.anchor), target, refuse_links=True)
        if not target.exists():
            return None, None, "missing"
        plain_file(target)
        with target.open("rb") as stream:
            raw = stream.read(MAX_POLICY_BYTES + 1)
        on_time = timely()
        if clock_reason:
            return None, None, clock_reason
        if not on_time:
            return None, None, "deadline"
        if len(raw) > MAX_POLICY_BYTES:
            return None, None, "unreadable"
        digest = sha256(raw)
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - an unusable policy keeps the cold rule, including a failed digest
        return None, None, failed()
    try:
        value = json_value(raw, object_pairs_hook=_pairs, parse_constant=_nonfinite)
        if not timely():
            if clock_reason:
                return None, None, clock_reason
            return digest, None, "deadline"
        validated = valid(value)
        if not timely():
            if clock_reason:
                return None, None, clock_reason
            return digest, None, "deadline"
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001
        return digest, None, failed()
    return (digest, value, "read") if validated else (digest, None, "invalid")


def valid(policy) -> bool:
    """The frozen policy's exact shape: every key, closed literals, digests, one row a cell, one variant a digest."""
    try:
        if type(policy) is not dict or set(policy) != _KEYS:
            return False
        if (type(policy["version"]) is not int or policy["version"] != VERSION or policy["objective"] != OBJECTIVE
                or policy["family"] not in ("codex", "claude")
                or not all(accepts("H", policy[key]) for key in ("schema_sha256", "candidate_sha256", "dataset_sha256"))
                or not accepts("U", policy["policy_version"]) or not accepts("U", policy["trials"])
                or type(policy["cells"]) is not list):
            return False
        cells = set()
        for row in policy["cells"]:
            if (type(row) is not dict or set(row) != {"scope_id", "variants"} or not accepts("H", row["scope_id"])
                    or row["scope_id"] in cells or type(row["variants"]) is not list
                    or not 1 <= len(row["variants"]) <= MAX_VARIANTS):
                return False
            cells.add(row["scope_id"])
            variants = set()
            for one in row["variants"]:
                if (type(one) is not dict or set(one) != _VARIANT_KEYS or not accepts("H", one["variant_sha256"])
                        or one["variant_sha256"] in variants or one["mode"] not in ("fast", "slow")
                        or type(one["eligible"]) is not bool or not accepts("N", one["cost"])):
                    return False
                variants.add(one["variant_sha256"])
        return True
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001
        return False


def choose(policy: dict, scope_id: str) -> tuple[dict | None, str]:
    """The cell's cheapest eligible variant (equal costs: fast, then the lower digest), or None and why not."""
    row = next((row for row in policy["cells"] if row["scope_id"] == scope_id), None)
    if row is None:
        return None, "not_in_policy"
    eligible = [one for one in row["variants"] if one["eligible"] is True]
    if not eligible:
        return None, "no_eligible_variant"
    return min(eligible, key=lambda one: (one["cost"], one["mode"] != "fast", one["variant_sha256"])), "measured_cost"


def _family(boundary) -> str:
    from g6.harness import session_frame

    frame = session_frame.current()
    client = frame.client if frame is not None and frame.session_id == boundary.session_id else None
    return {"codex": "codex", "claude_code": "claude"}.get(client, "unknown")


def _record_ids(boundary):
    """Snapshot before a decision's write, so an earlier review's record cannot stand in for this one."""
    try:
        return frozenset(e.event_id for e in boundary.record.events(task=boundary.task, run=boundary.run))
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - no readable store means no proven decision
        return None


def _identity(result):
    return (getattr(result, "status", None) in _STORED
            and accepts("H", getattr(result, "event_id", None)) and accepts("U", getattr(result, "seq", None)))


def _record_invocation(boundary, data):
    """An optional review-only marker never changes matching of older record envelopes.

    Entry invocations remain required and exact. A sink that records the internal
    review marker must return that marker; a sink that omits it retains the
    boundary's original attribution, as before review-local ambiguity scoping.
    """
    if data.get("invocation_id") is None:
        return getattr(boundary, "_record_invocation_id", boundary.invocation_id)
    return boundary.invocation_id


def _fresh_mode(boundary, event, before, competence_event, acknowledged):
    """Is this fresh decision attributable to this review, rather than another live review?

    A field-bearing decision belongs to its invocation even with a broken competence
    link. A legacy decision needs this review's acknowledgement or competence link.
    Direct select/cold_select callers keep their local freshness window.
    """
    window = _WINDOW.get()
    if window is not None and window[0] is boundary:
        before = window[1]
    return (before is not None and event.event_id not in before and event.kind == "mode_selected"
            and getattr(event, "task", boundary.task) == boundary.task
            and getattr(event, "run", boundary.run) == boundary.run
            and event.data.get("session_id") == boundary.session_id
            and (event.data["invocation_id"] == boundary.invocation_id
                 if "invocation_id" in event.data else
                 event.event_id == acknowledged or event.data.get("competence_event") == competence_event))


def _recorded(boundary, result, kind, expected, before):
    """Read the acknowledged identity, schema and payload; a second fresh mode decision is ambiguous."""
    if before is None or not _identity(result) or result.event_id in before:
        return None
    try:
        events = [e for e in boundary.record.events(task=boundary.task, run=boundary.run)
                  if e.event_id == result.event_id or (e.data.get("session_id") == boundary.session_id
                                                      and e.data.get("seq") == result.seq) or (
                      kind == "mode_selected" and _fresh_mode(
                          boundary, e, before, expected.get("competence_event"), result.event_id))]
        if len(events) != 1:
            return None
        event, = events
        data = event.data
        if (event.event_id != result.event_id or event.kind != kind or event.task != boundary.task
                or event.run != boundary.run or data.get("seq") != result.seq
                or data.get("session_id") != boundary.session_id or data.get("phase") != boundary.phase
                or data.get("invocation_id") != _record_invocation(boundary, data) or validate(kind, data)
                or any(data.get(key) != value for key, value in expected.items())):
            return None
        return event
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - an unreadable or unusable record proves no decision
        return None


def _cold_events(boundary):
    """Read the cold audit sink; a failing record reader never falls through to a second reader."""
    try:
        missing = object()
        reader = getattr(boundary.record, "events", missing)
        if reader is not missing:
            return tuple(reader(task=boundary.task, run=boundary.run))
        from g6.harness import session_frame

        frame = session_frame.current()
        if frame is not None and frame.session_id == boundary.session_id:
            return tuple(frame._events())
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - unreadable before or after the write keeps the slow allowance
        pass
    return None


def _cold_recorded(boundary, result, expected, before):
    """One fresh cold decision with audit agreement; attribution is checked separately for its link."""
    if before is None or not _identity(result):
        return None
    try:
        prior = {event.event_id for event in before}
        if result.event_id in prior:
            return None
        after = _cold_events(boundary)
        if after is None:
            return None
        matches = [event for event in after if event.event_id == result.event_id or (
            event.data.get("session_id") == boundary.session_id and event.data.get("seq") == result.seq) or (
            _fresh_mode(boundary, event, prior, expected.get("competence_event"), result.event_id))]
        if len(matches) != 1:
            return None
        event, = matches
        # Missing attribution cannot establish a link. Explicit contradictions
        # remain unknown, as do conflicting decisions or unreadable stores.
        attribution = ((getattr(event, "task", boundary.task), boundary.task),
                       (getattr(event, "run", boundary.run), boundary.run),
                       (event.data.get("invocation_id", _record_invocation(boundary, event.data)),
                        _record_invocation(boundary, event.data)),
                       (event.data.get("phase", boundary.phase), boundary.phase))
        if (event.event_id == result.event_id and event.kind == "mode_selected"
                and all(actual == wanted for actual, wanted in attribution)
                and event.data.get("session_id") == boundary.session_id and event.data.get("seq") == result.seq
                and all(event.data.get(key) == value for key, value in expected.items())):
            return event
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - an unusable audit event cannot change an allowance
        pass
    return None


def _judge(boundary, policy: dict, digest: str, cell, known) -> tuple[dict | None, str]:
    """The admission first (recorded before the decision that depends on it), then currency, then the cell."""
    from g6.harness import control

    control_data = import_module("g6.harness.control_data")
    family = _family(boundary)
    before = _record_ids(boundary)
    admitted, result = control._admission_record(boundary, "mode_policy", digest, family)
    if admitted is None or not _identity(result):
        return None, "not_admitted"
    expected = {key: value for key, value in vars(admitted).items() if value is not None}
    expected.update(bound_rate=.05, bound_upper=.10)
    calibration = _recorded(boundary, result, "signal_calibration", expected, before)
    if (calibration is None or calibration.data["candidate_sha256"] != control.CANDIDATE
            or calibration.data["policy_sha256"] != digest):
        return None, "not_recorded"
    if admitted.admitted is not True or admitted.reason != "pass" or admitted.signal != "mode_policy":
        return None, "not_admitted"
    if (admitted.dataset_sha256 != policy["dataset_sha256"]
            or policy["schema_sha256"] != control_data.SCHEMA_SHA256 or cell[1] != control_data.SCHEMA_SHA256
            or policy["candidate_sha256"] != control.CANDIDATE or policy["family"] != family):
        return None, "stale"
    if control_data.novelty(known) != "seen":
        return None, "novel_cell"
    return choose(policy, cell[0])


def _set_route(route):
    from g6.harness.workflow import typed_schema

    if typed_schema.validate_mode_route(route):
        raise ValueError("invalid_mode_route")
    _ROUTE.set(route)


def select(boundary, cell, risk, known, *, competence_event):
    """The review's ``(mode, mode_selected result)`` when a policy source is mounted; None when none is (the caller
    then routes by the cold rule exactly as before). Called once a review's competence is recorded."""
    _ROUTE.set(None)
    try:
        path = source()
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - a host seam that fails mounts nothing
        path = None
    if path is None:
        return None
    from g6.harness.precoding import switched_off

    control_data = import_module("g6.harness.control_data")
    chosen, reason, digest = None, "off", None
    if not switched_off(LEARNED_ROUTER):
        digest, policy, reason = read(path)
        if policy is not None:
            chosen, reason = _judge(boundary, policy, digest, cell, known)
            status = "used" if chosen else "rejected" if reason in ("not_admitted", "not_recorded", "stale") else "admitted"
            data = dict(policy_sha256=digest, dataset_sha256=policy["dataset_sha256"],
                        version=policy["policy_version"], trials=policy["trials"], status=status, objective=OBJECTIVE)
            before = _record_ids(boundary)
            try:
                recorded = boundary.write("routing_policy", data)
            except LETS_THROUGH:
                raise
            except Exception:  # noqa: BLE001 - a failed write keeps the cold rule
                recorded = None
            if _recorded(boundary, recorded, "routing_policy", data, before) is None:
                chosen, reason = None, "not_recorded"
    novelty = control_data.novelty(known)
    if chosen is not None:
        data = dict(mode=chosen["mode"], router_kind="trained", policy_sha256=digest,
                    risk=risk, novelty=novelty, competence_event=competence_event, choice_reason="measured_cost")
        before = _record_ids(boundary)
        try:
            result = boundary.write("mode_selected", data)
        except LETS_THROUGH:
            raise
        except Exception:  # noqa: BLE001 - an unrecorded mode changes no allowance
            result = None
        if _recorded(boundary, result, "mode_selected", data, before) is not None:
            _set_route(dict(router="trained", mode=chosen["mode"], reason="measured_cost", policy_sha256=digest))
            return chosen["mode"], result
        _set_route(dict(router="cold_rule", mode="slow", reason="not_recorded"))
        return "slow", None
    return cold_select(boundary, risk, known, competence_event=competence_event, reason=reason)


def cold_select(boundary, risk, known, *, competence_event, reason, unavailable=False):
    """Write one cold decision; an ambiguous, unproven or unreadable record is never linked."""
    control_data = import_module("g6.harness.control_data")
    before = _cold_events(boundary)
    result = (None if unavailable else
              control_data.write_mode(boundary, risk, known, False, competence_event=competence_event))
    novelty = control_data.novelty(known)
    mode, choice_reason = control_data.cold_mode(risk, novelty, False)
    if unavailable:
        choice_reason = "fallback"
    data = dict(mode=mode, router_kind="cold_rule", risk=risk, novelty=novelty,
                competence_event=competence_event, choice_reason=choice_reason)
    if unavailable:
        try:
            result = boundary.write("mode_selected", data)
        except LETS_THROUGH:
            raise
        except Exception:  # noqa: BLE001 - a failed observation authorizes no link
            result = None
    stored = _cold_recorded(boundary, result, data, before)
    attributed = (stored is not None and getattr(stored, "task", None) == boundary.task
                  and getattr(stored, "run", None) == boundary.run
                  and stored.data.get("invocation_id") == _record_invocation(boundary, stored.data)
                  and stored.data.get("phase") == boundary.phase)
    if stored is None:
        mode = "slow"
    if reason is not None or not attributed:
        _set_route(dict(router="cold_rule", mode=mode,
                        reason=reason if stored is not None and reason is not None else "not_recorded"))
    return mode, result if attributed else None


def taken() -> dict | None:
    """The route the review now opening took (None when no policy source was mounted), once."""
    found = _ROUTE.get()
    _ROUTE.set(None)
    return found


def reply_fields() -> dict:
    """The active policy/cold route, including audit failures; healthy unmounted feature cells omit it."""
    try:
        from g6.harness import session_frame

        active = session_frame._REVIEW.get()
        route = getattr(active, "route", None) if active is not None and active._depth > 0 else None
        return {"mode_route": dict(route)} if isinstance(route, dict) else {}
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - a reply never fails for its route
        return {}
