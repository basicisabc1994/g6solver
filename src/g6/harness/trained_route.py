# SPDX-License-Identifier: Apache-2.0
"""The trained route consumer (W2b part 2): at a review's opening, the mode a frozen routing policy measured for the
review's feature cell, in place of the cold rule. Nothing shipped mounts a policy (``source``), so by default the cold
rule routes every review and nothing here is read or written.

A policy applies only when its calibration admission passes for this session's model family (``control._admitted``,
recorded as ``signal_calibration`` first) and names this policy's bytes and dataset, and when the policy is current:
its feature schema, candidate identity and family are this review's. A novel cell (no measured competence) keeps the
cold rule, which routes it slow. Otherwise the review takes the cheapest variant the policy froze as eligible for the
cell (eligibility, no greater false decline and no lower catch rate, was fixed when the policy was fitted); equal costs
take fast, then the lower variant digest. Nothing is fitted or learned here, and no model is called. The mode only
picks the review's existing fast or slow allowance: no check is waived and no cap is raised. Every other case keeps the
cold rule, and the reply's ``mode_route`` says which route ran and why. ``G6_LEARNED_ROUTER=off`` reads nothing.
"""
from __future__ import annotations

import math
import time
from contextvars import ContextVar
from pathlib import Path

from g6.core.cloud_consent import sha256
from g6.core.decoder_limits import json_value
from g6.harness import control_data
from g6.harness.workflow.typed_schema import accepts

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
    An invalid clock returns ``(None, None, 'deadline')`` at any stage, selecting the bounded slow fallback;
    ordinary elapsed deadlines retain their existing digest/reason and cold-rule behavior."""
    from g6.core.storage import contained, plain_file

    try:
        began = clock()
        if not math.isfinite(began):
            return None, None, "deadline"
        previous, broken_clock = began, False

        def timely():
            nonlocal previous, broken_clock
            now = clock()
            broken_clock = not math.isfinite(now) or now < previous
            previous = now
            return not broken_clock and now - began < MAX_SECONDS

        target = Path(path).absolute()
        target = contained(Path(target.anchor), target, refuse_links=True)
        if not target.exists():
            return None, None, "missing"
        plain_file(target)
        with target.open("rb") as stream:
            raw = stream.read(MAX_POLICY_BYTES + 1)
        on_time = timely()
        if broken_clock:
            return None, None, "deadline"
        if len(raw) > MAX_POLICY_BYTES or not on_time:
            return None, None, "unreadable"
    except FileNotFoundError:
        return None, None, "missing"
    except Exception:  # noqa: BLE001 - an unreadable policy routes nothing
        return None, None, "unreadable"
    digest = sha256(raw)
    try:
        value = json_value(raw, object_pairs_hook=_pairs, parse_constant=_nonfinite)
        if not timely():
            return None if broken_clock else digest, None, "deadline"
        validated = valid(value)
        if not timely():
            return None if broken_clock else digest, None, "deadline"
    except Exception:  # noqa: BLE001
        return digest, None, "unreadable"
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


def _judge(boundary, policy: dict, digest: str, cell, known) -> tuple[dict | None, str]:
    """The admission first (recorded before the decision that depends on it), then currency, then the cell."""
    from g6.harness import control

    family = _family(boundary)
    admitted = control._admitted(boundary, "mode_policy", digest, family)
    if admitted is None:
        return None, "not_admitted"
    if (admitted.policy_sha256 != digest or admitted.dataset_sha256 != policy["dataset_sha256"]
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
    except Exception:  # noqa: BLE001 - a host seam that fails mounts nothing
        path = None
    if path is None:
        return None
    from g6.harness.precoding import switched_off

    chosen, reason, digest = None, "off", None
    force_slow = False
    if not switched_off(LEARNED_ROUTER):
        digest, policy, reason = read(path)
        force_slow = reason == "deadline" and digest is None
        if policy is not None:
            chosen, reason = _judge(boundary, policy, digest, cell, known)
            status = "used" if chosen else "rejected" if reason in ("not_admitted", "stale") else "admitted"
            recorded = boundary.write("routing_policy", dict(policy_sha256=digest,
                                                              dataset_sha256=policy["dataset_sha256"],
                                                              version=policy["policy_version"], trials=policy["trials"],
                                                              status=status, objective=OBJECTIVE))
            if getattr(recorded, "status", None) not in _STORED:
                chosen, reason = None, "not_recorded"
                force_slow = recorded is None
    novelty = control_data.novelty(known)
    if chosen is not None:
        result = boundary.write("mode_selected", dict(mode=chosen["mode"], router_kind="trained", policy_sha256=digest,
                                                      risk=risk, novelty=novelty, competence_event=competence_event,
                                                      choice_reason="measured_cost"))
        if getattr(result, "status", None) in _STORED:
            _set_route(dict(router="trained", mode=chosen["mode"], reason="measured_cost", policy_sha256=digest))
            return chosen["mode"], result
        _set_route(dict(router="cold_rule", mode="slow", reason="not_recorded"))
        return "slow", result
    if force_slow:
        # A malformed clock or absent acknowledgement cannot justify the cheaper cold fast route.
        mode = "slow"
        result = boundary.write("mode_selected", dict(mode=mode, router_kind="cold_rule", risk=risk,
            novelty=novelty, competence_event=competence_event, choice_reason="fallback"))
    else:
        result = control_data.write_mode(boundary, risk, known, False, competence_event=competence_event)
        mode = control_data.cold_mode(risk, novelty, False)[0]
    stored = getattr(result, "status", None) in _STORED
    _set_route(dict(router="cold_rule", mode=mode if stored else "slow", reason=reason if stored else "not_recorded"))
    return mode, result


def taken() -> dict | None:
    """The route the review now opening took (None when no policy source was mounted), once."""
    found = _ROUTE.get()
    _ROUTE.set(None)
    return found


def reply_fields() -> dict:
    """The additive reply field for the review now open: ``mode_route``, or nothing when no policy was consulted."""
    try:
        from g6.harness import session_frame

        active = session_frame._REVIEW.get()
        route = getattr(active, "route", None) if active is not None and active._depth > 0 else None
        return {"mode_route": dict(route)} if isinstance(route, dict) else {}
    except Exception:  # noqa: BLE001 - a reply never fails for its route
        return {}
