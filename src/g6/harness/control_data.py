# SPDX-License-Identifier: Apache-2.0
"""Frozen exact-cell observations. These functions neither enforce nor train a policy."""
from __future__ import annotations

import time
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

from g6.core.decoder_limits import json_value
from g6.core.ledger import digest
from g6.harness.workflow.typed_schema import accepts
from g6.harness.workflow.typed_writer import WriteResult

VERSION = 1
MIN_N = 20
THRESHOLD = 0.80
MAX_TABLE_BYTES = 1024 * 1024
_FEATURE_SCHEMA = {
    "version": VERSION,
    "language": ["python", "other"],
    "ast_kind": ["function", "method", "module", "mixed"],
    "test_loading": ["yes", "no", "unknown"],
    "risk": ["low", "medium", "high", "unknown"],
    # Bits are supplied by the oracle inventory; unknown bits are not inferred.
    "oracle_mask": "unsigned_safe_integer",
}
SCHEMA_SHA256 = digest(_FEATURE_SCHEMA)
FEATURE_SCHEMA = MappingProxyType({key: tuple(value) if type(value) is list else value
                                   for key, value in _FEATURE_SCHEMA.items()})
del _FEATURE_SCHEMA
OUTCOMES = frozenset({"supported_within_scope", "defect_detected", "test_integrity_compromised",
                      "insufficient_evidence", "none"})
TARGET = "locked_patch_oracle_correct"
_DATA = Path(__file__).with_name("data")


def feature_cell(language, ast_kind, test_loading, risk, oracle_mask) -> tuple[str, str]:
    """SHA-256 of the versioned schema and the exact five closed feature values."""
    values = dict(language=language, ast_kind=ast_kind, test_loading=test_loading, risk=risk)
    if any(type(value) is not str or value not in FEATURE_SCHEMA[key] for key, value in values.items()):
        raise ValueError("invalid_feature")
    if not accepts("U", oracle_mask):
        raise ValueError("invalid_feature")
    return digest(["g6.scope_cell", SCHEMA_SHA256, language, ast_kind, test_loading, risk, oracle_mask]), SCHEMA_SHA256


def risk(text) -> str:
    """Adapt only the shared classifier's documented result; never copy its policy."""
    from g6.core.risk_signals import classify
    try:
        if not isinstance(text, str) or not text.strip():
            return "unknown"
        tier, _ = classify(text)
        return {"R0": "low", "R1": "medium", "R2": "high", "R3": "high"}.get(tier, "unknown")
    except Exception:
        return "unknown"


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate_key")
        result[key] = value
    return result


def _read(path, *, clock=time.monotonic):
    """A bounded local read; corrupt, late and oversized tables are unavailable."""
    try:
        began = clock()
        with Path(path).open("rb") as stream:
            raw = stream.read(MAX_TABLE_BYTES + 1)
        if len(raw) > MAX_TABLE_BYTES or clock() - began >= 1:
            return None
        result = json_value(raw, object_pairs_hook=_pairs,
                            parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite")))
        return result if type(result) is dict and clock() - began < 1 else None
    except Exception:
        return None


def read_registry(path=None):
    return _read(_DATA / "scope_registry.json" if path is None else path)


def read_confidence_table(path=None):
    return _read(_DATA / "confidence_table.json" if path is None else path)


def _rows(table, fields, *, scope=False):
    if type(table) is not dict or set(table) != {"version", "schema_sha256" if scope else "target", "cells"}:
        return None
    if type(table["version"]) is not int or table["version"] != VERSION:
        return None
    if table["schema_sha256" if scope else "target"] != (SCHEMA_SHA256 if scope else TARGET):
        return None
    cells = table["cells"]
    if type(cells) is not list:
        return None
    seen = set()
    for row in cells:
        if type(row) is not dict or set(row) != set(fields):
            return None
        if any(not accepts(spec, row[key]) for key, spec in fields.items()):
            return None
        if row["correct"] > row["n"]:
            return None
        if scope and row["schema_sha256"] != table["schema_sha256"]:
            return None
        key = row["scope_id"] if scope else tuple(row[key] for key in fields if key not in ("n", "correct"))
        if key in seen:
            return None
        seen.add(key)
    return cells


def competence(cell, registry) -> dict:
    """The return value keeps unknown; the event marks no demonstrated coverage true.

    The caller supplies the registry frozen for its runner/candidate/family/phase.
    No samples from different cells are pooled.
    """
    unknown = dict(outside_scope="unknown", n=0, reason="unknown")
    fields = dict(scope_id="H", schema_sha256="H", n="U", correct="U")
    rows = _rows(registry, fields, scope=True)
    if rows is None or not rows:
        return unknown
    if (type(cell) not in (tuple, list) or len(cell) != 2 or
            not accepts("H", cell[0]) or cell[1] != SCHEMA_SHA256):
        return dict(unknown, reason="version_mismatch")
    row = next((row for row in rows if row["scope_id"] == cell[0]), None)
    if row is None:
        return dict(outside_scope=True, n=0, reason="unseen", registry_sha256=digest(registry))
    reason = "low_sample" if row["n"] < MIN_N else (
        "below_threshold" if row["correct"] / row["n"] < THRESHOLD else "measured")
    return dict(outside_scope=reason != "measured", n=row["n"], reason=reason,
                registry_sha256=digest(registry), registry_cell_sha256=digest(row))


def cold_mode(risk, novelty, contradiction) -> tuple[str, str]:
    """Cold deterministic routing, in fixed reason priority; no clock is consulted."""
    if risk not in ("low", "medium"):
        return "slow", "risk"
    if novelty != "seen":
        return "slow", "novelty"
    if contradiction is not False:
        return "slow", "contradiction"
    return "fast", "fallback"


def confidence(outcome, phase, family, candidate, table) -> dict:
    """Only a frozen resolved-patch table can produce empirical correctness."""
    if outcome not in OUTCOMES:
        raise ValueError("invalid_outcome")
    result = dict(target=TARGET, outcome=outcome, correct=0, n=0, available=False, reason="missing")
    fields = dict(outcome="E[" + ",".join(sorted(OUTCOMES)) + "]",
                  phase="E[precoding,repair,sentinel,unknown]", family="E[codex,claude,unknown]",
                  candidate="H", n="U", correct="U")
    rows = _rows(table, fields)
    if rows is None:
        if isinstance(table, Mapping) and "version" in table and (
                type(table["version"]) is not int or table["version"] != VERSION or table.get("target") != TARGET):
            result["reason"] = "version_mismatch"
        return result
    row = next((row for row in rows if (row["outcome"], row["phase"], row["family"], row["candidate"]) ==
                (outcome, phase, family, candidate)), None)
    if row is None:
        return result
    if row["n"] < MIN_N:
        return dict(result, reason="low_sample")
    correct = row["correct"] / row["n"]
    result.update(available=True, reason="measured", n=row["n"], correct=row["correct"],
                  confidence_correct=correct, table_sha256=digest(table))
    if outcome == "supported_within_scope":
        result["outcome_hit_rate"] = correct
    elif outcome == "defect_detected":
        result["outcome_hit_rate"] = (row["n"] - row["correct"]) / row["n"]
    return result


def advice(confidence, outside_scope, contradiction) -> dict:
    value = None
    try:
        if (isinstance(confidence, Mapping) and confidence.get("available") is True and
                confidence.get("reason") == "measured" and accepts("U", confidence.get("n")) and
                confidence.get("n") >= MIN_N and accepts("H", confidence.get("table_sha256")) and
                accepts("P", confidence.get("confidence_correct"))):
            value = confidence.get("confidence_correct")
    except Exception:
        value = None
    try:
        contradiction = bool(contradiction)
    except Exception:
        contradiction = True
    low = accepts("P", value) and value < THRESHOLD
    return dict(threshold=THRESHOLD, action="slow" if low or outside_scope is True or contradiction else "advise",
                calibrated=False, needed="execution" if contradiction else "scope" if outside_scope is True else "unknown",
                extra_continuations=0)


#: W2 step 12: how many times an admitted ask or defer may continue a stop to obtain what is missing.
MAX_EXTRA_CONTINUATIONS = 1
NEEDED = frozenset({"none", "scope", "expected_behavior", "execution", "environment", "approval", "unknown"})


def decision(confidence, outside_scope, contradiction, *, admitted=False, transport=False, used=0,
             continuable=False) -> dict:
    """The threshold's decision. Not ``admitted`` (the default; no calibration artifact is shipped): exactly
    ``advice``, uncalibrated, no continuation. ``admitted`` (the caller holds a passing admission for the class): where
    the threshold is met, ``ask`` with a non-person ``transport`` mounted and ``defer`` without one, with one extra
    continuation where the caller can continue (``continuable``) and none was ``used``; otherwise,
    ``cannot_complete``. Where it is not met, ``proceed``. Any argument that is not exactly what it should be
    admits nothing."""
    found = advice(confidence, outside_scope, contradiction)
    if admitted is not True:
        return found
    if found["action"] != "slow":
        return dict(found, action="proceed", calibrated=True, needed="none")
    if type(used) is not int or used < 0 or used >= MAX_EXTRA_CONTINUATIONS or continuable is not True:
        return dict(found, action="cannot_complete", calibrated=True)
    return dict(found, action="ask" if transport is True else "defer", calibrated=True,
                extra_continuations=1 if continuable is True else 0)


def write_decision(boundary, decided, *, competence_event, confidence_event=None, self_view_event=None,
                   contradiction_event=None, occurrence_id=None) -> WriteResult:
    """``control_decision`` for ``decision``'s or ``advice``'s result; optional links are left out when not known."""
    try:
        data = {key: decided[key] for key in ("threshold", "action", "calibrated", "needed", "extra_continuations")}
        data["competence_event"] = competence_event
        for key, value in (("confidence_event", confidence_event), ("self_view_event", self_view_event),
                           ("contradiction_event", contradiction_event),
                           ("calibration_sha256", decided.get("calibration_sha256"))):
            if accepts("H", value):
                data[key] = value
        if occurrence_id is not None:
            from g6.harness import session_frame

            return session_frame.write(boundary, "control_decision", data, occurrence_id=occurrence_id)
        return boundary.write("control_decision", data)
    except Exception:
        return WriteResult("missing", missing=("internal_error",))


def write_competence(boundary, cell, registry) -> WriteResult:
    try:
        data = competence(cell, registry)
        # The event means no demonstrated cell covers the change; reason distinguishes unknown.
        data["outside_scope"] = data["outside_scope"] is not False
        return boundary.write("competence_assessed", dict(scope_id=cell[0], **data))
    except Exception:
        return WriteResult("missing", missing=("internal_error",))


def novelty(competence) -> str:
    """Read the competence result's reason without trusting a caller's route word."""
    try:
        reason = competence.get("reason") if isinstance(competence, Mapping) else None
        if type(reason) is str:
            return {"measured": "seen", "unseen": "unseen"}.get(reason, "unknown")
    except Exception:
        pass
    return "unknown"


def write_mode(boundary, risk, competence, contradiction, *, competence_event, self_view_event=None) -> WriteResult:
    try:
        observed_novelty = novelty(competence)
        mode, reason = cold_mode(risk, observed_novelty, contradiction)
        data = dict(mode=mode, choice_reason=reason, router_kind="cold_rule", risk=risk,
                    novelty=observed_novelty, competence_event=competence_event)
        if self_view_event is not None:
            try:
                prior = boundary.record.events(task=boundary.task, run=boundary.run)
                if any(event.event_id == self_view_event and event.kind == "self_view" and
                       event.data.get("session_id") == boundary.session_id for event in prior):
                    data["self_view_event"] = self_view_event
            except Exception:
                pass  # Unknown linkage is omitted; it cannot block or change the mode.
        return boundary.write("mode_selected", data)
    except Exception:
        return WriteResult("missing", missing=("internal_error",))


def write_confidence(boundary, outcome, phase, family, candidate, table) -> WriteResult:
    try:
        return boundary.write("confidence_assessed", confidence(outcome, phase, family, candidate, table))
    except Exception:
        return WriteResult("missing", missing=("internal_error",))
