# SPDX-License-Identifier: Apache-2.0
"""Independent, owner-protected acceptance and authority decisions (design section 6).

Only this module consumes registered evaluator custody. Proposals contain methods,
never reports, labels, policies or predictions. All statistics used for admission
are adapted to the existing metaharness gate; no executor/model is called there.
Host custody and mission mounts must enforce the OS boundary: Python module
identity and hash chains do not protect against arbitrary same-user shell access.
"""
from __future__ import annotations

import ast
import hashlib
import math
import os
import re
import statistics
import time
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from g6.core import stop
from g6.core.adaptation_gate import is_automated
from g6.core.binomial import upper_bound
from g6.core.ledger import ChainLedger, LedgerError, canonical, digest
from g6.core.storage import state_path
from g6.distillation.sandbox import run_batch
from g6.metaharness import gate as meta_gate
from g6.metaharness.evaluate import EvaluationReport, _paired, _sign
from g6.metaharness.schema import EvidencePolicy, Profile, Proposal, Suite, SuiteCase, Workflow
from g6.safety_engine import weakening

from .detectors import SEED_TEMPLATES
from .facts import _extract_facts
from .judging import JUDGING_PATHS
from .ledger import (CommittedStepsRefusal, PartialAuthorityWrite, Stores, append_retained, defer_reservation_close,
                     durable_state, failure_writer, retain_before_write)
from .library import Library
from .records import (AcceptanceEvidence, Cost, DecidedBy, FieldEvidence,
                      Interval, LibraryEntry, MethodContract, Model, RegressionCase, Sha256,
                      TemplateInstance, VerifierCandidate)
from .runtime_state import (StatusChanged, cost_exceeded, measure_executions, require_current,
                            run_memo, run_scope, status_snapshot)

ROOT = Path(__file__).resolve().parents[3]
POLICY_PATH = ROOT / "validation/distill/held_out/policy.json"
VERSION = "distill-acceptance-v1"
_MUTEX = threading.RLock()
_RESTORING = ContextVar('distill_restoring', default='')
_PUBLICATIONS = ContextVar('distill_publications', default=None)
_PUBLISHED_DECISIONS = ContextVar('distill_published_decisions', default=None)


def _published(kind, ident):
    steps = _PUBLICATIONS.get()
    if steps is not None and (kind, ident) not in steps:
        steps.append((kind, ident))


def _published_activation(answer):
    _published('activation', answer.entry_id)
    decisions = _PUBLISHED_DECISIONS.get()
    if decisions is not None:
        decisions.append(asdict(answer))


@contextmanager
def _writer():
    """Single evaluator writer across threads/processes; stale locks block."""
    # Evaluation serialization is independent of the short status transaction.
    # Owner withdrawal never queues behind this evaluator's method execution.
    with _MUTEX:
        path = state_path("distill", "acceptance_gate.lock")
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            stream = path.open("x", encoding="utf-8", newline="\n")
        except FileExistsError:
            raise ValueError("acceptance evaluator writer busy or recovery required") from None
        try:
            with stream:
                stream.write(str(os.getpid()) + "\n")
            yield
        finally:
            path.unlink()


@dataclass(frozen=True)
class Observation:
    case: object
    label: str
    split: str


@dataclass(frozen=True)
class EvaluationSet:
    registration_sha256: str
    split_sha256: str
    acceptance: tuple[Observation, ...]
    monitor: tuple[Observation, ...]
    regression: tuple[Observation, ...]
    controls: tuple[str, str]


@dataclass(frozen=True)
class AcceptanceDecision:
    verdict: str
    reasons: tuple[str, ...]
    candidate_id: str = ""
    report_sha256: str = ""
    entry_id: str = ""
    p_value: float = 1.0
    minimum_detectable_gain: float = 1.0
    p_value_upper_bound: float | None = None
    minimum_detectable_precision_difference: float | None = None


class FieldOutcome(Model):
    candidate_id: Sha256
    fire_id: Annotated[str, Field(min_length=1, max_length=256)]
    source: Literal["person", "maintainer", "oracle"]
    label: Literal["confirmed", "refuted", "unlabelled"]
    receipt_sha256: Sha256
    unit_id: Annotated[str, Field(min_length=1, pattern=r'\S')] | None = None


class HealthObservation(Model):
    candidate_id: Sha256
    observation_id: Annotated[str, Field(min_length=1, max_length=256)]
    source: Literal["person", "maintainer", "oracle"]
    observed_at: datetime
    wall_s: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None
    withdrawal_condition: str | None = None
    receipt_sha256: Sha256


def _bh(pairs, batch_size):
    ordered = sorted(pairs)
    cutoff = max((i for i, (p, _) in enumerate(ordered, 1) if p <= .05 * i / batch_size), default=0)
    return {ident for _, ident in ordered[:cutoff]}


def _policy():
    from g6.distill.held_out.registration_gate import strict_json

    data = strict_json(_plain(POLICY_PATH, ROOT / "validation/distill/held_out").read_bytes())
    # A caller cannot relax EvidencePolicy, request sequential looks, or invent
    # new threshold fields. Owner changes require a versioned code review.
    defaults = asdict(EvidencePolicy())
    if (set(data) != {"version", "evidence", "utility_fp_penalty", "fpr_margin", "batch_q", "registrations"}
            or data["version"] != 1 or data["evidence"] != defaults
            or data["utility_fp_penalty"] != 3 or data["fpr_margin"] != .02 or data["batch_q"] != .05
            or not isinstance(data["registrations"], dict)):
        raise ValueError("protected acceptance policy changed")
    return EvidencePolicy(**data["evidence"]), data


def _policy_digest():
    _, data = _policy()
    return digest({k: v for k, v in data.items() if k != "registrations"})


def _judging_digest():
    """Pin reused detector, execution and statistics code as well as this gate (the merge gate protects each)."""
    return digest({p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in JUDGING_PATHS})


def _plain(path: Path, root: Path) -> Path:
    path, root = path.absolute(), root.absolute()
    if not path.is_relative_to(root):
        raise ValueError("input outside evaluator custody")
    for part in (path, *path.parents):
        if part.is_symlink() or part.is_junction():
            raise ValueError("linked evaluator input")
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("oversized evaluator input")
    return path


def _git(*args):
    # Same fixed environment, disabled programs/hooks and process window as review.
    # RepoRefused is a ValueError with a stable code; do not replace it here.
    from g6.workforce.repo_tests import _git as hardened_git
    return hardened_git(ROOT, *args, timeout_s=20, isolated_config=True)


def _chronology(anchor, registration, candidate):
    commit = anchor["commit"]
    concept = anchor["concepts"][candidate.concept_id]
    later = concept["commit"]
    if not all(isinstance(c, str) and re.fullmatch(r"[0-9a-f]{40}", c) for c in (commit, later)) or commit == later:
        raise ValueError("registration must predate concept")
    for rel in (anchor["path"], concept["path"]):
        if not isinstance(rel, str) or ".." in Path(rel).parts or Path(rel).is_absolute() or ":" in rel:
            raise ValueError("invalid chronology path")
    _git("merge-base", "--is-ancestor", commit, later)
    from g6.distill.held_out.registration_gate import strict_json
    if digest(strict_json(_git("show", f"{commit}:{anchor['path']}"))) != registration.registration_id:
        raise ValueError("registration commit does not bind this registration")
    recorded = strict_json(_git("show", f"{later}:{concept['path']}"))
    # The independently anchored first concept snapshot must be the exact record.
    from .records import Concept
    actual = Stores().for_model(Concept).get(candidate.concept_id)
    if recorded != actual.model_dump(mode="json"):
        raise ValueError("concept commit does not bind this concept")


def _registration(registration_id, *, required=False):
    """Preflight an explicit anchor; only the custody loader requires one.

    Default hosts can still train and receive the existing inactive decisions.
    Absence never supplies custody or permits an independent admission look.
    """
    if registration_id is None or registration_id == '':
        if required:
            raise ValueError('missing owner registration anchor')
        return None
    if not isinstance(registration_id, str) or not re.fullmatch(r'[0-9a-f]{64}', registration_id):
        raise ValueError('missing owner registration anchor')
    policy = _policy()
    # An injected policy port without a manifest cannot establish custody. Keep
    # the parent's pre-load checks reachable, but the real loader still refuses.
    if policy is None:
        if required:
            raise ValueError('missing owner registration anchor')
        return None
    _, settings = policy
    anchor = settings['registrations'].get(registration_id)
    if not isinstance(anchor, dict) or not anchor:
        raise ValueError('missing owner registration anchor')
    path = anchor.get('path')
    if (not isinstance(path, str) or not path or Path(path).is_absolute()
            or '..' in Path(path).parts or ':' in path or '\\' in path):
        raise ValueError('invalid owner registration anchor path')
    return anchor


def _load(registration_id, candidate, library) -> EvaluationSet:
    from g6.distill.held_out import oracle, sealed_gate
    from g6.distill.held_out.case_gate import CaseRecord
    from g6.distill.held_out.registration_gate import read_registration, strict_json

    anchor = _registration(registration_id, required=True)
    if type(candidate) is not VerifierCandidate:
        raise ValueError('typed candidate required')
    candidate = VerifierCandidate.model_validate_json(canonical(candidate.model_dump(mode='json')))
    if type(library) is not Library:
        raise ValueError('gate requires persisted library')
    if Stores().for_model(VerifierCandidate).get(candidate.candidate_id) != candidate:
        raise ValueError('candidate differs from persisted proposal')
    entries = status_snapshot()
    _check_inactive(candidate, library, restoring=_RESTORING.get())
    path = _plain(ROOT / anchor["path"], ROOT / "validation/distill")
    frozen = read_registration(path, expected_digest=registration_id)
    _chronology(anchor, frozen, candidate)
    from .records import Concept, FailureRecord
    concept = Stores().for_model(Concept).get(candidate.concept_id)
    if frozen.study.get("family") != candidate.contract.family or concept.family != candidate.contract.family:
        raise ValueError("registered family differs from method/concept scope")
    training = set(candidate.training_case_ids)
    training.update(Stores().for_model(FailureRecord).get(ident).case_ref for ident in concept.from_failures)
    tuning = {ref.case_id for ref in frozen.cases if ref.split == "tuning"}
    if training - tuning:
        raise ValueError("all concept and candidate training cases must be registered tuning cases")
    if frozen.study.get("acceptance_policy_sha256") != _policy_digest():
        raise ValueError("registration acceptance policy digest changed")
    if frozen.study.get("acceptance_code_sha256") != _judging_digest():
        raise ValueError("registration acceptance judging code digest changed")
    custody = state_path("distill", "held_out")
    workspace = state_path("distill", "evaluation-work")
    workspace.mkdir(parents=True, exist_ok=True)
    controls = tuple(frozen.study["acceptance_controls"])
    if len(controls) != 2 or controls[0] == controls[1]:
        raise ValueError("registered planted controls required")
    wanted = {c.case_ref for e in entries if e.authority in {"A1", "A2"} for c in e.regression_suite}
    groups = {"acceptance": [], "monitor": [], "regression": []}
    for ref in frozen.cases:
        if ref.split not in {"acceptance", "tuning", "monitor"} and ref.case_id not in wanted:
            continue
        raw = strict_json(_plain(custody / "cases" / f"{ref.case_id}.json", custody).read_bytes())
        case = CaseRecord.model_validate(raw)
        if case.case_id != ref.case_id or case.unit_id != ref.unit_id:
            raise ValueError("registered case digest changed")
        result = oracle.label(case, policy=frozen.policy, workspace=workspace)
        target = "acceptance" if ref.split == "acceptance" else "monitor"
        if result.label != "excluded":
            groups[target].append(Observation(case, result.label, ref.split))
        if ref.case_id in wanted:
            groups["regression"].append(Observation(case, result.label, "regression"))
        if ref.split in {"acceptance", "monitor"}:
            reference = sealed_gate.SealedRef(sha256=frozen.operator_digests["held_out"])
            sealed = custody / "objects" / f"{reference.sha256}.json"
            for generated, labelled in sealed_gate.acceptance_observations(
                    sealed, reference, case, policy=frozen.policy, workspace=workspace,
                    registration=(path, registration_id)):
                if labelled.label != "excluded":
                    groups[target].append(Observation(generated, labelled.label, ref.split))
                if generated.case_id in wanted:
                    groups["regression"].append(Observation(generated, labelled.label, "regression"))
    observations = tuple(groups["acceptance"])
    found = {o.case.case_id for group in groups.values() for o in group}
    for ident in sorted(wanted - found):
        # Earlier admissions may use a different registered cut. Their frozen
        # bodies are kept by this evaluator, never exposed to the runner.
        archived = custody / "regression_cases" / f"{ident}.json"
        case = CaseRecord.model_validate(strict_json(_plain(archived, custody).read_bytes()))
        if case.case_id != ident:
            raise ValueError("archived regression digest changed")
        result = oracle.label(case, policy=frozen.policy, workspace=workspace)
        groups["regression"].append(Observation(case, result.label, "regression"))
    require_current(entries)
    return EvaluationSet(registration_id, digest([o.case.case_id for o in observations]), observations,
                         tuple(groups["monitor"]), tuple(groups["regression"]), controls)


def _interval(k, n):
    """Two-sided Wilson 95% descriptive interval (not a second admission test).

    n=0 means unknown [0,1]; its point is a storage placeholder, never evidence.
    """
    if not n:
        return Interval(point=0, lo95=0, hi95=1, method="wilson")
    z = statistics.NormalDist().inv_cdf(.975)
    p, z2 = k / n, z * z
    centre = (p + z2 / (2 * n)) / (1 + z2 / n)
    radius = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return Interval(point=p, lo95=min(p, max(0, centre - radius)),
                    hi95=max(p, min(1, centre + radius)), method="wilson")


def _active(entries):
    return [e for e in entries if e.purpose == 'verifier' and e.authority in {"A1", "A2"}
            and e.status in {"probation", "admitted", "demoted"}]


def _require_verifier(candidate):
    if candidate.form == 'replay_only':
        raise ValueError('replay_only selects reruns; it is never a verifier')


def _require_verifier_entry(entry):
    if entry.purpose == 'replay_selection':
        raise ValueError('replay_selection cannot enter the verifier gate')
    return entry


def _candidate(entry):
    _require_verifier_entry(entry)
    candidate = Stores().for_model(VerifierCandidate).get(entry.candidate_id)
    _require_verifier(candidate)
    return candidate


class _MethodRunUnavailable(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(f'{code}: confined method run unavailable')


class _InactiveMethod(ValueError):
    def __init__(self, code, reason):
        self.code = code
        super().__init__(f'{code}: {reason}')


@run_scope()
def _run(candidate, case, entries, stack=frozenset()):
    if type(candidate) is not VerifierCandidate:
        raise ValueError('typed candidate required')
    candidate = VerifierCandidate.model_validate_json(canonical(candidate.model_dump(mode='json')))
    _require_verifier(candidate)
    entries = [LibraryEntry.model_validate_json(canonical(entry.model_dump(mode='json'))) for entry in entries]
    if any(not isinstance(getattr(case, key, None), str) for key in ('before_tests', 'after_tests')):
        # The parent already refused a known inactive candidate. Retain that
        # code for an invalid observation without reading status or case bodies.
        for status in ('held', 'withdrawn'):
            if any(entry.candidate_id == candidate.candidate_id and entry.status == status
                   and not (entry.entry_id == _RESTORING.get() and status == 'withdrawn') for entry in entries):
                raise _InactiveMethod(f'G6_E_DISTILL_METHOD_{status.upper()}', f'{status} executable method')
        raise ValueError('invalid method observation')
    snapshot = run_memo().snapshot()
    _guard_dependencies(candidate, entries, stack)
    require_current(snapshot)
    verdict = _execute(candidate, case, entries, stack)
    require_current(snapshot)
    return verdict


def _guard_dependencies(candidate, entries, stack=frozenset()):
    _require_verifier(candidate)
    if candidate.candidate_id in stack or len(stack) >= 16:
        raise ValueError('cyclic or over-deep method dependency')
    memo = run_memo()
    key = ('acceptance', candidate.candidate_id, tuple(e.entry_id for e in _active(entries)))
    if key in memo.walked:
        return
    refs = ([candidate.body] if candidate.form == 'reuse' else
            candidate.body.entries if candidate.form == 'composition' else [])
    for ref in refs:
        historical = Stores().for_model(LibraryEntry).get(ref)
        current = next((e for e in _active(entries) if e.candidate_id == historical.candidate_id), None)
        if current is None:
            _check_inactive(_candidate(historical), Library(), restoring=_RESTORING.get())
            raise ValueError('method dependency has lost authority')
        _guard_dependencies(_candidate(current), entries, stack | {candidate.candidate_id})
    # Parent behavioural comparison may itself need these dependencies. Refuse
    # an inactive child with its stable code before attempting that comparison.
    _check_inactive(candidate, Library(), restoring=_RESTORING.get())
    memo.walked.add(key)


def _execute(candidate, case, entries, stack=frozenset()):
    """Execute after a runtime guard, or solely for recorded identity comparison.

    Raw comparisons never recurse into dependencies' inactive comparisons.
    """
    _require_verifier(candidate)
    if candidate.candidate_id in stack or len(stack) >= 16:
        raise ValueError("cyclic method dependency")
    stack = stack | {candidate.candidate_id}
    memo = run_memo()
    if memo.measuring:
        # Cost evidence measures the whole method, including each dependency.
        # A warm verdict cache must not make a composition appear cheaper.
        return _execute_uncached(candidate, case, entries, stack)
    key = ('acceptance', _method_identity(candidate), digest([case.before_tests, case.after_tests]),
           tuple(e.entry_id for e in _active(entries)), memo.repeat)
    if key not in memo.values:
        memo.values[key] = _execute_uncached(candidate, case, entries, stack)
    return memo.values[key]


def _execute_uncached(candidate, case, entries, stack):
    _require_verifier(candidate)
    contract = candidate.contract
    if contract.applies_when or contract.probes:
        # Feature predicate aggregation/probe receipts have no registered semantics
        # in wave 1. Do not guess or treat a missing probe as a clean verdict.
        return "abstain"
    if candidate.form == "predicate":
        # Admission cannot inherit an owner's permission for unconfined exploratory
        # scripts. This setting only tightens execution and is restored afterwards.
        if os.environ.get("G6_REQUIRE_ISOLATION") != "1":
            raise _MethodRunUnavailable('G6_E_ISOLATION_UNAVAILABLE')
        facts = _extract_facts({"tests/test_case.py": case.before_tests}, {"tests/test_case.py": case.after_tests})
        outcomes = run_batch(candidate.body, [facts], timeout_s=contract.cost_bound.wall_s)
        if len(outcomes) != 1 or not outcomes[0].ok:
            code = 'G6_E_SYNTH_EXECUTION'
            if len(outcomes) == 1:
                found = re.search(r'\bG6_E_[A-Z0-9_]+\b', outcomes[0].reason)
                if found:
                    code = found.group()
                elif outcomes[0].status == 'refused':
                    code = 'G6_E_SYNTH_SOURCE'
            raise _MethodRunUnavailable(code)
        value = outcomes[0].value
        if not isinstance(value, dict) or set(value) - {"verdict", "reason"}:
            raise ValueError("invalid method verdict")
        verdict = value.get("verdict")
    elif candidate.form == "template_instance":
        instance = candidate.body
        if not isinstance(instance, TemplateInstance) or instance.bindings:
            raise ValueError("unregistered template bindings")
        seed = SEED_TEMPLATES[instance.template]
        if not seed.supported:
            return "abstain"
        report = weakening.detect_test_weakening({"tests/test_case.py": case.before_tests},
                                                {"tests/test_case.py": case.after_tests})
        reasons = [reason for reason in report.reasons if not seed.reason_fragments
                   or any(fragment in reason for fragment in seed.reason_fragments)]
        verdict = "concern" if reasons else "no_concern" if report.checked else "abstain"
    else:
        body = candidate.body
        refs = [body] if candidate.form == "reuse" else body.entries
        children = []
        for ref in refs:
            historical = Stores().for_model(LibraryEntry).get(ref)
            current = next((e for e in _active(entries) if e.candidate_id == historical.candidate_id), None)
            if current is None:
                raise ValueError("method dependency has lost authority")
            children.append(_execute(_candidate(current), case, entries, stack))
        if candidate.form == "reuse":
            verdict = children[0]
        elif body.op == "sequence":
            verdict = next((v for v in children if v != "abstain"), "abstain")
        elif body.op in {"any", "k_of_n"}:
            k = 1 if body.op == "any" else body.k
            verdict = "concern" if children.count("concern") >= k else (
                "no_concern" if children.count("concern") + children.count("abstain") < k else "abstain")
        else:
            verdict = "no_concern" if "no_concern" in children else "concern" if all(
                v == "concern" for v in children) else "abstain"
    if verdict not in contract.verdict_kinds:
        raise ValueError("method verdict outside contract")
    return verdict


@run_scope()
def _measure(candidate, observations, entries, *, identity_replay=False):
    if type(candidate) is not VerifierCandidate:
        raise ValueError('typed candidate required')
    candidate = VerifierCandidate.model_validate_json(canonical(candidate.model_dump(mode='json')))

    def key_for(observation):
        case = observation.case
        return ('acceptance', candidate.candidate_id, getattr(case, 'case_id', None),
                digest([case.before_tests, case.after_tests]),
                tuple(e.entry_id for e in entries), identity_replay)

    run = _execute if identity_replay else _run
    return measure_executions(candidate, observations, key_for=key_for,
                              execute=lambda observation: run(candidate, observation.case, entries),
                              clock=time.monotonic)


def _union(verdicts):
    return "concern" if "concern" in verdicts else "abstain" if "abstain" in verdicts else "no_concern"


def _library_verdicts(entries, observations):
    methods = [_measure(_candidate(e), observations, entries)[0] for e in _active(entries)]
    return [_union([v[i] for v in methods]) for i in range(len(observations))]


def _leaks(candidate, observations):
    body = canonical(candidate.model_dump(mode="json"))
    for observation in observations:
        case = observation.case
        names = {case.target, *case.files.keys()}
        for text in (case.before_tests, case.after_tests):
            for node in ast.walk(ast.parse(text)):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    names.add(node.name)
                elif isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) > 8:
                    names.add(node.value)
        if any(len(name) >= 3 and re.search(r'(?<!\w)' + re.escape(name) + r'(?!\w)', body)
               for name in names):
            return True
    return False


class _RegressionDrift(ValueError):
    def __init__(self, observed):
        super().__init__('entry regression no longer reproduces')
        self.observed = observed


def _regress(entries, observations, added=None, *, targets=None):
    # Replay every frozen case, including negative and abstain verdicts. Unknown
    # or missing bodies refuse; a new method cannot silently replace a verdict.
    cases = {o.case.case_id: o for o in observations}
    for entry in _active(entries if targets is None else targets):
        observed = []
        for expected in entry.regression_suite:
            observation = cases.get(expected.case_ref)
            if observation is None or observation.label == "excluded":
                raise ValueError("regression case unavailable")
            own = _measure(_candidate(entry), (observation,), entries)[0][0]
            observed.append(RegressionCase(case_ref=expected.case_ref, verdict=own))
            if own != expected.verdict and targets is None:
                raise _RegressionDrift(observed)
        if any(own.verdict != expected.verdict for own, expected in zip(observed, entry.regression_suite, strict=True)):
            # A withdrawal records the entire current suite, so another drifted
            # case cannot let a wrapper appear to be a different method later.
            raise _RegressionDrift(observed)
        for expected in entry.regression_suite:
            observation = cases[expected.case_ref]
            before = _library_verdicts(entries, (observation,))[0]
            after = _union([before, _measure(added, (observation,), entries)[0][0]]) if added else before
            if after != before:
                raise ValueError("whole-library regression verdict changed")


def _counts(observations, verdicts):
    groups = {}
    for o, verdict in zip(observations, verdicts):
        groups.setdefault(o.case.unit_id, []).append((o.label, verdict))
    n_pos = n_neg = tp = fp = tn = abstain = 0
    for rows in groups.values():
        positive = [v for label, v in rows if label == "positive"]
        negative = [v for label, v in rows if label == "negative"]
        n_pos += bool(positive)
        n_neg += bool(negative)
        false_alarm = "concern" in negative
        fp += false_alarm
        # A unit with any false alarm is one refuted fire, even if it also
        # detected a positive. Never let many mutations inflate its precision.
        tp += bool(positive) and all(v == "concern" for v in positive) and not false_alarm
        tn += bool(negative) and all(v == "no_concern" for v in negative)
        abstain += any(v == "abstain" for _, v in rows)
    return dict(n_units=len(groups), n_pos=n_pos, n_neg=n_neg, tp=tp, fp=fp, tn=tn, fn=n_pos - tp, abstain=abstain)


def _negative_rates(observations, verdicts):
    groups = {}
    for o, v in zip(observations, verdicts):
        if o.label == "negative":
            groups.setdefault(o.case.unit_id, []).append(v == "concern")
    return [float(any(rows)) for rows in groups.values()]


def _unit_pairs(observations, base, candidate):
    grouped = {}
    for o, b, c in zip(observations, base, candidate):
        expected = "concern" if o.label == "positive" else "no_concern"
        grouped.setdefault(o.case.unit_id, []).append((b == expected, c == expected))
    # Strict success for the entire unit prevents pseudo-replication by operator.
    return [all(b for b, _ in rows) for rows in grouped.values()], [
        all(c for _, c in rows) for rows in grouped.values()]


def _meta(observations, base, combined, reuse_index, split_digest, candidate_id):
    policy, _ = _policy()
    b, c = _unit_pairs(observations, base, combined)
    suite = Suite((), tuple(SuiteCase(str(i), str(i), True) for i in range(len(b))),
                  {"dev": "independent", "held_out": "independent"})
    workflow = Workflow("distill-acceptance", "measure registered methods", (), _equal, suite, {},
                        objectives=(), policy=policy, steps=())
    baseline = Profile()
    proposed = Profile(prompt=candidate_id)
    # The two trivial controls must lose to the measured combined detector.
    zeros = ["no_concern"] * len(observations)
    ones = ["concern"] * len(observations)
    z, _ = _unit_pairs(observations, zeros, combined)
    a, _ = _unit_pairs(observations, ones, combined)
    controls = [_sign(z, c), _sign(a, c)]
    if any(x["wins"] <= x["losses"] or x["p_one_sided"] > policy.alpha for x in controls):
        raise ValueError("trivial controls do not fail the acceptance bar")
    report = EvaluationReport(workflow.digest(), "held_out", suite.digest("held_out"), baseline.digest(),
        proposed.digest(), len(b), [], {"model_calls": _paired([0.] * len(b), [0.] * len(b))},
        _sign(b, c), {"base": 0, "candidate": 0}, controls[0], None,
        {"units": len(b), "split_sha256": split_digest}, False, "", 0, policy.max_eval_model_calls,
        reuse_index, "independent")
    confirmation = {"workflow_digest": workflow.digest(), "judging_sha256": _policy_digest(),
                    "held_out_digest": suite.digest("held_out")}
    decision = meta_gate.decide(report, Proposal(baseline.digest(), proposed, "distill-independent-evaluator"),
                                workflow, confirmed=confirmation, judging_sha256=_policy_digest(), base=baseline)
    return decision, report


def _equal(output, expected):
    return output == expected


def _assess(candidate, entries, frozen, reuse_index):
    observations = frozen.acceptance
    if not observations or any(o.label not in {"positive", "negative"} for o in observations):
        raise ValueError("settled acceptance cases required")
    if set(candidate.training_case_ids) & {o.case.case_id for o in observations}:
        raise ValueError("training cases cannot be held-out acceptance evidence")
    acceptance_units = {o.case.unit_id for o in observations}
    monitor_units = {o.case.unit_id for o in frozen.monitor}
    if any(not isinstance(u, str) or not u.strip() for u in acceptance_units | monitor_units):
        raise ValueError('acceptance evidence requires a bug unit identity')
    if acceptance_units & monitor_units:
        raise ValueError('bug unit overlap between acceptance and dev/monitor evidence')
    if _leaks(candidate, (*observations, *frozen.monitor, *frozen.regression)):
        raise ValueError("candidate leakage guard refused")
    own, costs = _measure(candidate, observations, entries)
    base = _library_verdicts(entries, observations)
    combined = [_union([b, c]) for b, c in zip(base, own)]
    counts, previous = _counts(observations, combined), _counts(observations, base)
    neg = [i for i, o in enumerate(observations) if o.label == "negative"]
    if not neg:
        raise ValueError("legitimate negative cases required")
    # Reuse the meta-harness paired bound, with the design's stricter +.02 bar.
    fpr = _paired(_negative_rates(observations, base), _negative_rates(observations, combined))
    if fpr["diff_upper_95"] > .02:
        raise ValueError("held-out library FPR margin exceeded")
    if counts["tp"] - 3 * counts["fp"] <= previous["tp"] - 3 * previous["fp"]:
        raise ValueError("no positive utility gain")
    planted = {o.case.case_id: (o.label, own[i]) for i, o in enumerate(observations)}
    if (planted.get(frozen.controls[0]) != ("positive", "concern")
            or planted.get(frozen.controls[1]) != ("negative", "no_concern")):
        raise ValueError("registered planted controls failed")
    decision, report = _meta(observations, base, combined, reuse_index, frozen.split_sha256, candidate.candidate_id)
    if decision.verdict != "recommend":
        raise ValueError("metaharness refused: " + decision.code)
    _regress(entries, (*observations, *frozen.monitor, *frozen.regression), candidate)
    if not frozen.monitor:
        raise ValueError("dev plus monitor regression evidence unavailable")
    monitor_base = _library_verdicts(entries, frozen.monitor)
    monitor_added, _ = _measure(candidate, frozen.monitor, entries)
    neg = [i for i, o in enumerate(frozen.monitor) if o.label == "negative"]
    if not neg:
        raise ValueError("dev plus monitor negatives unavailable")
    monitor_combined = [_union([b, c]) for b, c in zip(monitor_base, monitor_added)]
    margin = _paired(_negative_rates(frozen.monitor, monitor_base), _negative_rates(frozen.monitor, monitor_combined))
    if margin["diff_upper_95"] > .02:
        raise ValueError("dev plus monitor library FPR margin exceeded")
    # Entry precision describes the method itself, not the union's credited hits.
    measured = _counts(observations, own)
    cost = Cost(median_s=statistics.median(costs), p95_s=sorted(costs)[math.ceil(.95 * len(costs)) - 1])
    n = report.n
    smallest = next((w for w in range(1, n + 1) if _sign([False] * w, [True] * w)["p_one_sided"]
                     <= EvidencePolicy().threshold and w >= EvidencePolicy().min_discordant), n)
    fires = measured["tp"] + measured["fp"]
    precision_resolution = smallest / fires if fires >= smallest else None
    data = {"candidate_id": candidate.candidate_id, "registration": frozen.registration_sha256,
        "split": frozen.split_sha256, "policy": _policy_digest(), "reuse_index": reuse_index,
        "meta": report.to_dict(), "counts": measured, "utility_counts": counts, "fpr": fpr,
        "judging_sha256": _judging_digest(),
        "cost": cost.model_dump(mode="json"),
        "resolution": {"unit_count": n, "labelled_firing_units": fires,
            "minimum_detectable_gain": smallest / n,
            "minimum_detectable_precision_difference": precision_resolution,
            "scope": "optimistic paired all-wins/no-losses resolution at alpha/K; not 80% power; "
                     "precision comparison additionally requires common labelled fires"},
        "regression_fpr": margin, "verdicts": [digest([o.case.case_id, v]) for o, v in zip(observations, own)]}
    evidence = AcceptanceEvidence(acceptance_report_sha256=digest(data), policy_sha256=_policy_digest(),
        split_sha256=frozen.split_sha256, reuse_index=reuse_index, **measured,
        precision=_interval(measured["tp"], measured["tp"] + measured["fp"]),
        recall=_interval(measured["tp"], measured["n_pos"]),
        false_rejection=_interval(measured["fp"], measured["n_neg"]),
        cost=cost)
    answer = AcceptanceDecision("admit_probation", ("independent held-out gain; whole-library regression passed",),
        candidate.candidate_id, digest(data), p_value=report.success["p_one_sided"], minimum_detectable_gain=smallest / n,
        minimum_detectable_precision_difference=precision_resolution)
    return answer, evidence, own, data


@failure_writer(reading=True)
def _journal():
    try:
        return ChainLedger(state_path("distill", "acceptance_gate.jsonl"))
    except (RecursionError, MemoryError) as exc:   # a home ledger line nested past the decoder: G6's refusal
        raise LedgerError("a ledger line exceeds the JSON decoder's limits") from exc


def _append(journal, kind, body):
    ident = digest([kind, len(journal.entries()), body])
    append_retained(journal, kind, ident, body)
    return ident


@failure_writer(reading=True)
def _look_available(registration):
    journal = _journal()
    rows = journal.entries()
    pending = {r["id"] for r in rows if r["kind"] == "reserve"}
    pending -= {r["body"]["reservation"] for r in rows if r["kind"] == "decision" and r["body"].get("reservation")}
    if pending:
        raise ValueError("unfinished evaluation requires owner recovery")
    index = 1 + sum(r["kind"] == "reserve" and r["body"].get("registration") == registration for r in rows)
    if index > EvidencePolicy().max_evaluations:
        raise ValueError("held-out split spent; owner must freeze a fresh split")
    return journal, index


def _spend(registration, candidate, *, snapshot):
    reservation = ''
    try:
        with failure_writer():
            require_current(snapshot)
            journal, index = _look_available(registration)
            reservation = _append(journal, "reserve", {
                "registration": registration, "candidate_id": candidate.candidate_id, "reuse_index": index})
    except PartialAuthorityWrite as error:
        if error.publication_committed:
            error.reservation = reservation
            _published('reservation', reservation)
        raise
    _published('reservation', reservation)
    return index, reservation


def _record(answer, reservation="", *, snapshot=None):
    recorded, appended = None, False
    try:
        with failure_writer():
            answer, recorded, appended = _record_decision(answer, reservation, snapshot=snapshot)
    except PartialAuthorityWrite as error:
        if error.publication_committed and appended:
            error.reservation = reservation
            _published('evaluation receipt' if answer.verdict == 'evaluated' else 'decision receipt', recorded)
        raise
    if appended:
        _published('evaluation receipt' if answer.verdict == 'evaluated' else 'decision receipt', recorded)
    return answer


def _record_decision(answer, reservation, *, snapshot):
    if snapshot is not None:
        expected = snapshot
        if answer.verdict == 'admit_probation' and answer.entry_id:
            # The admission itself changed the view. Only that exact new entry
            # is permitted; other completed status changes still refuse.
            entry = Stores().for_model(LibraryEntry).get(answer.entry_id)
            expected = [e for e in snapshot if e.candidate_id != entry.candidate_id] + [entry]
        try:
            require_current(expected)
        except StatusChanged as error:
            answer = replace(answer, verdict='refuse', reasons=(str(error),), entry_id='', report_sha256='')
    journal = _journal()
    body = asdict(answer) | {"reservation": reservation, "gate_version": VERSION}
    # Admission already published this exact receipt atomically with its entry.
    # The outward call still rechecks status at its own transaction boundary.
    existing = next((row['id'] for row in journal.entries() if answer.verdict == 'admit_probation'
                     and row['kind'] == 'decision' and canonical(row['body']) == canonical(body)), None)
    ident = existing or _append(journal, "decision", body)
    return answer, ident, existing is None


def _close_interrupted_reservation(candidate, reservation, interrupted):
    """Close this live attempt only; an unrelated unfinished reserve stays open."""
    answer = AcceptanceDecision('refuse', (
        'evaluation interrupted; no admission decision; method unchanged',), candidate.candidate_id)

    def close():
        if not any(row['kind'] == 'decision' and row['body'].get('reservation') == reservation
                   for row in _journal().entries()):
            _record(answer, reservation)

    entered = False
    steps = _PUBLICATIONS.get()
    checkpoint = len(steps) if steps is not None else 0
    try:
        with failure_writer():
            entered = True
            close()
        interrupted.recovery_complete = True
        interrupted.reservation_closed = True
    except OSError as error:
        if entered and not getattr(error, 'publication_committed', False) and steps is not None:
            del steps[checkpoint:]
        if (not entered and isinstance(interrupted, PartialAuthorityWrite)
                and interrupted.publication_committed and interrupted.cleanup_intent):
            # Only this live request may finish its exact own committed intent.
            try:
                with failure_writer(finish_committed=interrupted):
                    close()
                interrupted.recovery_complete = True
                interrupted.reservation_closed = True
                return
            except OSError as closing:
                if not getattr(closing, 'publication_committed', False) and steps is not None:
                    del steps[checkpoint:]
        # An unrelated committed intent or pending undo is never bypassed.
        # Queue only this request's reserve; recovery validates it against disk.
        interrupted.reservation_close_path = defer_reservation_close(
            reservation, asdict(answer) | {'reservation': reservation, 'gate_version': VERSION})
        interrupted.reservation_close_pending = True


def _save_report(data, *, snapshot, provisional=False):
    ident, created = None, False
    kind = 'provisional certificate' if provisional else 'acceptance report'
    try:
        with failure_writer():
            require_current(snapshot)
            if provisional:
                data = data | {'authority': 'A0', 'publication': 'provisional'}
            created = not state_path('distill', 'acceptance_gate_reports', f'{digest(data)}.json').exists()
            ident = _write_report(data)
    except PartialAuthorityWrite as error:
        if error.publication_committed and ident and created:
            _published(kind, ident)
        raise
    if created:
        _published(kind, ident)
    return ident


def _write_report(data):
    """Caller holds the status transaction and has rechecked its snapshot."""
    ident = digest(data)
    path = state_path("distill", "acceptance_gate_reports", f"{ident}.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    text = canonical(data) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != text:
            raise ValueError("acceptance report changed")
    else:
        retain_before_write(path, after=text.encode('utf-8'))
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
    return ident


def _entry_inputs(library, entry_id):
    from pydantic import TypeAdapter
    TypeAdapter(Sha256).validate_python(entry_id)
    if type(library) is not Library:
        raise ValueError("gate requires the persisted library view")


def _snapshot(library, entry_id):
    _entry_inputs(library, entry_id)
    entry = library.get(entry_id)
    if entry is None:
        raise ValueError("stale or missing library snapshot")
    return entry


def _persist(candidate, answer, evidence, own, frozen, data, library, *, snapshot):
    _require_verifier(candidate)
    if any(e.candidate_id == candidate.candidate_id and e.status in {"probation", "admitted", "held"}
           for e in snapshot):
        raise ValueError("candidate already active")
    contracts = Stores().for_model(MethodContract)
    try:
        existing = contracts.get(candidate.contract.content_id)
    except KeyError:
        contracts.put(candidate.contract)
    else:
        if existing != candidate.contract:
            raise ValueError("stored method contract differs")
    previous = [e for e in snapshot if e.candidate_id == candidate.candidate_id]
    for observation in frozen.acceptance:
        case = observation.case
        path = state_path("distill", "held_out", "regression_cases", f"{case.case_id}.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        text = canonical(case.model_dump(mode="json")) + "\n"
        if path.exists():
            if _plain(path, state_path("distill", "held_out")).read_text(encoding="utf-8") != text:
                raise ValueError("archived regression object changed")
        else:
            with path.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(text)
    now = datetime.now(timezone.utc).isoformat()
    certificate = {"gate": VERSION, "candidate": candidate.candidate_id, "report": _save_report(data, snapshot=snapshot),
                   "authority": "A1", "scope": "checked on the registered held-out cases; not proof"}
    # Staging can be interrupted by withdrawal. It never carries authority.
    _save_report(certificate, snapshot=snapshot, provisional=True)
    published = None
    try:
        with failure_writer():
            require_current(snapshot)
            published = _activate(candidate, answer, evidence, own, frozen, certificate, previous, now)
    except PartialAuthorityWrite as error:
        if error.publication_committed and published is not None:
            error.decision = asdict(published)
            _published_activation(published)
        raise
    _published_activation(published)
    return published


def _activate(candidate, answer, evidence, own, frozen, certificate, previous, now):
    _require_verifier(candidate)
    entry = LibraryEntry(candidate_id=candidate.candidate_id, contract_sha256=candidate.contract.content_id,
        concept_id=candidate.concept_id, family=candidate.contract.family,
        version=max((e.version for e in previous), default=0) + 1, parents=candidate.lineage,
        status="probation", authority="A1", evidence=evidence,
        regression_suite=[RegressionCase(case_ref=o.case.case_id, verdict=v) for o, v in zip(frozen.acceptance, own)],
        field=FieldEvidence(fired=0, confirmed=0, refuted=0, unlabelled=0, precision=None),
        decided_by=DecidedBy(gate_version=VERSION, person=None),
        certificate_sha256=_write_report(certificate),
        created_at=now, changed_at=now, reason="; ".join(answer.reasons))
    Stores().for_model(LibraryEntry).put(entry)
    answer = replace(answer, entry_id=entry.entry_id)
    _append(_journal(), 'decision', asdict(answer) | {'reservation': '', 'gate_version': VERSION})
    return answer


def decide(candidate: VerifierCandidate, library: Library, registration: str) -> AcceptanceDecision:
    """A singleton is a predeclared batch of one; no caller-supplied evidence accepted."""
    return decide_batch((candidate,), library, registration)[0]


def decide_batch(candidates, library: Library, registration: str) -> tuple[AcceptanceDecision, ...]:
    """Seal the complete tick batch before measuring; BH q=.05 in addition to alpha/K.

    A runner must call this once per tick, rather than adaptively submitting a
    series of singleton batches. Every attempt consumes one registered look.
    """
    return _decide_batch(candidates, library, registration)


def restore(entry_id: str, library: Library, registration: str) -> AcceptanceDecision:
    """Person-authorized restore path; still requires fresh independent admission."""
    try:
        _registration(registration)
        _require_verifier_entry(_snapshot(library, entry_id))
    except ValueError as error:
        return AcceptanceDecision('block', (str(error),))
    entry = _snapshot(library, entry_id)
    return _decide_batch((_candidate(entry),), library, registration, restoring=entry_id)[0]


def lift_hold(entry_id: str, library: Library, *, reason: str, person: str) -> AcceptanceDecision:
    """Release a suspension only after the existing wire dialog accepts it."""
    from .rectify_gate import Rectifier
    try:
        with failure_writer():
            if stop.engaged() is not None:
                raise ValueError("stop engaged")
            if not person.strip() or is_automated(person) or not reason.strip():
                raise ValueError("named person and reason required; wire consent dialog authenticates the request")
            Rectifier().reconcile()
            entry = _snapshot(library, entry_id)
            if entry.status != "held":
                raise ValueError("hold release requires a current held method")
            history = Stores().for_model(LibraryEntry).list()
            if not any(row.candidate_id == entry.candidate_id and row.status == "admitted"
                       and row.certificate_sha256 == entry.certificate_sha256 for row in history):
                raise ValueError("prior admission unavailable")
            changed = _change(entry, status="admitted", authority="A2", reason=reason, person=person)
            return _record(AcceptanceDecision("lift_hold", (reason,), entry.candidate_id, entry_id=changed.entry_id))
    except (ValueError, KeyError) as error:
        return AcceptanceDecision("refuse", (str(error) if isinstance(error, ValueError) else "hold evidence unavailable",))


def _execution_contract(candidate):
    contract = candidate.contract.model_dump(mode='json', exclude={
        'assumptions', 'escape_family', 'withdrawal_conditions'})
    for name in ('languages', 'frameworks', 'inputs', 'verdict_kinds'):
        contract[name] = sorted(set(contract[name]))
    return contract


def _predicate_identity(source):
    # Docstrings, annotations and defaults can become runtime values. Retain
    # all syntax; only comments and source locations are absent from this AST.
    return ast.dump(ast.parse(source), include_attributes=False)


def _method_identity(candidate, stack=()):
    """Typed executable identity, independent of proposal/observation metadata.

    AST locations and comments do not run. Template names resolve to the fixed
    detector's bindings; aliases of the same oracle have the same identity.
    Parent entry names likewise resolve to their executable content.
    """
    _require_verifier(candidate)
    if candidate.candidate_id in stack or len(stack) >= 16:
        raise ValueError('inactive method identity has a cyclic or over-deep dependency')
    stack = (*stack, candidate.candidate_id)
    contract = _execution_contract(candidate)
    if candidate.form == 'predicate':
        body = {'ast': _predicate_identity(candidate.body)}
    elif candidate.form == 'template_instance':
        seed = SEED_TEMPLATES[candidate.body.template]
        body = {'oracle': 'weakening.detect_test_weakening', 'supported': seed.supported,
                'reason_fragments': seed.reason_fragments, 'bindings': candidate.body.bindings}
    else:
        refs = [candidate.body] if candidate.form == 'reuse' else candidate.body.entries
        children = []
        for ref in refs:
            entry = Stores().for_model(LibraryEntry).get(ref)
            child = _candidate(entry)
            child_identity = _method_identity(child, stack)
            if len(refs) == 1 and contract == _execution_contract(child):
                return child_identity
            children.append(child_identity)
        body = {'children': children}
        if candidate.form == 'composition':
            body.update(op=candidate.body.op, k=candidate.body.k)
    return digest({'form': candidate.form, 'body': body, 'execution_contract': contract})


def _inactive_match(candidate, entries, status):
    identity = None
    for entry in entries:
        if entry.status != status or entry.family != candidate.contract.family:
            continue
        if entry.candidate_id == candidate.candidate_id:
            return True
        try:
            if identity is None:
                identity = _method_identity(candidate)
            if identity == _method_identity(_candidate(entry)):
                return True
        except (AttributeError, KeyError, StopIteration):
            # Missing historical code never permits an inactive method to return.
            raise ValueError(f'{status} executable identity unavailable') from None
    return False


def _withdrawn_match(candidate):
    current = {}
    for entry in Stores().for_model(LibraryEntry).list():
        current[entry.candidate_id] = entry
    return _inactive_match(candidate, list(current.values()), 'withdrawn')


def _recorded_case(ident):
    """Read an already recorded body without registration, oracle or new labels."""
    from .held_out.case_gate import CaseRecord
    from .held_out.registration_gate import strict_json

    custody = state_path('distill', 'held_out')
    archived = custody / 'regression_cases' / f'{ident}.json'
    path = archived if archived.exists() else custody / 'cases' / f'{ident}.json'
    case = CaseRecord.model_validate(strict_json(_plain(path, custody).read_bytes()))
    if case.case_id != ident:
        raise ValueError('recorded case digest changed')
    return case


def _inactive_record(entry):
    """The current recorded verdict overrides a pre-withdrawal expectation.

    Older holds retain FailureRecord IDs rather than verdicts. Those explicit
    case bodies are replayed with the historical method below; no verdict is
    inferred from a failure kind, client label or the method's source spelling.
    """
    from .held_out.case_gate import CaseRecord
    from .records import FailureRecord

    if (entry.status == 'withdrawn' and entry.reason == 'own regression suite no longer reproduces'
            and not entry.inactive_cases):
        raise ValueError('legacy withdrawal counterexample verdict unavailable')
    expected = {row.case_ref: row.verdict for row in entry.regression_suite}
    expected.update((row.case_ref, row.verdict) for row in entry.inactive_cases)
    cases = {ident: _recorded_case(ident) for ident in expected}
    for ident in entry.held_recurrences:
        failure = Stores().for_model(FailureRecord).get(ident)
        if failure.family != entry.family:
            raise ValueError('recorded failure family changed')
        if not any(row.case_ref == failure.case_ref for row in entry.inactive_cases):
            # A recurrence may also name an old regression case whose verdict
            # has drifted. Its old admission verdict cannot stand for the hold.
            expected.pop(failure.case_ref, None)
        if failure.case_ref in cases:
            continue
        raw = failure.provenance.get('case')
        if isinstance(raw, dict) and 'before_tests' in raw:
            case = CaseRecord.model_validate(raw)
            if case.case_id != failure.case_ref:
                raise ValueError('recorded failure case digest changed')
        else:
            case = _recorded_case(failure.case_ref)
        cases[case.case_id] = case
    if not cases:
        raise ValueError('inactive recorded cases unavailable')
    return tuple(Observation(case, 'recorded', 'regression') for case in cases.values()), expected


def _inactive_behaviour_match(candidate, entry, entries):
    failure_code = 'G6_E_DISTILL_RECORDED_CASES'
    try:
        observations, expected = _inactive_record(entry)
        missing = tuple(o for o in observations if o.case.case_id not in expected)
        if missing:
            # The entry itself has no application authority. This replay only
            # establishes legacy comparison verdicts, with ordinary dependency
            # authority and the confined runner still enforced.
            historical = _candidate(entry)
            context = [e for e in entries if e.candidate_id != entry.candidate_id]
            failure_code = 'G6_E_SYNTH_EXECUTION'
            old, _ = _measure(historical, missing, context, identity_replay=True)
            expected.update((o.case.case_id, v) for o, v in zip(missing, old, strict=True))
        failure_code = 'G6_E_SYNTH_EXECUTION'
        actual, _ = _measure(candidate, observations, entries, identity_replay=True)
        # Complete every recorded run before deciding that any difference is a
        # different method. A later crash cannot turn an unknown into a pass.
        return all(v == expected[o.case.case_id] for o, v in zip(observations, actual, strict=True))
    except Exception as error:
        # Refuse unreadable state, confinement failures, crashes and malformed
        # outputs alike. Only the stable code leaves custody, never case text or
        # subprocess stderr. BaseException (interrupt/exit) is not swallowed.
        code = getattr(error, 'code', failure_code)
        if not isinstance(code, str) or not re.fullmatch(r'G6_E_[A-Z0-9_]+', code):
            code = 'G6_E_DISTILL_RECORDED_CASES'
        raise _InactiveMethod('G6_E_DISTILL_IDENTITY_UNKNOWN',
                              f'{code}: inactive recorded-case comparison unknown') from None


@run_scope()
def _check_inactive(candidate, library, *, restoring=''):
    """Run before every registration load, and before reserving any new look."""
    memo = run_memo()
    entries = memo.snapshot()
    key = ('acceptance', _method_identity(candidate), restoring)
    if key in memo.checked:
        return
    inactive = [e for e in entries if e.family == candidate.contract.family
                and e.status in {'held', 'withdrawn'}
                and not (e.entry_id == restoring and e.status == 'withdrawn')]
    reasons = {'held': 'held executable method requires a hold release',
               'withdrawn': 'withdrawn executable method requires a person-authorized restore'}
    # Complete the cheap exact checks before executing any recorded cases.
    for status in ('held', 'withdrawn'):
        try:
            matched = _inactive_match(candidate, inactive, status)
        except Exception:
            raise _InactiveMethod('G6_E_DISTILL_IDENTITY_UNKNOWN',
                                  'G6_E_DISTILL_RECORDED_CASES: inactive canonical identity unavailable') from None
        if matched:
            raise _InactiveMethod(f'G6_E_DISTILL_METHOD_{status.upper()}', reasons[status])
    for entry in inactive:
        if _inactive_behaviour_match(candidate, entry, entries):
            raise _InactiveMethod(f'G6_E_DISTILL_METHOD_{entry.status.upper()}', reasons[entry.status])
    require_current(entries)
    memo.checked.add(key)


@contextmanager
def _restoring(entry_id):
    """Scope the existing restore exemption to this admission, including its runs."""
    token = _RESTORING.set(entry_id)
    try:
        yield
    finally:
        _RESTORING.reset(token)


@contextmanager
def _publication_context():
    steps, decisions = [], []
    token = _PUBLICATIONS.set(steps)
    decision_token = _PUBLISHED_DECISIONS.set(decisions)
    try:
        yield
    except Exception as original:
        if not isinstance(original, PartialAuthorityWrite) and not steps:
            raise
        error = original if isinstance(original, PartialAuthorityWrite) else CommittedStepsRefusal()
        for name in ('recovery_complete', 'reservation_closed', 'reservation_close_pending'):
            if hasattr(original, name):
                setattr(error, name, getattr(original, name))
        if hasattr(original, 'reservation_close_path'):
            error.paths = (*error.paths, original.reservation_close_path)
        error.committed_steps = list(steps)
        # Only this request's activation published the requested method change.
        error.publication_committed = any(kind == 'activation' for kind, _ in steps)
        if error.decision is None and len(decisions) == 1:
            error.decision = decisions[0]
        if steps:
            error.earlier_publication_committed = False
        error.durable_state = durable_state(error.paths)
        if error is original:
            raise
        raise error from None
    finally:
        _PUBLICATIONS.reset(token)
        _PUBLISHED_DECISIONS.reset(decision_token)


def _decide_batch(candidates, library, registration, *, restoring=''):
    with _publication_context():
        originals = tuple(candidates)
        try:
            if any(type(c) is not VerifierCandidate for c in originals):
                raise ValueError("typed candidates required")
            candidates = tuple(VerifierCandidate.model_validate(c.model_dump(mode="json")) for c in originals)
        except (ValueError, TypeError):
            return tuple(AcceptanceDecision("block", ("invalid candidate identity or contract",)) for _ in originals)
        if not candidates or len({c.candidate_id for c in candidates}) != len(candidates):
            raise ValueError("nonempty batch of distinct candidates required")
        if any(c.form == 'replay_only' for c in candidates):
            return tuple(AcceptanceDecision('block', ('replay_only cannot enter verifier admission',), c.candidate_id)
                         for c in candidates)
        try:
            _registration(registration)
            if type(library) is not Library:
                raise ValueError('gate requires persisted library')
            with _writer(), _restoring(restoring):
                if stop.engaged() is not None:
                    return tuple(_record(AcceptanceDecision("block", ("stop engaged",), c.candidate_id)) for c in candidates)
                if restoring:
                    entry = _snapshot(library, restoring)
                    if (len(candidates) != 1 or entry.candidate_id != candidates[0].candidate_id
                            or entry.status not in {'withdrawn', 'demoted'}):
                        raise ValueError('restore requires a current withdrawn or demoted entry')
                results, evaluated = {}, {}
                # No evidence-bearing callback, configurable runner or external report.
                for candidate in candidates:
                    reservation = ""
                    try:
                        if candidate.form == 'reuse':
                            raise ValueError('reuse is a reuse row, never an admission candidate')
                        snapshot = status_snapshot()
                        _check_inactive(candidate, library, restoring=restoring)
                        _look_available(registration)  # A spent split never reaches the oracle again.
                        require_current(snapshot)
                        _check_inactive(candidate, library, restoring=restoring)
                        require_current(snapshot)
                        frozen = _load(registration, candidate, library)
                        require_current(snapshot)
                        if Stores().for_model(VerifierCandidate).get(candidate.candidate_id) != candidate:
                            raise ValueError("candidate differs from persisted proposal")
                        index, reservation = _spend(registration, candidate, snapshot=snapshot)
                        answer, evidence, own, data = _assess(candidate, snapshot, frozen, index)
                        require_current(snapshot)
                        evaluated[candidate.candidate_id] = (answer, evidence, own, frozen, data)
                    except (ValueError, KeyError, FileNotFoundError) as error:
                        # Do not echo corpus bodies, subprocess stderr or model output.
                        reason = str(error) if isinstance(error, ValueError) else "registered input missing"
                        verdict = "refuse" if reservation or "split spent" in reason else "block"
                        answer = AcceptanceDecision(verdict, (reason,), candidate.candidate_id)
                    except OSError as error:
                        # A completed reservation can fail during cleanup before
                        # _spend returns its id. Close only this live attempt, never
                        # a reserve left by a genuinely unfinished evaluation.
                        reservation = reservation or getattr(error, 'reservation', '')
                        if reservation:
                            _close_interrupted_reservation(candidate, reservation, error)
                        raise
                    except BaseException as error:
                        if reservation:
                            _close_interrupted_reservation(candidate, reservation, error)
                        raise
                    results[candidate.candidate_id] = (answer, reservation)
                    # Close the reservation before spending the next look. A later
                    # activation is a separate append-only decision row.
                    try:
                        recorded = _record(
                            replace(answer, verdict="evaluated") if answer.verdict == "admit_probation" else answer,
                            reservation, snapshot=snapshot if answer.verdict == 'admit_probation' else None)
                    except BaseException as error:
                        if reservation:
                            _close_interrupted_reservation(candidate, reservation, error)
                        raise
                    if answer.verdict == 'admit_probation' and recorded.verdict != 'evaluated':
                        evaluated.pop(candidate.candidate_id, None)
                        results[candidate.candidate_id] = (recorded, reservation)
                accepted = _bh(((v[0].p_value, ident) for ident, v in evaluated.items()), len(candidates))
                for candidate in sorted(candidates, key=lambda c: c.candidate_id):
                    ident = candidate.candidate_id
                    if ident not in evaluated:
                        continue
                    answer, evidence, own, frozen, data = evaluated[ident]
                    try:
                        if ident not in accepted:
                            raise ValueError("batch Benjamini-Hochberg bar not met")
                        # Earlier members of this batch may already have changed L_t.
                        snapshot = status_snapshot()
                        _check_inactive(candidate, library, restoring=restoring)
                        answer, evidence, own, data = _assess(candidate, snapshot, frozen, evidence.reuse_index)
                        if answer.p_value > .05 * len(accepted) / len(candidates):
                            raise ValueError("batch bar not met after library changed")
                        answer = _persist(candidate, answer, evidence, own, frozen, data, library, snapshot=snapshot)
                    except ValueError as error:
                        answer = replace(answer, verdict="refuse", reasons=(str(error),), entry_id='', report_sha256='')
                    answer = _record(answer, snapshot=snapshot if answer.verdict == 'admit_probation' else None)
                    results[ident] = (answer, "")
                with failure_writer(reading=True):
                    current = {entry.candidate_id: entry for entry in library.list()}
                    for ident, (answer, reservation) in results.items():
                        if answer.verdict != 'admit_probation' or not answer.entry_id:
                            continue
                        entry = current.get(ident)
                        if entry is None or entry.entry_id != answer.entry_id:
                            status = entry.status if entry and entry.status in {'held', 'withdrawn'} else None
                            code = (f'G6_E_DISTILL_METHOD_{status.upper()}_DURING_RUN' if status else
                                    'G6_E_DISTILL_STATUS_CHANGED_DURING_RUN')
                            answer = replace(answer, verdict='refuse', reasons=(code,), entry_id='', report_sha256='')
                            results[ident] = (answer, reservation)
                            _record(answer)
                    return tuple(results[c.candidate_id][0] for c in candidates)
        except (ValueError, KeyError, FileNotFoundError) as error:
            reason = str(error) if isinstance(error, ValueError) else "evaluator input unavailable"
            return tuple(AcceptanceDecision("block", (reason,), c.candidate_id) for c in candidates)


def _field(candidate_id):
    """Read independent labelled fires from unmounted evaluator custody only.

    The wire/dialog slice owns writing these observations. Each fire is unique,
    labels require a receipt; unknown sources and prediction fields are refused.
    No caller can pass counters or a purported precision interval to promotion.
    """
    path = state_path("distill", "held_out", "field", f"{candidate_id}.jsonl")
    if not path.exists():
        return 0, 0, 0
    root = state_path("distill", "held_out")
    _plain(path, root)
    try:
        rows = ChainLedger(path).entries()
    except (RecursionError, MemoryError) as exc:
        raise LedgerError("a ledger line exceeds the JSON decoder's limits") from exc
    return _field_counts(rows, candidate_id)


def _field_counts(rows, candidate_id):
    counts = {"confirmed": 0, "refuted": 0, "unlabelled": 0}
    labels, units = {}, {}
    for row in rows:
        body = FieldOutcome.model_validate(row["body"])
        if row["kind"] != "field" or body.candidate_id != candidate_id:
            raise ValueError("independent field receipt required; prediction evidence refused")
        if body.unit_id is None:
            raise ValueError('field evidence requires a bug unit identity')
        if units.setdefault(body.fire_id, body.unit_id) != body.unit_id:
            raise ValueError('field fire cannot change bug unit identity')
        old = labels.get(body.fire_id)
        if old is not None and (old != "unlabelled" or body.label == "unlabelled"):
            raise ValueError("field fire already labelled; duplicate or relabel refused")
        labels[body.fire_id] = body.label
    grouped = {}
    for fire, label in labels.items():
        grouped.setdefault(units[fire], []).append(label)
    for values in grouped.values():
        # A refutation dominates. Incomplete labels cannot inflate precision.
        label = 'refuted' if 'refuted' in values else 'unlabelled' if 'unlabelled' in values else 'confirmed'
        counts[label] += 1
    return counts["confirmed"], counts["refuted"], counts["unlabelled"]


def _field_evidence(candidate_id):
    confirmed, refuted, unlabelled = _field(candidate_id)
    return FieldEvidence(fired=confirmed + refuted + unlabelled, confirmed=confirmed, refuted=refuted,
        unlabelled=unlabelled, precision=_interval(confirmed, confirmed + refuted) if confirmed + refuted else None)


def _a2_bar(evidence, field):
    if ((evidence.n_units or 0) < 30 or evidence.n_neg < 10
            or _interval(evidence.tp, evidence.tp + evidence.fp).lo95 < .90
            or _interval(evidence.fp, evidence.n_neg).hi95 > .05):
        raise ValueError("A2 held-out precision or false-rejection bar not met")
    if (field.confirmed + field.refuted < 20
            or _interval(field.confirmed, field.confirmed + field.refuted).lo95 < .85):
        raise ValueError("A2 needs at least 20 independently labelled field fires with lower precision >= .85")


def _demotion(confirmed, refuted, policy):
    n = confirmed + refuted
    return n > 0 and upper_bound(confirmed, n, policy.demote_alpha) <= .85


def _health_bar(candidate, costs, conditions):
    if any(c not in candidate.contract.withdrawal_conditions for c in conditions):
        raise ValueError("withdrawal condition was not pre-stated")
    if conditions:
        return "pre-stated withdrawal condition observed"
    if costs and cost_exceeded(costs, candidate.contract.cost_bound.wall_s):
        return "weekly cost bound exceeded"
    return None


def _health(candidate):
    path = state_path("distill", "held_out", "health", f"{candidate.candidate_id}.jsonl")
    if not path.exists():
        return None
    _plain(path, state_path("distill", "held_out"))
    now, costs, conditions, seen = datetime.now(timezone.utc), [], [], set()
    try:
        rows = ChainLedger(path).entries()
    except (RecursionError, MemoryError) as exc:
        raise LedgerError("a ledger line exceeds the JSON decoder's limits") from exc
    for row in rows:
        value = HealthObservation.model_validate(row["body"])
        if (row["kind"] != "health" or value.candidate_id != candidate.candidate_id
                or value.observation_id in seen or value.observed_at.tzinfo is None
                or value.observed_at > now or (value.wall_s is None and value.withdrawal_condition is None)):
            raise ValueError("invalid independent health observation")
        seen.add(value.observation_id)
        if value.withdrawal_condition is not None:
            conditions.append(value.withdrawal_condition)
        if value.wall_s is not None and value.observed_at >= now - timedelta(days=7):
            costs.append(value.wall_s)
    return _health_bar(candidate, costs, conditions)


def recheck(entry_id: str, library: Library, registration: str) -> AcceptanceDecision:
    """Withdraw on reproduced regression drift, weekly overruns or observed defeaters."""
    try:
        _registration(registration)
        _require_verifier_entry(_snapshot(library, entry_id))
        _entry_inputs(library, entry_id)
        with _writer():
            snapshot = status_snapshot()
            entry = _snapshot(library, entry_id)
            if entry not in _active(library.list()):
                raise ValueError("recheck requires an active entry")
            candidate = _candidate(entry)
            reason = _health(candidate)
            inactive_cases = list(entry.inactive_cases)
            if reason is None:
                if stop.engaged() is not None:
                    return _record(AcceptanceDecision("block", ("stop engaged",), entry.candidate_id))
                _check_inactive(candidate, library)
                frozen = _load(registration, candidate, library)
                try:
                    _regress(library.list(), (*frozen.acceptance, *frozen.monitor, *frozen.regression), targets=[entry])
                except ValueError as error:
                    if str(error) != "entry regression no longer reproduces":
                        raise
                    if isinstance(error, _RegressionDrift):
                        known = {row.case_ref: row for row in inactive_cases}
                        known.update((row.case_ref, row) for row in error.observed)
                        inactive_cases = list(known.values())
                    reason = "own regression suite no longer reproduces"
            with failure_writer():
                require_current(snapshot)
                if reason is None:
                    return _record(AcceptanceDecision("retain", ("regression and health checks held",), entry.candidate_id))
                changed = _change(entry, status="withdrawn", authority="A0", reason=reason,
                                  inactive_cases=inactive_cases)
                _cascade(changed, library)
                return _record(AcceptanceDecision("withdraw", (reason,), entry.candidate_id, entry_id=changed.entry_id))
    except (ValueError, KeyError, FileNotFoundError) as error:
        return AcceptanceDecision("block", (str(error) if isinstance(error, ValueError) else "recheck evidence unavailable",))


def ablate(entry_id: str, library: Library, registration: str) -> AcceptanceDecision:
    """Archive an entry only if its removal costs nothing on the family's frozen suites."""
    try:
        _registration(registration)
        _entry_inputs(library, entry_id)
        with _writer():
            snapshot = status_snapshot()
            if stop.engaged() is not None:
                return _record(AcceptanceDecision("block", ("stop engaged",)))
            entry = _snapshot(library, entry_id)
            entries = _active(library.list())
            if entry not in entries:
                raise ValueError("ablation requires an active entry")
            candidate = _candidate(entry)
            _check_inactive(candidate, library)
            frozen = _load(registration, candidate, library)
            observations = {o.case.case_id: o for o in (*frozen.acceptance, *frozen.monitor, *frozen.regression)}
            family = [e for e in entries if e.family == entry.family]
            ids = {c.case_ref for e in family for c in e.regression_suite}
            if not ids or ids - observations.keys():
                raise ValueError("family ablation suite unavailable")
            suite = tuple(observations[i] for i in sorted(ids))
            rest = [e for e in entries if e.candidate_id != entry.candidate_id]
            # A composition that depends on the target is not an independent
            # replacement. _run refuses that dependency when target is removed.
            if _library_verdicts(entries, suite) != _library_verdicts(rest, suite):
                raise ValueError("removal loses a frozen family verdict")
            with failure_writer():
                require_current(snapshot)
                changed = _change(entry, status="superseded", authority="A0", reason="removal costs no frozen family verdict")
                _cascade(changed, library)
                return _record(AcceptanceDecision("supersede", (changed.reason,), entry.candidate_id, entry_id=changed.entry_id))
    except (ValueError, KeyError) as error:
        return AcceptanceDecision("refuse", (str(error) if isinstance(error, ValueError) else "ablation evidence unavailable",))


@failure_writer()
def _change(entry, *, status, authority, reason, person=None, field=None, inactive_cases=None):
    if Library().get(entry.entry_id) != entry:
        raise ValueError('stale library status; no authority change')
    data = entry.model_dump(mode="json", exclude={"entry_id"}) | {
        "version": entry.version + 1, "status": status, "authority": authority,
        "changed_at": datetime.now(timezone.utc).isoformat(), "reason": reason,
        "decided_by": {"gate_version": VERSION, "person": person}}
    if field is not None:
        data["field"] = field.model_dump(mode="json")
    if inactive_cases is not None:
        data['inactive_cases'] = [row.model_dump(mode='json') for row in inactive_cases]
    result = LibraryEntry(**data)
    Stores().for_model(LibraryEntry).put(result)
    return result


def _cascade(changed, library):
    affected = {changed.candidate_id}
    # Parents can name historical snapshots: resolve them to candidate identity.
    while True:
        dependent = []
        for entry in _active(library.list()):
            if entry.candidate_id in affected:
                continue
            candidate = _candidate(entry)
            refs = set(entry.parents) | set(candidate.lineage)
            if candidate.form == "composition":
                refs.update(candidate.body.entries)
            elif candidate.form == "reuse":
                refs.add(candidate.body)
            if any(Stores().for_model(LibraryEntry).get(ref).candidate_id in affected for ref in refs):
                dependent.append(entry)
        if not dependent:
            break
        for entry in dependent:
            _change(entry, status="demoted", authority="A0", reason="dependency lost authority; fresh acceptance required")
            affected.add(entry.candidate_id)


def promote(entry_id: str, library: Library, registration: str) -> AcceptanceDecision:
    """A1 -> A2 only after held-out precision, independent field labels and regression."""
    try:
        _registration(registration)
        _require_verifier_entry(_snapshot(library, entry_id))
        _entry_inputs(library, entry_id)
        with _writer():
            snapshot = status_snapshot()
            if stop.engaged() is not None:
                return _record(AcceptanceDecision("block", ("stop engaged",)))
            entry = _snapshot(library, entry_id)
            if entry.status != "probation" or entry.authority != "A1":
                raise ValueError("A2 requires current A1 probation")
            evidence = entry.evidence
            # Recompute rather than trust serialized intervals/caller constructions.
            field = _field_evidence(entry.candidate_id)
            _a2_bar(evidence, field)
            candidate = _candidate(entry)
            _check_inactive(candidate, library)
            frozen = _load(registration, candidate, library)
            if frozen.split_sha256 != evidence.split_sha256 or evidence.policy_sha256 != _policy_digest():
                raise ValueError("A2 acceptance evidence changed")
            report_path = state_path("distill", "acceptance_gate_reports", f"{evidence.acceptance_report_sha256}.json")
            from g6.distill.held_out.registration_gate import strict_json
            report = strict_json(report_path.read_bytes())
            if (digest(report) != evidence.acceptance_report_sha256 or report["candidate_id"] != entry.candidate_id
                    or report["counts"] != {k: getattr(evidence, k) for k in report["counts"]}
                    or report["meta"]["n"] < EvidencePolicy().min_cases
                    or report["cost"] != evidence.cost.model_dump(mode="json")
                    or report["judging_sha256"] != _judging_digest()):
                raise ValueError("A2 independent acceptance report mismatch")
            _regress(library.list(), (*frozen.acceptance, *frozen.monitor, *frozen.regression))
            if not frozen.monitor:
                raise ValueError("A2 dev plus monitor regression unavailable")
            with failure_writer():
                require_current(snapshot)
                changed = _change(entry, status="admitted", authority="A2", field=field,
                                  reason="held-out and labelled field precision bars met; regression passed again")
                return _record(AcceptanceDecision("admit", (changed.reason,), entry.candidate_id,
                                                 evidence.acceptance_report_sha256, changed.entry_id))
    except (ValueError, KeyError, FileNotFoundError) as error:
        return AcceptanceDecision("refuse", (str(error) if isinstance(error, ValueError) else "A2 evidence unavailable",))


def monitor(entry_id: str, library: Library) -> AcceptanceDecision:
    """Demote at the frozen policy's exact one-sided binomial threshold."""
    try:
        with failure_writer():
            policy, _ = _policy()
            entry = _snapshot(library, entry_id)
            if entry.authority != "A2":
                raise ValueError("field demotion applies to A2")
            field = _field_evidence(entry.candidate_id)
            # Invert the existing exact binomial bound instead of implementing
            # another binomial CDF. p<=alpha iff upper(k,n,alpha)<=.85.
            adverse = _demotion(field.confirmed, field.refuted, policy)
            if not adverse:
                return _record(AcceptanceDecision("retain", ("field evidence does not meet demotion bar",), entry.candidate_id))
            changed = _change(entry, status="demoted", authority="A1", field=field,
                              reason="field precision below .85 at demote_alpha")
            _cascade(changed, library)
            return _record(AcceptanceDecision("demote", (changed.reason,), entry.candidate_id,
                entry_id=changed.entry_id, p_value_upper_bound=policy.demote_alpha))
    except (ValueError, KeyError) as error:
        return AcceptanceDecision("refuse", (str(error) if isinstance(error, ValueError) else "entry unavailable",))


def withdraw(entry_id: str, library: Library, *, reason: str, person: str) -> AcceptanceDecision:
    """Owner withdrawal; wire must obtain the person through its consent dialog."""
    return _lower(entry_id, library, action="withdraw", reason=reason, person=person)


def demote(entry_id: str, library: Library, *, reason: str, person: str) -> AcceptanceDecision:
    """An upheld dispute or owner request can lower authority immediately."""
    return _lower(entry_id, library, action="demote", reason=reason, person=person)


def _lower(entry_id, library, *, action, reason, person):
    try:
        with failure_writer():
            if not person.strip() or is_automated(person) or not reason.strip():
                raise ValueError("named person and reason required; wire consent dialog authenticates the request")
            entry = _snapshot(library, entry_id)
            if action == "demote" and entry.authority != "A2":
                raise ValueError("manual demotion requires A2")
            changed = _change(entry, status="withdrawn" if action == "withdraw" else "demoted",
                authority="A0" if action == "withdraw" else "A1", reason=reason, person=person)
            _cascade(changed, library)
            return _record(AcceptanceDecision(action, (reason,), entry.candidate_id, entry_id=changed.entry_id))
    except (ValueError, KeyError) as error:
        return AcceptanceDecision("refuse", (str(error) if isinstance(error, ValueError) else "entry unavailable",))


REPLAY_FAMILY = 'replay_selection'
REPLAY_FALSIFIER = 'the retained check no longer reproduces under its original judge'
REPLAY_VERSION = VERSION + '+replay-consistency-v1'


@dataclass(frozen=True)
class ReplaySelection:
    """What the consistency adapter did: ``published`` (a new proposed A0 version), ``duplicate`` (the head already
    says this) or ``held`` (nothing written; the old head is unchanged). ``previous`` is that old head, if any."""
    status: str
    reason: str
    entry: LibraryEntry | None = None
    previous: LibraryEntry | None = None
    manifest_sha256: str = ''


def _replay_heads(scope_id, check_sha256, judge_descriptor_digest):
    """Every stored selection entry of one method (scope, check bytes, judge), oldest first, with its manifest."""
    from .records import ReplayMethodManifest

    stores = Stores()
    manifests = {m.content_id: m for m in stores.for_model(ReplayMethodManifest).list()}
    candidates = {c.candidate_id: c for c in stores.for_model(VerifierCandidate).list() if c.form == 'replay_only'}
    found, live = [], 0
    for entry in stores.for_model(LibraryEntry).list():
        if entry.purpose != 'replay_selection':
            continue
        live += 1
        manifest = manifests.get(candidates[entry.candidate_id].body)
        if manifest is not None and (manifest.scope_id, manifest.check_sha256, manifest.judge_descriptor_digest) == (
                scope_id, check_sha256, judge_descriptor_digest):
            found.append((entry, manifest))
    return found, live


def publish_replay_selection(*, scope_id: str, rows, judge_descriptor_digest: str, failures, derivation_digest: str,
                             created_at: str, learning_allowed) -> ReplaySelection:
    """The consistency adapter for replay selection (W3 step 7). It publishes one ``replay_selection`` entry,
    ``proposed`` at A0, for the outcome rows of ONE check, and only when every referenced replay still stands:

    - ``learning_allowed`` is the session frame's protected permission and must return the literal ``True``, before
      the transaction and again inside it;
    - each row (at most five, one check) is a reproduction its own receipts admit again
      (``outcome_history._admitted``, against the row's own repository identity), inside ``scope_id``;
    - each failure named (one to five) is a stored execution-intake record of this check in this scope, on the
      training split.

    Anything else is ``held``: nothing is written and the old selection head stays the head. A selection chooses
    which checks to rerun. It is never a verifier: it has no evidence or certificate, cannot enter ``_active``,
    ``decide``, ``recheck``, ``promote`` or ``restore``, and a rerun check has only the authority its own class has.
    The general gate, its registered held-out evidence and the person's approval are unchanged and not consulted
    here. No model is called and no check runs: the receipts of replays that reviews already ran are the evidence.
    """
    from g6.harness import outcome_history
    from g6.harness.memory_manifest import MAX_METHODS

    from .records import (Concept, CostBound, FailureRecord, Prediction, ReplayMethodManifest, SynthesisedBy)

    def held(why, previous=None, manifest=''):
        return ReplaySelection('held', why, previous=previous, manifest_sha256=manifest)

    try:
        rows = list(rows)
        if not callable(learning_allowed) or learning_allowed() is not True:
            return held('learning is held')
        if not 1 <= len(rows) <= 5 or any(not isinstance(row, dict) for row in rows):
            return held('one to five outcome rows are required')
        shas = {row.get('check', {}).get('sha256') for row in rows}
        if len(shas) != 1:
            return held('the rows are not of one check')
        check_sha256 = shas.pop()
        for row in rows:
            if (row.get('classification') not in outcome_history.REPRODUCED
                    or not outcome_history._admitted(row, row.get('repository_id'))):
                return held('a consistency replay does not authenticate')
            if (row.get('custody') or {}).get('scope_id') != scope_id:
                return held('a row is outside this scope')
        row_digests = [digest(row) for row in rows]
        receipts = list(dict.fromkeys(row[key] for row in rows for key in ('receipt', 'base_receipt')
                                      if isinstance(row.get(key), str) and re.fullmatch(r'[0-9a-f]{64}', row[key])))
        symbols = list(dict.fromkeys(one['key'] for row in rows for one in (row['custody'].get('symbols') or [])
                                     if isinstance(one, dict) and isinstance(one.get('key'), str)))[:50]
        stores = Stores()
        known = {f.record_id: f for f in stores.for_model(FailureRecord).list()}
        failures = list(dict.fromkeys(failures))
        def taken_in(ident):
            record = known.get(ident)
            custody = record.provenance.get('custody') if record is not None else None
            return (record is not None and record.source == 'outcome_history' and record.split == 'training'
                    and record.observed_by == 'independent' and isinstance(custody, dict)
                    and custody.get('check_sha256') == check_sha256 and custody.get('scope_id') == scope_id)

        if not 1 <= len(failures) <= 5 or not all(taken_in(ident) for ident in failures):
            return held('a reproduction has no stored intake record')
        heads, live = _replay_heads(scope_id, check_sha256, judge_descriptor_digest)
        previous = heads[-1] if heads else None
        if previous is not None and previous[1].outcome_row_digests == row_digests:
            return ReplaySelection('duplicate', 'the selection head already names these replays', previous[0],
                                   previous[0], previous[1].content_id)
        if live >= MAX_METHODS:
            return held('storage limit: the live replay methods are at their bound', previous and previous[0])
        manifest = ReplayMethodManifest(
            schema='replay_method_v1', scope_id=scope_id, outcome_row_digests=row_digests, check_sha256=check_sha256,
            judge_descriptor_digest=judge_descriptor_digest, symbol_key_digests=symbols,
            consistency_receipt_digests=receipts[:10],
            parent_manifest_digests=[previous[1].content_id] if previous else [], created_at=created_at)
        concept = Concept(
            statement='A check G6 ran reproduced a defect here; rerun it when the code it exercises changes.',
            family=REPLAY_FAMILY, from_failures=failures, observable_features=['probe_outcomes'],
            falsifier=REPLAY_FALSIFIER, origin='rule_derived', derivation_digest=derivation_digest, worth=0.0,
            prediction=Prediction(prediction_id='replay-' + check_sha256[:16], measure='replays_reproducing',
                                  before=0.0, expected=1.0), status='proposed')
        contract = MethodContract(
            family=REPLAY_FAMILY, languages=['python'], frameworks=['pytest'], applies_when=[],
            assumptions=['selects a rerun only; the rerun check is judged by its original judge'],
            inputs=['probe_outcomes'], probes=[], verdict_kinds=['abstain'],
            cost_bound=CostBound(wall_s=120.0, probe_runs=2, model_calls=0), escape_family='replay selection',
            withdrawal_conditions=[REPLAY_FALSIFIER])
        candidate = VerifierCandidate(
            concept_id=concept.concept_id, form='replay_only', body=manifest.content_id, contract=contract,
            lineage=[previous[0].entry_id] if previous else [],
            synthesised_by=SynthesisedBy(kind='template', exchange_sha256=None),
            training_case_ids=[known[ident].case_ref for ident in failures], authority='proposed', model_calls=0)
        entry = LibraryEntry(
            candidate_id=candidate.candidate_id, contract_sha256=contract.content_id, concept_id=concept.concept_id,
            family=REPLAY_FAMILY, version=previous[0].version + 1 if previous else 1,
            parents=[previous[0].entry_id] if previous else [],
            purpose='replay_selection', status='proposed', authority='A0', regression_suite=[],
            field=FieldEvidence(fired=0, confirmed=0, refuted=0, unlabelled=0, precision=None),
            decided_by=DecidedBy(gate_version=REPLAY_VERSION, person=None), created_at=created_at,
            changed_at=created_at, reason='consistency replays authenticated; selects reruns, grants no authority')
        with failure_writer():
            if learning_allowed() is not True:
                return held('learning is held', previous and previous[0], manifest.content_id)
            for value in (concept, contract, manifest, candidate, entry):
                store = Stores().for_model(type(value))
                if not any(old.content_id == value.content_id for old in store.list()):
                    store.put(value)
        return ReplaySelection('published', 'new' if previous is None else 'replay_pass', entry,
                               previous[0] if previous else None, manifest.content_id)
    except (ValueError, KeyError, TypeError, LedgerError) as error:
        return held(str(error)[:200] if isinstance(error, ValueError) else 'replay selection unavailable')
