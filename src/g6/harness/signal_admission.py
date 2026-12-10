# SPDX-License-Identifier: Apache-2.0
"""Read host-selected calibration artifacts; no task/model field can supply trust.

Expected identities must come from frozen host configuration. A self-consistent artifact alone grants nothing.
Legacy lists remain decodable, but without the versioned provenance envelope remain notes (reason=version).
Unwired in 0.4.0: no frozen Expected configuration exists; inventing one would manufacture calibration evidence.
"""
from __future__ import annotations

from g6.core import fs_probe as _fs_probe

import math
from dataclasses import dataclass, replace
from pathlib import Path

from g6.core.cloud_consent import sha256
from g6.core.decoder_limits import json_value
from g6.core.storage import contained, plain_file
from g6.harness.workflow import typed_schema, typed_writer
from g6.harness.workflow_boundary import EventBoundary

MAX_ARTIFACT_BYTES = 1024 * 1024
_ZERO = sha256(b"")
_SIGNALS = frozenset("symptom_positive symptom_negative variant sibling kept auto_template uncertainty novelty overclaim "
                     "critical_risk tool_monitor drift mode_policy".split())


@dataclass(frozen=True)
class Expected:
    signal: str
    class_id: str
    candidate_sha256: str
    family: str
    policy_sha256: str
    dataset_sha256: str


@dataclass(frozen=True)
class Admission:
    admitted: bool
    reason: str
    signal: str = "variant"
    class_id: str = _ZERO
    candidate_sha256: str = _ZERO
    family: str = "unknown"
    policy_sha256: str = _ZERO
    dataset_sha256: str = _ZERO
    calibration_sha256: str = _ZERO
    n_correct: int = 0
    false_declines: int = 0
    n_defective: int | None = None
    false_supports: int | None = None
    observed_rate: float | None = None
    wilson_upper: float | None = None


def _wilson_upper(false_alarms: int, n: int) -> float:
    """Upper endpoint of the two-sided Wilson95 interval (z = Phi^-1(.975))."""
    if n == 0:
        return 1.0
    z = 1.959963984540054
    p = false_alarms / n
    return min(1.0, (p + z*z/(2*n) + z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))) / (1 + z*z/n))


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _constant(value):
    raise ValueError("nonfinite constant")


def _valid_expected(expected) -> bool:
    return (type(expected) is Expected and type(expected.signal) is str and expected.signal in _SIGNALS
            and type(expected.family) is str and expected.family in {"codex", "claude"}
            and all(typed_schema.accepts("H", getattr(expected, k))
                    for k in ("class_id", "candidate_sha256", "policy_sha256", "dataset_sha256")))


def _admit(value, result: Admission, expected: Expected | None) -> Admission:
    if isinstance(value, list):
        return replace(result, reason="version")
    if (type(value) is not dict or type(value.get("version")) is not int or value["version"] != 1):
        return replace(result, reason="version")
    if not _valid_expected(expected):
        return result
    rows = value.get("classes")
    if type(rows) is not list or not 1 <= len(rows) <= 50 or any(type(row) is not dict for row in rows):
        return result
    matches = [r for r in rows if r.get("class_id") == expected.class_id]
    if len(matches) != 1:
        return result
    row = matches[0]
    if any(row.get(key) != getattr(expected, key) for key in Expected.__dataclass_fields__):
        return result
    n, k = row.get("n_correct"), row.get("false_declines")
    if not typed_schema.accepts("U", n) or not typed_schema.accepts("U", k) or k > n:
        return result
    result = replace(result, n_correct=n, false_declines=k)
    if n == 0:
        return replace(result, reason="low_sample")
    rate, upper = k/n, _wilson_upper(k, n)
    result = replace(result, observed_rate=rate, wilson_upper=upper)
    # Stored numbers are a check on the artifact, never the values used in a decision.
    for key, calculated in (("observed_rate", rate), ("wilson_upper", upper)):
        number = row.get(key)
        if (not (typed_schema.accepts("P", number) or type(number) is int and number in (0, 1))
                or not math.isclose(number, calculated, rel_tol=0, abs_tol=1e-12)):
            return result
    if rate > .05 or upper > .10:
        return replace(result, reason="bound")
    if expected.signal == "symptom_positive" or "n_defective" in row or "false_supports" in row:
        nd, fs = row.get("n_defective"), row.get("false_supports")
        if nd is None and fs is None:
            return replace(result, reason="low_sample")
        if not typed_schema.accepts("U", nd) or not typed_schema.accepts("U", fs) or fs > nd:
            return result
        result = replace(result, n_defective=nd, false_supports=fs)
        if nd == 0:
            return replace(result, reason="low_sample")
        if fs/nd > .05 or _wilson_upper(fs, nd) > .10:
            return replace(result, reason="bound")
    return replace(result, admitted=True, reason="pass")


def load(path, *, expected: Expected | None = None) -> Admission:
    """Read only the host's supplied local artifact, bounded and guarded; missing never admits.

    No expected binding means a readable but untrusted result. Rejected results carry the independently expected
    identities, not untrusted strings from a damaged artifact. calibration_sha256 hashes the exact enclosing bytes
    only when the file was read whole; otherwise it keeps the SHA256(empty) sentinel.
    """
    result = Admission(False, "provenance")
    if expected is not None and not _valid_expected(expected):
        return result
    if _valid_expected(expected):
        result = replace(result, **{k: getattr(expected, k) for k in Expected.__dataclass_fields__})
    try:
        target = Path(path).absolute()
        # Reject network/device names and linked ancestors before any existence probe or open.
        target = contained(Path(target.anchor), target, refuse_links=True)
        if not _fs_probe.exists(target):
            return replace(result, reason="missing")
        plain_file(target)
        with target.open("rb") as stream:
            encoded = stream.read(MAX_ARTIFACT_BYTES + 1)
        if len(encoded) > MAX_ARTIFACT_BYTES:
            return result
        result = replace(result, calibration_sha256=sha256(encoded))
        value = json_value(encoded, object_pairs_hook=_pairs, parse_constant=_constant)
        return _admit(value, result, expected)
    except FileNotFoundError:
        return replace(result, reason="missing")
    except (OSError, ValueError, TypeError, RecursionError, MemoryError, OverflowError):
        return result


def record(boundary: EventBoundary, admission: Admission, *, artifact_sha256: str) -> typed_writer.WriteResult:
    """Write a digest-only signal_calibration for a patch-bound, consistent Admission."""
    if not typed_schema.accepts("H", artifact_sha256):
        return typed_writer.WriteResult("missing", missing=("envelope_invalid",))
    if type(admission) is not Admission or admission.admitted is not (admission.reason == "pass"):
        return typed_writer.WriteResult("missing", missing=("field_type",))
    data = {k: v for k, v in vars(admission).items() if v is not None}
    data.update(bound_rate=.05, bound_upper=.10)
    return typed_writer.append_typed(boundary.record, boundary.task, boundary.run, "signal_calibration",
        session_id=boundary.session_id, phase=boundary.phase, invocation_id=boundary.invocation_id,
        artifact_sha256=artifact_sha256, data=data)
