# SPDX-License-Identifier: Apache-2.0
"""D013 oracle authority for G6-computed investigator results (Python internal input only).

This consumes the shared ProbeResult interface without importing the investigator. It
does not execute probes, infer scope from a target name, or
reuse completion_loop.reviewer_cases: that remains the K loop's parent rule. For each admitted result it tries to
match the receipts: it asks G6's receipt store only when both run digests are supplied, and an absent digest is
no match without a store call. Only an accusation depends on the answer (the receipt Limit below).
The caller must supply results from G6's confined runner for this final patch.
Classes are the probe kinds symptom, variant, sibling and kept. Every finding and every lift needs admission.

Limit: the lift of the authorship abstention still rests on a kind the model wrote; how often a
lifted patch is wrong is not measured here, and the review wiring places the lift under class admission.
Limit: the lift of `checks_written_with_patch` rests on a probe the investigating model wrote and
labelled `symptom`. G6 checks that it failed at the base commit, passes on the patch and quotes the task word for
word, not that it tests the requirement; how often it supports a wrong patch is not measured.
Limit: a probe that passed at the base commit and could not run to a result on the patch is a note and does not lower the outcome.
Limit: an admitted class accuses (`defect_detected`) only when `g6.workforce.receipt_store.check` matches both
receipts against the digests G6's own base and patch runs began on (`Investigation.base_digest` and
`Investigation.patch_digest`). The Stop review takes these digests from G6's executor's `source_before`. When they are absent the
probe never accuses: it stays a question (`insufficient_evidence`). Any error while checking counts as no match.
`investigation` is internal wiring input and is never a tool argument.
"""
from __future__ import annotations

import math
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from g6.core.decoder_limits import decode

DEFAULT_CLASSES = Path(__file__).with_name("data") / "authority_classes.json"
FIXED = "investigator_reproduced_and_fixed"
INCOMPLETE = "investigator_symptom_not_fixed"
RULE_FAILED = "investigator_rule_not_fixed"
REGRESSION = "investigator_kept_regressed"
DEFECT_CODES = frozenset({INCOMPLETE, RULE_FAILED, REGRESSION})
RunResult = Literal["passed", "failed", "error", "not_run"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, revalidate_instances="always")


class Probe(_Strict):
    """The binding shared Probe schema; no requirement or scope field is added to it."""
    id: str = Field(pattern=r"^[a-z0-9_-]{1,64}$")
    kind: Literal["symptom", "variant", "sibling", "kept"]
    path: str
    quotes: list[str]
    target: str
    rationale: str = Field(max_length=400)

    @field_validator("path")
    @classmethod
    def test_path(cls, value: str) -> str:
        parts = value.split("/")
        if (not value or "\\" in value or ":" in value or any(ord(c) < 32 for c in value)
                or any(p in {"", ".", ".."} for p in parts)
                or not PurePosixPath(value).name.startswith("test_") or not value.endswith(".py")):
            raise ValueError("probe path must be a relative test_*.py path inside the scratch tree")
        return value

    @model_validator(mode="after")
    def rule_quotes(self):
        if self.kind == "kept":
            if self.quotes:
                raise ValueError("kept probes have no rule quotes")
        elif not self.quotes or any(not q.strip() for q in self.quotes):
            raise ValueError("symptom, variant and sibling probes require non-empty rule quotes")
        return self


class Receipts(_Strict):
    base: str | None
    patch: str | None


class ProbeResult(_Strict):
    """G6's computed result, never a model's claimed execution result."""
    probe: Probe
    quotes_verified: bool
    base: RunResult
    patch: RunResult
    receipts: Receipts
    written_by: Literal["investigator"]
    round: int = Field(ge=0)


class Calibration(_Strict):
    """One development calibration record; the saved bound is descriptive only."""
    class_: Literal["symptom", "variant", "sibling", "kept"] = Field(alias="class")
    false_alarms: int = Field(ge=0, le=2**63 - 1)
    n: int = Field(gt=0, le=2**63 - 1)
    wilson_95_upper: float = Field(ge=0, le=1, allow_inf_nan=False)
    calibration_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    date: str

    @field_validator("date")
    @classmethod
    def iso_date(cls, value: str) -> str:
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError("calibration date must be YYYY-MM-DD")
        return value


def wilson_upper(false_alarms: int, n: int) -> float:
    """Upper endpoint of the two-sided Wilson 95% interval, with z = Phi^-1(.975)."""
    z = 1.959963984540054
    p = false_alarms / n
    return ((p + z * z / (2 * n) + z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)))
            / (1 + z * z / n))


def parse_classes(raw: object) -> dict[str, dict]:
    """Refuse the entire admissions file on malformed, duplicate or unsafe entries."""
    if not isinstance(raw, list):
        raise ValueError("authority classes must be a list of calibration records")
    admitted = {}
    for value in raw:
        entry = Calibration.model_validate(value)
        if entry.class_ in admitted:
            raise ValueError("duplicate authority class")
        if entry.false_alarms > entry.n or entry.false_alarms / entry.n > 0.05:
            raise ValueError("authority class false-alarm point estimate exceeds 0.05")
        upper = wilson_upper(entry.false_alarms, entry.n)
        if upper > 0.10:
            raise ValueError("authority class recomputed Wilson 95% upper bound exceeds 0.10")
        admitted[entry.class_] = {**entry.model_dump(by_alias=True), "wilson_95_upper": upper}
    return admitted


def _unique_members(pairs: list[tuple[str, object]]) -> dict:
    """A JSON object whose members are all distinct; a repeated name refuses the whole admissions file."""
    names = [name for name, _ in pairs]
    if len(set(names)) != len(names):
        raise ValueError("duplicate member in the authority classes file")
    return dict(pairs)


def load_classes(path: str | Path | None = None) -> dict[str, dict]:
    """Load only local admission data; unreadable or invalid data never increases authority."""
    return parse_classes(decode((Path(path) if path is not None else DEFAULT_CLASSES).read_text(encoding="utf-8"),
                                object_pairs_hook=_unique_members))


def match_receipts(receipts: object, base_digest: str | None, patch_digest: str | None) -> bool:
    """Whether G6's receipt store matches the base receipt against ``base_digest`` and the patch receipt against
    ``patch_digest``, the digests G6's own base and patch runs began on. Absent facts or any error is no match; an
    execution-control signal still reaches the review's door."""
    from g6.core import component_process

    try:
        from g6.workforce import receipt_store

        pairs = ((receipts["base"], base_digest), (receipts["patch"], patch_digest))
        return all(isinstance(receipt, str) and receipt and isinstance(digest, str) and digest
                   and receipt_store.check(receipt, artifact_digest=digest)[0] == receipt_store.MATCHED
                   for receipt, digest in pairs)
    except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
        raise
    except Exception:
        return False


def classify(result: dict | ProbeResult, *, requirement: str, admitted: bool = False,
             target_in_scope: bool | None = None, receipts_matched: bool = False) -> dict:
    """One table of observations; a kind selects its admitted class, never admission itself.

    base    patch   kind                     quotes verbatim  disposition
    failed  passed  symptom                  yes              positive if admitted, else note
    failed  passed  any other state                           note
    failed  failed  symptom/variant/sibling  yes              finding if admitted and receipts matched, else question
    failed  failed  symptom/variant/sibling  no               note
    failed  failed  kept                                     question
    passed  failed  variant/sibling          yes              finding if admitted and receipts matched, else question
    passed  failed  variant/sibling          no               question
    passed  failed  symptom                  either           question
    passed  failed  kept                     yes              finding if admitted, receipts matched and scope is False,
                                                              else question
    passed  failed  kept                     no               question
    passed  passed  any                                       note
    error/not_run on either side, missing/blank receipts, or schema refusal: note.

    target_in_scope is supplied by the trusted caller independently of the probe; unknown
    scope is a question, as is kept behaviour inside the rule even if kept is admitted.
    receipts_matched is the trusted caller's ``match_receipts`` reading of G6's receipt store; without it no
    reading accuses.
    """
    out = {"requirement": requirement, "disposition": "note", "code": "investigator_no_authority"}
    try:
        one = ProbeResult.model_validate(result)
    except ValidationError:
        return {**out, "detail": "invalid ProbeResult: no executed oracle authority"}
    out.update(probe=one.probe.model_dump(), base=one.base, patch=one.patch,
               receipts=one.receipts.model_dump(), round=one.round,
               detail=f"{one.probe.id}: base {one.base}; patch {one.patch}")
    if (one.base not in {"passed", "failed"}
            or one.patch not in {"passed", "failed"}
            or not all(r and r.strip() for r in (one.receipts.base, one.receipts.patch))):
        return {**out, "detail": out["detail"] + "; unverified quotes or unavailable executed oracle/receipts"}
    kind = one.probe.kind
    if (one.base == "failed" and one.patch == "passed" and kind == "symptom" and one.quotes_verified
            and admitted is True):
        return {**out, "disposition": "positive", "code": FIXED}
    if one.patch != "failed":
        return out if one.quotes_verified else {**out, "detail": out["detail"] +
            "; unverified quotes or unavailable executed oracle/receipts"}
    if one.base == "failed" and kind != "kept" and not one.quotes_verified:
        return {**out, "detail": out["detail"] + "; unverified quotes or unavailable executed oracle/receipts"}
    code = {"symptom": INCOMPLETE, "variant": RULE_FAILED, "sibling": RULE_FAILED, "kept": REGRESSION}[kind]
    finding = (admitted is True and receipts_matched is True and one.quotes_verified and
               ((kind in {"symptom", "variant", "sibling"} and (one.base == "failed" or kind != "symptom"))
                or (kind == "kept" and one.base == "passed" and target_in_scope is False)))
    if finding:
        return {**out, "disposition": "finding", "code": code}
    quoted = "; ".join(one.probe.quotes) or "none in this kept probe; confirm the issue's scope"
    return {**out, "disposition": "question", "code": "investigator_question",
            "check": one.probe.id, "intent": "preserve" if one.probe.kind == "kept" else "change",
            "result": "investigator_question",
            "question": f"{one.probe.id}: base {one.base}; patch {one.patch}; quoted rule: {quoted}. "
                        f"Which behaviour is intended for {requirement}?",
            "detail": out["detail"] + "; authority not admitted, receipts not matched to G6's own runs, or kept scope "
                                      "not established outside the rule",
            "competing_outcomes": {"base": one.base, "patch": one.patch, "quoted_rule": one.probe.quotes}}


class Binding(_Strict):
    requirement_id: str
    # Invalid/unverified records remain notes rather than making a defect accusation.
    result: dict
    target_in_scope: bool | None = None


class Investigation(_Strict):
    """Internal wiring input: bind each shared result to one stated requirement.

    classes_path is a trusted Python-only fixture/calibration hook, never an agent field.
    base_digest and patch_digest are trusted Python-only wiring: the digests G6's own base and patch runs of the
    probes began on (each receipt's ``source_before``). The Stop review supplies them; absent, no reading accuses.
    Do not expose this object as a tool argument accepting claimed run results.
    """
    results: list[Binding]
    classes_path: Path | str | None = None
    base_digest: str | None = None
    patch_digest: str | None = None


def prepare(value: dict | Investigation, requirements: list[str]) -> list[dict]:
    investigation = Investigation.model_validate(value)
    if not investigation.results:
        return []
    classes = load_classes(investigation.classes_path)
    ids, found = set(), []
    for binding in investigation.results:
        if binding.requirement_id not in requirements:
            raise ValueError("investigator result must address a stated normative requirement")
        probe = binding.result.get("probe")
        probe_id = probe.get("id") if isinstance(probe, dict) else None
        if isinstance(probe_id, str):
            if probe_id in ids:
                raise ValueError("probe ids must be unique within an investigation")
            ids.add(probe_id)
        kind = probe.get("kind") if isinstance(probe, dict) else None
        admitted = isinstance(kind, str) and kind in classes
        matched = admitted and match_receipts(binding.result.get("receipts"), investigation.base_digest,
                                              investigation.patch_digest)
        found.append(classify(binding.result, requirement=binding.requirement_id, admitted=admitted,
                              target_in_scope=binding.target_in_scope, receipts_matched=matched))
    return found


