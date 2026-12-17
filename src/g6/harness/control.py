# SPDX-License-Identifier: Apache-2.0
"""Adapters that write W2's control observations through the session frame, around the prompt inventory and each
review. They observe and advise: nothing here changes a review's outcome, adds a defect code or blocks a stop, until
a calibration artifact admits the class (``signal_admission``; none is shipped, so by default none is admitted).

``inventory`` writes ``requirement_inventory``, one ``intent_requirement`` per item and one ``plan_risk`` per failure
hypothesis, before the prompt's context is returned. ``reviewing`` opens a review's readings with the change's scope
cell, so the mode is chosen and recorded before any check runs. ``review_observed`` (called by ``patch_review._reply``)
reads the claim, or at a Stop what the agent said, for an overclaim, and returns the additive ``process`` and
``reasons_advisory`` fields; with a session frame it also writes ``self_view``, ``confidence_assessed``,
``overclaim_observed``, ``claim_fingerprint`` and ``control_decision``. ``diagnosis`` records competing predictions
before one discriminator runs, then ``check_observed``, then ``diagnose.reassess``. ``stop_or_ask`` (called by
``completion_loop.advance``) lets an admitted ask or defer continue a stop once, and never twice.

One off control each (environment or the person's key file): ``G6_METACOGNITION`` (scope and confidence),
``G6_MODE_ROUTER`` (off records the bounded slow fallback), ``G6_UNCERTAINTY_CONTROL`` (the threshold's advice),
``G6_DIAGNOSIS``, ``G6_OVERCLAIM``. Events carry digests, counts and closed words only.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import sys
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

from g6.core.component_process import ContainmentFailure, ExecutionInterrupted
from g6.core.ledger import digest
from g6.harness import control_data
from g6.harness.precoding import requirement_id, switched_off

METACOGNITION, MODE_ROUTER, UNCERTAINTY = "G6_METACOGNITION", "G6_MODE_ROUTER", "G6_UNCERTAINTY_CONTROL"
DIAGNOSIS, OVERCLAIM = "G6_DIAGNOSIS", "G6_OVERCLAIM"
MAX_CLAIM_CHARS = 20_000
MAX_CLAIMS = 12
MAX_HYPOTHESES = 3
DISCRIMINATOR_S = 30
STATE = "control.json"
READ_RETRY = STATE + ".read-retry"
MAX_RECOVERY_FAILURES = 3
RECOVERY_REFUSED = "question_recovery_refused"
RECOVERY_UNKNOWN = "question_recovery_unknown"
_STORED = ("written", "duplicate")
#: No candidate identity is registered for a release yet, so no row of a confidence table can match one.
CANDIDATE = digest(["g6.candidate.unregistered.v1"])
#: ``completion_loop._patch_now`` for a tree with no change against its base: the digest of an empty patch.
UNCHANGED = digest("")
OVERCLAIM_CODE = "overclaim_unbacked"
OVERCLAIM_DETAIL = ("the completion text claims readiness or passing checks, and this review did not end supported "
                    "on checks G6 ran; advisory only: it changes no outcome")
PROCESS_NOTE = "advisory observations of the review's process; none of them decides the outcome"
CONTINUE_TEXT = ("G6 asks for one more step before this work ends (needed: {needed}). State what is missing, or add "
                 "the check that would settle it, then stop again. G6 asks this once for a task and will not ask "
                 "again.")
_OBSERVABLES = {"accepted_check_at_base_commit": "accepted_check_at_base_commit",
                "next_run_after_the_setup_is_changed": "next_run_after_setup_is_changed",
                "next_review_after_the_answer": "next_review_after_answer",
                "next_round_after_the_intent_is_stated": "next_round_after_intent_stated"}

#: A Stop's session folder and what the agent said as it stopped, for the review that Stop runs.
_STOP: ContextVar[tuple[Path, str, dict] | None] = ContextVar("g6_control_stop", default=None)
_REVIEW: ContextVar[dict | None] = ContextVar("g6_control_review", default=None)
_HELD: ContextVar[Path | None] = ContextVar("g6_control_held", default=None)


@contextmanager
def held(session):
    """Mark the session lock already acquired by the caller; never acquire it here."""
    token = _HELD.set(Path(session).resolve())
    try:
        yield
    finally:
        _HELD.reset(token)


def _store(session, payload, *, name=STATE) -> bool:
    """The only production writer of Stop state, including exact-byte rollback."""
    session = Path(session)
    if _HELD.get() != session.resolve():
        raise RuntimeError("Stop state write requires the session lock")
    if payload is None:
        (session / name).unlink(missing_ok=True)
        return True
    if isinstance(payload, bytes):
        from g6.harness.question_transport import _atomic_slot_file

        _atomic_slot_file(session / name, payload)
        return True
    if name == STATE:
        payload = dict(payload)
        payload.setdefault("recovery_failures", 0)
    return _save(session, payload, **({"_name": name} if name != STATE else {}))
#: Python-only seams. ``admission(signal)``: the host's loaded ``signal_admission.Admission`` for a class, or None.
#: Nothing shipped supplies one, so nothing is admitted. ``base_runner``: the one confined base run of a diagnosis.
admission = lambda signal: None   # noqa: E731


def base_runner(root: Path, base: str, checks: list[str], seconds: float) -> tuple[str, str | None]:
    """One failing accepted check, as its test file is now, run once against the base commit's code in a confined copy
    (``repo_tests.run_at_base``; a run nothing would confine is refused). ``passes``, ``fails`` or ``unknown``, and the
    ``check_recorded`` event of the run where the session's record holds one."""
    from g6.harness.session_frame import check_observer, current
    from g6.workforce import repo_tests

    frame = current()
    before = {e.event_id for e in frame._events()} if frame is not None else set()
    observed = check_observer(root, checks, side="base")
    ran = repo_tests.run_at_base(repo_tests.change(root, base), checks, timeout_s=max(1, int(seconds)),
                                 require_isolation=True)
    observed(ran)
    verdict = repo_tests.read_report(ran).verdict
    receipt = next((e.event_id for e in (frame._events() if frame is not None else [])
                    if e.kind == "check_recorded" and e.event_id not in before), None)
    return {"passed": "passes", "failed": "fails"}.get(verdict, "unknown"), receipt


def _frame():
    try:
        from g6.harness import session_frame
        from g6.harness.workflow import policy

        return session_frame.current() if policy.enabled()[0] else None
    except Exception:  # noqa: BLE001
        return None


def _write(boundary, kind, data, *, artifact_sha256=""):
    from g6.harness import session_frame

    return session_frame.write(boundary, kind, data, artifact_sha256=artifact_sha256)


def _id(result) -> str | None:
    return result.event_id if result is not None and result.status in _STORED else None


def session_events(frame) -> list:
    """This session's typed rows, oldest first, then the task's rows that carry no session id (the record's own
    ``prediction`` and ``hypothesis_reassessed`` kinds, which ``diagnose`` writes into the task's review run), as the
    self-view contract asks of W2b."""
    boundary = frame.boundary
    typed = sorted(frame._events(), key=lambda event: event.data["seq"])
    try:
        legacy = [event for event in boundary.record.events(task=boundary.task)
                  if event.data.get("session_id") is None and event.kind in ("prediction", "hypothesis_reassessed")]
    except Exception:  # noqa: BLE001
        legacy = []
    return [*typed, *legacy]


def session_state(view) -> dict:
    """The session state W2's decisions read, from the self-view alone (W2A section 2)."""
    open_findings = view.checks.findings_open
    return {"outside_scope": {"yes": True, "no": False}.get(view.outside_scope, "unknown"),
            "contradiction": bool(open_findings), "mode": view.mode, "last_action": view.action}


# --- the prompt inventory ----------------------------------------------------------------------------------------

def inventory(frame, found, *, inventory_sha256: str, events, chain, root: Path, base: str, deadline: float) -> dict:
    """The inventory's events, in order, each before the next; stopped at ``deadline``. ``chain``: the earlier
    inventory events this one supersedes, oldest first (none for a new task's). Returns the ids written."""
    boundary, task = frame.boundary, frame.boundary.task
    since = chain[0].data["seq"] if chain else None
    mine = [e for e in events if (e.data.get("seq", -1) > since if since is not None else e.task == task)]
    states = [e for e in events if e.kind == "state_bound" and e.task == task]
    checkpoint = (max(states, key=lambda e: e.data["seq"]).data["checkpoint_sha256"] if states
                  else digest(["g6.precoding.no_checkpoint.v1", task]))
    # An edit is observed when the session recorded one, an earlier inventory of the task already saw one, or the
    # checkpoint the prompt hook just bound is not the unchanged tree's (the patch against the base is not empty).
    edited = (any(e.kind == "edit_observed" for e in mine) or any(
        e.data.get("first_edit_observed") is True for e in chain) or (bool(states) and checkpoint != UNCHANGED))
    data = dict(inventory_sha256=inventory_sha256, count=len(found.items), checkpoint_sha256=checkpoint,
                status=found.status, first_edit_observed=edited)
    if edited:   # how many of the task's inventories preceded the first observed edit (zero: none did)
        data["first_edit_index"] = sum(1 for e in chain if e.data.get("first_edit_observed") is False)
    try:
        known = {e.event_id for e in events}
        sent = [e for e in frame._events() if e.kind == "request_observed" and e.event_id not in known
                and e.data.get("purpose") == "intent" and e.data.get("stage") == "sent"]
        if sent:
            data["model_receipt_event"] = sent[-1].event_id
    except Exception:  # noqa: BLE001
        pass
    head = _id(_write(boundary, "requirement_inventory", data, artifact_sha256=inventory_sha256))
    written = {"inventory": head, "requirements": [], "risks": []}
    if head is None:
        return written
    first, links = {}, {e.event_id for e in chain}
    for e in sorted((e for e in events if e.kind == "intent_requirement" and e.data.get("inventory_event") in links),
                    key=lambda e: e.data["seq"]):
        first.setdefault(e.data["requirement_sha256"], e.event_id)
    for one in found.items:
        if time.monotonic() >= deadline:
            return written
        row = dict(inventory_event=head, requirement_sha256=one.requirement_sha256, tokens=len(one.text.split()),
                   source=one.source, alternatives=len(one.alternatives), defeaters=len(one.defeaters),
                   valid=one.valid)
        for key in ("predicate_ast_sha256", "binding_sha256", "literals_sha256"):
            if getattr(one, key):
                row[key] = getattr(one, key)
        if one.requirement_sha256 in first:
            row["duplicate_of_event"] = first[one.requirement_sha256]
        ident = _id(_write(boundary, "intent_requirement", row, artifact_sha256=inventory_sha256))
        written["requirements"].append(ident)
        if ident is not None:
            first.setdefault(one.requirement_sha256, ident)
    for risk in found.hypotheses[found.carried:]:      # a superseding inventory's carried risks are not repeated
        if time.monotonic() >= deadline:
            return written
        row = dict(inventory_event=head, failure_mode=risk["failure_mode"], status="unbound")
        index = risk.get("requirement")
        if isinstance(index, int) and 0 <= index < len(found.items):
            row.update(requirement_sha256=found.items[index].requirement_sha256, status="predicted")
        written["risks"].append(_id(_write(boundary, "plan_risk", row, artifact_sha256=inventory_sha256)))
    return written


# --- the review: scope and mode before any check ------------------------------------------------------------------

def _ast_kind(tree, rels) -> str:
    """Which kind of definition the change touches: function, method, module, or mixed (also when unreadable)."""
    from g6.harness import verification_templates as vt

    kinds = set()
    for rel in rels:
        def tops(side):
            try:
                return {(type(n).__name__, getattr(n, "name", ast.dump(n))): n
                        for n in ast.parse(tree.text(rel, side)).body} if tree.has(rel, side) else {}
            except Exception:  # noqa: BLE001
                return None
        before, after = tops(vt.BASE), tops(vt.PATCH)
        if before is None or after is None:
            return "mixed"
        for key in set(before) | set(after):
            old, new = before.get(key), after.get(key)
            if old is not None and new is not None and ast.dump(old) == ast.dump(new):
                continue
            node = new if new is not None else old
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kinds.add("function")
            elif isinstance(node, ast.ClassDef) and old is not None and new is not None:
                def members(cls):
                    return {(type(n).__name__, getattr(n, "name", ast.dump(n))): ast.dump(n) for n in cls.body}
                a, b = members(old), members(new)
                changed = {k for k in set(a) | set(b) if a.get(k) != b.get(k)}
                kinds.add("method" if changed and all(k[0] in ("FunctionDef", "AsyncFunctionDef") for k in changed)
                          else "module")
            else:
                kinds.add("module")
    return kinds.pop() if len(kinds) == 1 else "mixed"


def cell_inputs(root: Path, base: str, task: str) -> dict | None:
    """The review's scope cell (W2 step 5), from the change as it stands; None where the cell is not read (the frame
    then records its absence identity and the bounded slow fallback). Test loading is not yet observed when the
    review opens, and no oracle inventory supplies mask bits, so those are ``unknown`` and 0."""
    if switched_off(METACOGNITION) or switched_off(MODE_ROUTER):
        return None
    try:
        from g6.harness import verification_templates as vt
        from g6.workforce import repo_tests

        change = repo_tests.change(Path(root), base)
        python = list(change.sources)     # the changed Python sources, as git names them (never put into text)
        kind = _ast_kind(vt.Tree.read(Path(root), change), python) if 0 < len(python) <= 20 else "mixed"
        return dict(language="python" if python else "other", ast_kind=kind, test_loading="unknown",
                    risk=control_data.risk(task), oracle_mask=0)
    except Exception:  # noqa: BLE001
        return None


@contextmanager
def reviewing(trigger: str, root, base: str, task: str):
    """``session_frame.reviewing`` with the scope cell supplied: the competence and the mode are written, in that
    order, before the review runs anything. With no frame it opens nothing and the review runs unchanged."""
    import sys

    scope = None
    review = {"root": Path(root), "base": base, "task": task, "event": "", "checkpoint": None}
    try:
        from g6.harness import session_frame

        frame = _frame()
        if frame is not None and session_frame._observation_allowed():
            # Read the tree at this review, never the prompt's or the previous Stop's resumed binding.
            from g6.harness import completion_loop

            review["checkpoint"] = completion_loop._patch_now(Path(root), base)
            checkpoint = review["checkpoint"] or digest(["g6.review.no_checkpoint.v1", frame.boundary.task])
            scope = frame.open_review(trigger, checkpoint, cell_inputs=cell_inputs(root, base, task))
            scope.__enter__(readings_only=True)
            review["event"] = _id(scope.invoked) or ""
    except Exception:  # noqa: BLE001
        scope = None
    token = _REVIEW.set(review)
    try:
        yield scope
    finally:
        _REVIEW.reset(token)
        if scope is not None:
            try:
                scope.__exit__(*sys.exc_info())
            except Exception:  # noqa: BLE001 - optional observation cannot replace a review result or work exception
                pass


def escalation_budget(review):
    """The meter a slow re-evaluation draws on: the review's own, as it stands. Never a new allowance."""
    return review.budget


# --- the review: what was claimed, how sure, and the threshold --------------------------------------------------------

@contextmanager
def stopping(session, said: str):
    """A Stop step: its session folder and the agent's closing words, for the review this step runs."""
    # Python observers also use this context directly. Give those callers the
    # same real lock as advance; an already locked Stop must never acquire twice.
    if _HELD.get() != Path(session).resolve():
        from g6.harness.completion_loop import _held

        Path(session).mkdir(parents=True, exist_ok=True, mode=0o700)
        with _held(Path(session)), held(session), stopping(session, said):
            yield
        return
    owner = {}
    token = _STOP.set((Path(session), said if isinstance(said, str) else "", owner))
    completed = False
    try:
        yield
        completed = True
    finally:
        try:
            state = _load(Path(session)) if completed else {}
            if (not owner.get("stop_error") and state.get("pending") is True
                    and state.get("review_event") == owner.get("review_event")):
                _finish_decision(Path(session), state, owner.get("boundary"), "expired")
        except (ExecutionInterrupted, ContainmentFailure):
            raise
        except Exception:  # noqa: BLE001 - an observer never replaces the step's exception
            pass
        finally:
            _STOP.reset(token)


def _executed(assessment: dict) -> bool:
    runs = (assessment.get("scope") or {}).get("checks_run") or []
    return any(isinstance(run, dict) and run.get("verdict") in ("passed", "failed") for run in runs)


def overclaim(text: str, assessment: dict) -> dict | None:
    """The deterministic reading of a completion text against this review: None when there is no text to read."""
    if not isinstance(text, str) or not text.strip():
        return None
    from g6.coding_agent_gate import detectors

    # The detector's fixed patterns only: no semantic reading, so no model request can start here.
    signal = bool(detectors._floor_overclaims(text[:MAX_CLAIM_CHARS]))
    backed = assessment.get("outcome") == "supported_within_scope" and _executed(assessment)
    return {"signal": signal, "unbacked": signal and not backed, "input_missing": False, "enforced": False,
            "truncated": len(text) > MAX_CLAIM_CHARS}


def review_observed(assessment: dict, claim: str = "", artifact: str = "", *, candidates=(), question_instances=()) -> dict:
    """The additive fields ``_reply`` puts in an assessment (``{}`` for none), computed from the review's own facts
    only, so a review reads the same with and without a record. Then, with a session frame, the events.
    ``claim``: the caller's claim; at a Stop with none, what the agent said as it stopped."""
    fields: dict = {}
    try:
        stop = _STOP.get()
        text = claim if isinstance(claim, str) and claim.strip() else (stop[1] if stop is not None else "")
        read = None if switched_off(OVERCLAIM) else overclaim(text, assessment)
        if read is not None:
            confidence = control_data.confidence(assessment.get("outcome") if assessment.get("outcome") in
                                                 control_data.OUTCOMES else "none", "unknown", "unknown", CANDIDATE,
                                                 control_data.read_confidence_table())
            fields["process"] = {"note": PROCESS_NOTE, "overclaim": read, "confidence": {
                key: confidence[key] for key in ("target", "available", "reason", "n", "correct")}}
            fields["reasons_advisory"] = ([{"code": OVERCLAIM_CODE, "stage": "advisory", "detail": OVERCLAIM_DETAIL,
                                            "enforced": False}] if read["unbacked"] else [])
        frame = _frame()
        if frame is not None:
            if stop is not None and question_instances:
                from g6.harness import behaviour_question, behaviour_runner

                completion = assessment.get("completion") or {}
                activities = completion.get("activities", [])
                owned = {one["check"] for one in activities if isinstance(one, behaviour_runner.Activity)
                         and one.owned_runs and all(one.owned_runs) and one.get("template") == "differential.v1"}
                candidates = [*candidates, *behaviour_question.differential_candidates(
                    frame.task, question_instances, [one for one in activities if one.get("check") in owned],
                    [one.get("check") for one in completion.get("open_questions", [])], owned_checks=owned)]
            _events(frame, assessment, text, read, stop, artifact, candidates)
    except Exception:  # noqa: BLE001 - an observation never fails or changes a review
        pass
    return fields


def _events(frame, assessment: dict, text: str, read: dict | None, stop, artifact: str, candidates=()) -> None:
    from g6.harness import question_transport, self_view

    boundary = frame.boundary
    artifact = artifact if isinstance(artifact, str) and len(artifact) == 64 else ""
    held = session_events(frame)
    view = self_view.self_view(held, clock=time.monotonic)
    viewed = _id(self_view.write(boundary, view, point="review", delivered="none", summary=""))
    outcome = assessment.get("outcome") if assessment.get("outcome") in control_data.OUTCOMES else "none"
    confidence, confidence_event = None, None
    family = {"codex": "codex", "claude_code": "claude"}.get(frame.client, "unknown")
    if not switched_off(METACOGNITION):
        confidence = control_data.confidence(outcome, boundary.phase, family, CANDIDATE,
                                             control_data.read_confidence_table())
        confidence_event = _id(_write(boundary, "confidence_assessed", confidence, artifact_sha256=artifact))
    typed = [e for e in held if e.data.get("session_id") is not None]
    opened = max((e.data["seq"] for e in typed if e.kind == "review_invoked"), default=-1)
    receipts = [e.event_id for e in typed if e.kind == "check_recorded" and e.data["seq"] > opened][-50:]
    if not switched_off(OVERCLAIM):
        row = dict(current_receipt_events=receipts, signal=bool(read and read["signal"]),
                   input_missing=read is None or bool(read.get("truncated")), enforced=False)
        if read is not None:
            row["claim_sha256"] = hashlib.sha256(text[:MAX_CLAIM_CHARS].encode("utf-8")).hexdigest()
        _write(boundary, "overclaim_observed", row, artifact_sha256=artifact)
    _fingerprints(frame, assessment, receipts, confidence_event, artifact)
    review = _REVIEW.get()
    if stop is not None:      # the first review after an answer supplies a fresh post-answer tree
        question_transport.checkpoint(boundary, stop[0], review.get("checkpoint") if review else None)
    competence = max((e for e in typed if e.kind == "competence_assessed"), key=lambda e: e.data["seq"], default=None)
    if competence is None or switched_off(UNCERTAINTY):
        return
    decided = decide(session_state(view), confidence, outcome,
                     admitted=_admitted(boundary, "uncertainty", artifact, family),
                     used=_load(stop[0]).get("used", 0) if stop is not None else 0,
                     continuable=stop is not None and _continuable(stop[0]), candidates=candidates)
    links = dict(competence_event=competence.event_id, confidence_event=confidence_event, self_view_event=viewed)
    if stop is None or not review or not review["event"]:
        control_data.write_decision(boundary, dict(decided, extra_continuations=0), **links)
        return
    prior = _load(stop[0])
    if prior.get("corrupt") is True:
        return  # Derived corruption is never staged or used to replace the kept bytes.
    if prior.get("pending") is True:
        _finish_decision(stop[0], prior, boundary, "expired")
    stop[2].update(review_event=review["event"], boundary=boundary, candidates=list(candidates), review=review)
    # Keep the decision pending until the producing step has a reply. An exception expires it with zero continuations.
    staged = _transition(StopState.CLEAR, "stage")
    _store(stop[0], {**prior, "action": decided["action"], "calibrated": decided["calibrated"], "needed": decided["needed"],
                    "used": prior.get("used", 0), "review_event": review["event"],
                    "pending": staged.target == StopState.PENDING.value,
                    "decided": decided, "links": links, "artifact": artifact, "decision_event": "",
                    "pre_checkpoint": review["checkpoint"]})


def decide(state: dict, confidence, outcome: str, *, admitted=None, used: int = 0, continuable: bool = False,
           candidates=()) -> dict:
    """The threshold's decision from a session state (``session_state`` of the self-view, or the same three values
    read one by one from the events: the result is the same), the confidence and the review's outcome.
    An ask needs both a mounted transport and a candidate the shared selector can choose."""
    from g6.harness import behaviour_question, question_transport

    contradiction = state["contradiction"] or outcome in ("defect_detected", "test_integrity_compromised")
    # The selector only ranks supplied candidates. A failed check never supplies a question by itself.
    sendable = question_transport.mounted() is not None and behaviour_question.select(candidates)[0] is not None
    decided = control_data.decision(confidence, state["outside_scope"], contradiction, admitted=admitted is not None,
                                    transport=sendable, used=used,
                                    continuable=continuable)
    if admitted is not None:
        decided["calibration_sha256"] = admitted.calibration_sha256
    return decided


def read_state(events) -> dict:
    """The same session state from per-decision reads of the typed events (what the self-view replaces): the latest
    competence, the open findings of admitted authority decisions, the latest mode and the latest action."""
    typed = sorted((e for e in events if e.data.get("session_id") is not None and e.data.get("w_version") == 1),
                   key=lambda e: e.data["seq"])
    scope, mode, action = "unknown", "unknown", "unknown"
    checks, findings, authorities = {}, {}, False
    for e in typed:
        data = e.data
        if e.kind == "competence_assessed":
            if data.get("reason") in ("unknown", "version_mismatch"):
                scope = "unknown"
            elif type(data.get("outside_scope")) is bool:
                scope = data["outside_scope"]
        elif e.kind == "mode_selected" and data.get("mode") in ("fast", "slow"):
            mode = data["mode"]
        elif e.kind == "control_decision" and data.get("action") in ("proceed", "slow", "advise", "ask", "defer",
                                                                     "cannot_complete"):
            action = data["action"]
        elif e.kind == "check_recorded" and data.get("completed") is True and data.get("verdict") in ("passed", "failed"):
            checks[e.event_id] = data
            if data["verdict"] == "passed" and data.get("side") == "patch":
                findings = {key: check for key, check in findings.items() if check != data.get("check_sha256")}
        elif e.kind == "authority_decision":
            authorities = True
            check = checks.get(data.get("patch_check_event"))
            if (check and check.get("check_sha256") == data.get("check_sha256") and check.get("side") == "patch"
                    and check["verdict"] == "failed" and data.get("admitted") is True
                    and data.get("disposition") == "finding"):
                findings[e.event_id] = data["check_sha256"]
    return {"outside_scope": scope, "contradiction": bool(findings) if authorities else False, "mode": mode,
            "last_action": action}


def _admission_record(boundary, signal: str, artifact: str, family: str):
    """Record the host's family-bound admission and retain its acknowledgement for consumers that read it back."""
    try:
        found = admission(signal)
        if found is None or found.family != family or family == "unknown":
            return None, None
        from g6.harness import signal_admission

        if not artifact:
            return None, None
        recorded = signal_admission.record(boundary, found, artifact_sha256=artifact)
        if recorded.status not in _STORED:
            return None, None
        return found, recorded
    except (ExecutionInterrupted, ContainmentFailure):
        raise
    except Exception:  # noqa: BLE001 - an unreadable admission admits nothing
        return None, None


def _admitted(boundary, signal: str, artifact: str, family: str):
    """A passing host admission, recorded before the decision that depends on it; rejected ones admit nothing."""
    found, _ = _admission_record(boundary, signal, artifact, family)
    return found if (found is not None and found.admitted is True and found.reason == "pass"
                     and found.signal == signal) else None


def _fingerprints(frame, assessment: dict, receipts: list[str], confidence_event, artifact: str) -> None:
    """One ``claim_fingerprint`` per requirement the report states a status for, with the alternatives and defeaters
    the kept inventory holds for it. A requirement the inventory gave no defeater is ``defeater_missing``: none is
    invented."""
    from g6.harness import precoding

    held = {}
    try:
        folder = precoding.session_folder(frame)
        for event in frame._events():
            if event.kind == "requirement_inventory":
                for row in (precoding.read(folder, event.data["inventory_sha256"]) or {}).get("requirements") or []:
                    held.setdefault(row.get("requirement_sha256"), row)
    except Exception:  # noqa: BLE001
        held = {}
    for req in (assessment.get("requirements") or [])[:MAX_CLAIMS]:
        if not isinstance(req, dict) or not isinstance(req.get("text"), str):
            continue
        kind = "preserve" if req.get("kind") == "preserve" else "requirement"
        ident = requirement_id(kind, req["text"])
        row = held.get(ident) or {}
        alternatives, defeaters = len(row.get("alternatives") or []), len(row.get("defeaters") or [])
        ran = any(isinstance(c, dict) and c.get("verdict") in ("passed", "failed") for c in req.get("checks") or [])
        status = "evidence_missing" if not ran else "bound" if defeaters else "defeater_missing"
        sources = receipts if ran else []
        claim = digest(["g6.claim.v1", ident, str(req.get("status"))])
        data = dict(claim_sha256=claim, source_events=sources, alternatives=alternatives, defeaters=defeaters,
                    fingerprint_sha256=digest(["g6.claim_fingerprint.v1", claim, sources, alternatives, defeaters,
                                               status]), status=status)
        if confidence_event:
            data["confidence_event"] = confidence_event
        _write(frame.boundary, "claim_fingerprint", data, artifact_sha256=artifact)


# --- stop or ask ------------------------------------------------------------------------------------------------------

class StopStateUnreadable(OSError):
    """The spent counters could not be read; never replace them with defaults."""


class StopState(str, Enum):
    CLEAR = "CLEAR"
    PENDING = "PENDING"
    COMMITTED = "COMMITTED"
    CLEANUP_OWED = "CLEANUP_OWED"
    UNKNOWN = "UNKNOWN"
    REFUSED = "REFUSED"
    CORRUPT = "CORRUPT"
    UNREAD = "UNREAD"


@dataclass(frozen=True)
class Transition:
    sources: frozenset[StopState]
    event: str
    target: str
    code: str = ""
    write: str = "nothing"
    spend: int = 0
    failure_delta: int = 0


_ALL = frozenset(StopState)
_RETRYABLE = _ALL - {StopState.REFUSED, StopState.CORRUPT}
# The approved table, with the lead's bounded-admission correction to T9.
# Dynamic targets (prior, recovered, gate, MAX) are resolved
# using persisted state and owned evidence at the named transition's site.
TRANSITIONS = {
    "T1": Transition(_ALL, "unlocked_error", "prior", "stop_step_error"),
    "T2": Transition(_ALL, "workspace_busy", "prior", "G6_E_LOOP_BUSY"),
    "T3": Transition(_ALL, "unread", "UNREAD", RECOVERY_UNKNOWN, "read_retry"),
    "T4": Transition(_ALL, "corrupt", "CORRUPT", RECOVERY_REFUSED),
    "T5": Transition(frozenset({StopState.REFUSED}), "evidence_present", "REFUSED", RECOVERY_REFUSED),
    "T6": Transition(frozenset({StopState.UNKNOWN, StopState.REFUSED, StopState.CLEANUP_OWED}),
                     "recovered", "CLEAR", write="reconciled"),
    "T7": Transition(_RETRYABLE, "definitive", "REFUSED", RECOVERY_REFUSED, "refused"),
    "T8": Transition(_RETRYABLE, "transient", "UNKNOWN", RECOVERY_UNKNOWN, "unknown"),
    "T9": Transition(_RETRYABLE, "owned_failure", "UNKNOWN_or_REFUSED_at_MAX", RECOVERY_UNKNOWN,
                     "unknown", failure_delta=1),
    "T10": Transition(frozenset({StopState.CLEAR}), "review_error", "CLEAR", "stop_step_error"),
    "T11": Transition(frozenset({StopState.CLEAR}), "stage", "PENDING", write="decision_fields"),
    "T12": Transition(frozenset({StopState.PENDING}), "no_continuation", "CLEAR", write="consumed_or_expired"),
    "T13": Transition(frozenset({StopState.PENDING}), "gate_stopped", "gate"),
    "T14": Transition(frozenset({StopState.PENDING}), "confirmed", "COMMITTED", write="decision_event", spend=1),
    "T15": Transition(frozenset({StopState.PENDING}), "unconfirmed", "prior", write="restore_then_classify"),
    "T16": Transition(frozenset({StopState.COMMITTED}), "after_commit_error", "CLEANUP_OWED", write="cleanup_error"),
    "T17": Transition(frozenset({StopState.CLEANUP_OWED}), "cleanup_retry", "recovered_or_CLEANUP_OWED"),
    "T18": Transition(_ALL, "base_exception", "propagate"),
    "T19": Transition(frozenset({StopState.REFUSED}), "operator_reconciled", "CLEAR", write="reconciled"),
}


def _state(state: dict, *, owed=False) -> StopState:
    if state.get("corrupt"):
        return StopState.CORRUPT
    if state.get("status") == RECOVERY_REFUSED:
        return StopState.REFUSED
    if state.get("cleanup_error") or owed:
        return StopState.CLEANUP_OWED
    if state.get("status") == RECOVERY_UNKNOWN:
        return StopState.UNKNOWN
    if state.get("pending"):
        return StopState.PENDING
    if state.get("decision_event"):
        return StopState.COMMITTED
    return StopState.CLEAR


def _transition(state: StopState, event: str) -> Transition:
    """Unlisted state/event pairs are unreachable and fail as programming errors."""
    for row in TRANSITIONS.values():
        if row.event == event and state in row.sources:
            return row
    raise RuntimeError(f"unreachable Stop transition: {state.value}/{event}")


def _stop_error(error, *, corrupt=False, exhausted=False, committed=False, review=False, unlocked=False) -> str:
    """The single Stop classification table (in precedence order).

    Committed outcome                         CONTINUE; retry only bookkeeping
    DEFINITIVE: admission/schema refusal      sticky question_recovery_refused
    DEFINITIVE: confirmed corrupt Stop state  sticky question_recovery_refused
    DEFINITIVE: bounded recovery exhaustion   sticky question_recovery_refused
    Transient recovery I/O / RecoveryUnknown   question_recovery_unknown (only T9 counts)
    Everything else                          nonsticky stop_step_error

    An unrelated review exception, even OSError, is not recovery I/O. Unread
    Stop counters have a separate capped read retry; its exhaustion never proves
    corruption. BaseException stop requests are never caught by this table.
    """
    from g6.harness.question_transport import RecoveryRefused, RecoveryUnknown

    if isinstance(error, (ExecutionInterrupted, ContainmentFailure)):
        raise error
    if unlocked:
        return _transition(StopState.CLEAR, "unlocked_error").code
    if committed:
        return _transition(StopState.COMMITTED, "after_commit_error").code
    if corrupt or exhausted or isinstance(error, RecoveryRefused):
        return _transition(StopState.CLEAR, "corrupt" if corrupt else "definitive").code
    if isinstance(error, RecoveryUnknown) or (isinstance(error, OSError) and not review):
        return _transition(StopState.CLEAR, "transient").code
    return _transition(StopState.CLEAR, "review_error").code


def _load(session: Path) -> dict:
    from g6.harness.question_transport import EvidenceCap, _decode_evidence, _evidence_bytes

    try:
        (Path(session) / (STATE + ".pending.tmp")).unlink(missing_ok=True)
    except OSError:
        pass  # Cleanup must never hide the durable state or reset its spent count.
    def corrupt(error):
        code = _stop_error(error, corrupt=True)
        return dict(used=control_data.MAX_EXTRA_CONTINUATIONS, pending=False,
                    status=RECOVERY_REFUSED if code == RECOVERY_REFUSED else RECOVERY_UNKNOWN,
                    recovery_failures=MAX_RECOVERY_FAILURES, corrupt=True)

    try:
        data = _evidence_bytes(Path(session) / STATE)
    except FileNotFoundError:
        return {}
    except EvidenceCap as exc:
        return corrupt(exc)
    except OSError as exc:
        raise StopStateUnreadable(_stop_error(exc)) from exc
    try:
        # Only decoding/schema failure proves corruption. An unrelated exception
        # from the read or subsequent housekeeping must reach the shared table.
        held = _decode_evidence(data)
        if (not isinstance(held, dict)
                or ("used" in held and (type(held["used"]) is not int or held["used"] < 0))
                or ("pending" in held and type(held["pending"]) is not bool)
                or ("recovery_failures" in held and (type(held["recovery_failures"]) is not int
                                                     or held["recovery_failures"] < 0))
                or ("status" in held and not isinstance(held["status"], str))):
            raise ValueError("invalid Stop state")
    except (ValueError, RecursionError, MemoryError, EvidenceCap) as exc:
        return corrupt(exc)
    try:
        (Path(session) / READ_RETRY).unlink(missing_ok=True)
    except OSError:
        pass
    return held


def _unreadable_stop_state(session: Path) -> str:
    """Bound retry accounting separately; unread counters never authorize a write.

    Exhaustion cannot establish corruption. Continue withholding authorization
    until a later Stop can read the original state, preserving every spent slot.
    """
    from g6.harness.question_transport import _decode_evidence, _evidence_bytes

    try:
        try:
            held = _decode_evidence(_evidence_bytes(session / READ_RETRY))
            failures = held.get("recovery_failures", MAX_RECOVERY_FAILURES)
            if type(failures) is not int or failures < 0:
                failures = MAX_RECOVERY_FAILURES
        except FileNotFoundError:
            failures = 0
        _store(session, {"recovery_failures": min(failures + 1, MAX_RECOVERY_FAILURES)}, name=READ_RETRY)
    except (ExecutionInterrupted, ContainmentFailure):
        raise
    except Exception:  # noqa: BLE001 - diagnostics cannot authorize overwriting unread counters
        pass
    return _transition(StopState.UNREAD, "unread").code


def _save(session: Path, state: dict, *, _name=STATE) -> bool:
    temporary = Path(session) / (_name + ".pending.tmp")
    try:
        Path(session).mkdir(parents=True, exist_ok=True, mode=0o700)
        data = json.dumps(state, sort_keys=True).encode("utf-8")
        with temporary.open("wb") as stream:
            if stream.write(data) != len(data):
                raise OSError("short Stop state write")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, Path(session) / _name)
        try:
            fd = os.open(Path(session), os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        except OSError:
            pass  # Directory fsync is unavailable on some platforms (Windows).
        return True
    except OSError:
        return False
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass  # Ignored/cleaned on the next load; never published as state.


def _continuable(session: Path) -> bool:
    """A continuation must fit both the blocking switch and the loop's existing repair allowance."""
    from g6.harness import completion_loop as loop
    from g6.harness.completion_defaults import blocking_enabled

    if not blocking_enabled() or switched_off(UNCERTAINTY):
        return False
    held = loop._load(Path(session))
    spent = held.get("check_repairs", 0) + sum(one.get("tree") is not None for one in held.get("rounds", []))
    return spent < loop.MAX_REPAIRS


def _finish_decision(session: Path, state: dict, boundary, status: str, *, continued=False, occurrence_id=None) -> str:
    """Write the final reply's continuation count, then consume or expire its review-bound pending state."""
    row = _transition(StopState.PENDING, "confirmed" if continued else "no_continuation")
    decided = dict(state.get("decided") or {}, extra_continuations=row.spend)
    links = {"competence_event": None, **state.get("links", {})}
    options = {"occurrence_id": occurrence_id} if occurrence_id is not None else {}
    # Stage the complete spent state before publishing a decision. A failed
    # state write cannot leave an event authorizing an unremembered continuation.
    state.update(pending=False, status=status, decision_event="", decided=decided)
    if not _store(session, state):
        from g6.harness.question_transport import RecoveryUnknown
        raise RecoveryUnknown(RECOVERY_UNKNOWN)
    from g6.harness.question_transport import RecoveryUnknown
    from g6.harness.workflow_boundary import EventBoundary

    def read_back(expected):
        return next((row.event_id for row in boundary.record.events(task=boundary.task)
                     if row.kind == "control_decision" and row.event_id == expected
                     and row.data.get("extra_continuations") == decided["extra_continuations"]
                     and row.data.get("action") == decided["action"]), None)

    event = None
    try:
        receipt = _id(control_data.write_decision(boundary, decided, **links, **options)) if boundary else None
        if receipt and isinstance(boundary, EventBoundary):
            # A native writer receipt alone cannot commit the spend. Read back
            # the exact decision from the durable ledger, including its count.
            event = read_back(receipt)
        else:
            event = receipt  # Observer-only Python boundaries have no durable ledger.
    finally:
        if (not event and sys.exception() is not None and isinstance(boundary, EventBoundary)
                and occurrence_id is not None):
            # A stop signal may arrive after ledger publication but before the
            # writer returns its receipt. Look up this exact preallocated event,
            # so finally-cleanup never rolls back a decision already published.
            try:
                from g6.harness.workflow.record import event_id
                expected = event_id(boundary.run, "control_decision", occurrence_id)
                event = read_back(expected)
            except (ExecutionInterrupted, ContainmentFailure):
                raise
            except Exception:  # noqa: BLE001 - an unavailable receipt cannot establish publication
                pass
        state["decision_event"] = event or ""
        interrupted = sys.exception()
        try:
            if not _store(session, state):
                raise RecoveryUnknown(RECOVERY_UNKNOWN)
        except (ExecutionInterrupted, ContainmentFailure):
            raise
        except Exception as exc:  # noqa: BLE001 - a confirmed decision's acknowledgement cannot revoke its spend
            if event:
                _post_spend_error(session, exc, committed_state=state)
            elif interrupted is not None and not isinstance(interrupted, Exception):
                _stop_error(exc)  # An observer error cannot replace the propagating stop signal.
            else:
                raise
    if continued and not event:
        # A missing WriteResult is the typed writer's ordinary failure mode.
        # The caller restores the staged counters before classifying this error.
        raise RecoveryUnknown(_stop_error(RecoveryUnknown(RECOVERY_UNKNOWN)))
    return event or ""


def _recovery_failure(session: Path, *, error, owned=False) -> str:
    """Record T7/T8/T9; locked admission and recovery attempts have a bound."""
    try:
        state = _load(session)
    except (ExecutionInterrupted, ContainmentFailure):
        raise
    except Exception as exc:  # noqa: BLE001 - never replace unread or unrelated state with defaults
        return (_unreadable_stop_state(session) if isinstance(exc, StopStateUnreadable)
                else _stop_error(exc))
    current = _state(state)
    if current == StopState.CORRUPT:
        return _transition(current, "corrupt").code
    code = _stop_error(error)
    if current == StopState.REFUSED:
        return _transition(current, "evidence_present").code
    if code not in (RECOVERY_REFUSED, RECOVERY_UNKNOWN):
        return code
    event = "definitive" if code == RECOVERY_REFUSED else "owned_failure" if owned else "transient"
    row = _transition(current, event)
    failures = state.get("recovery_failures", 0)
    if type(failures) is not int or failures < 0:
        return _stop_error(error, corrupt=True)
    failures = min(failures + row.failure_delta, MAX_RECOVERY_FAILURES)
    code = (_stop_error(error, exhausted=True) if row.failure_delta and failures == MAX_RECOVERY_FAILURES
            else row.code)
    state.setdefault("used", 0)
    if current == StopState.CLEANUP_OWED and state.get("decision_event"):
        # T17 cannot revoke a committed decision, even when its cleanup fails.
        state["cleanup_error"] = code
        if code == RECOVERY_REFUSED:
            state["status"] = RECOVERY_REFUSED
    else:
        state["status"] = RECOVERY_REFUSED if code == RECOVERY_REFUSED else RECOVERY_UNKNOWN
        if code == RECOVERY_REFUSED:
            state.update(pending=False, decision_event="")
    state["recovery_failures"] = failures
    if not _store(session, state):
        return _stop_error(OSError("Stop retry state was not stored"))
    return code


def _recovery_code(session: Path, error, *, review=False, owned=False) -> str:
    """Apply the table, persisting only recovery I/O and definitive evidence."""
    stop = _STOP.get()
    if not review and stop is not None and stop[0] == Path(session):
        stop[2]["stop_error"] = True  # Do not expire/publish a failed step's pending decision.
    code = _stop_error(error, review=review)
    if isinstance(error, StopStateUnreadable):
        return _unreadable_stop_state(Path(session))
    if code in (RECOVERY_UNKNOWN, RECOVERY_REFUSED):
        return _recovery_failure(Path(session), error=error, owned=owned)
    return code


def _recovery_step(session: Path, step, error, *, review=False):
    """Never-crash Stop envelope; unrelated errors cannot write recovery state."""
    try:
        code = _recovery_code(Path(session), error, review=review)
    except (ExecutionInterrupted, ContainmentFailure):
        raise
    except Exception as exc:  # noqa: BLE001 - even a failure to record recovery cannot escape Stop
        code = _stop_error(exc)
    return _gated(step, code)


def _gated(step, code, *, pending=False):
    """The gate decides the reply code while leaving the review report intact."""
    from g6.harness.completion_loop import STOP

    if not code:
        return step
    if pending:
        _transition(StopState.PENDING, "gate_stopped")
        stop = _STOP.get()
        if stop is not None:
            stop[2]["stop_error"] = True  # T13's gate owns the pending outcome, not expiry.
    if step.text or step.note:
        # A report can have no note: expose retry guidance there too on the
        # first unknown Stop, just as the pre-review gate does on later Stops.
        note = step.note
        if code == RECOVERY_UNKNOWN and not note:
            note = _stop_note(code)
        return replace(step, action=STOP, code=code, note=note, gate=_stop_note(code))
    return replace(step, action=STOP, code=code, note=_stop_note(code))


def _stop_note(code: str) -> str:
    return {RECOVERY_UNKNOWN: "Question recovery is temporarily unknown; check access to the session's "
                             "question recovery files and receipt ledger, then retry Stop.",
            RECOVERY_REFUSED: "Archive the session and reconcile question recovery evidence before retrying."}.get(
                code, "The Stop step failed internally; retry Stop.")


def _post_spend_error(session: Path, error, *, committed_state=None) -> str:
    """Record pending bookkeeping without changing the committed status or spend."""
    code = _stop_error(error, committed=True)
    if _HELD.get() != Path(session).resolve():
        return _stop_error(error)  # Direct callers must observe their skipped write.
    try:
        state = dict(committed_state) if committed_state is not None else _load(Path(session))
        if state.get("decision_event"):
            row = _transition(StopState.COMMITTED, "after_commit_error")
            state[row.write] = _stop_error(error)
            if not _store(Path(session), state):
                raise OSError("Stop cleanup state was not stored")
        else:
            return _stop_error(error)
    except (ExecutionInterrupted, ContainmentFailure):
        raise
    except Exception as exc:  # noqa: BLE001 - return the recorder's failure, never silently skip it
        return _stop_error(exc)
    return code


def _question_recovery_refused(session: Path) -> str:
    try:
        return _question_recovery_check(session)
    except (ExecutionInterrupted, ContainmentFailure):
        raise
    except Exception as exc:  # noqa: BLE001 - classification applies to the gate's own errors too
        return _recovery_code(Path(session), exc)


def _question_recovery_check(session: Path) -> str:
    """Admit before decision writes; retry owned recovery within a durable bound.

    Only definitive refusal (or exhausted retries) is sticky until the documented
    operator step. A transient error preserves evidence and every spent counter.
    """
    from g6.harness import question_transport

    recovering = False
    try:
        session = Path(session)
        state = _load(session)
        if state.get("corrupt") is True:
            return _stop_error(None, corrupt=True)
        if state.get("cleanup_error"):
            _transition(StopState.CLEANUP_OWED, "cleanup_retry")
        path = session / question_transport.SLOTS
        with question_transport.recovery_lock():
            # A sidecar read is a typed transient, not an owned recovery attempt.
            # Keep the existing bound for an untyped inventory-seam failure.
            try:
                held = question_transport.owned_by("inventory", path, None)
            except question_transport.RecoveryUnknown:
                raise
            except (ExecutionInterrupted, ContainmentFailure):
                raise
            except OSError:
                recovering = True
                raise
            if held["primary_error"]:
                raise OSError("unreadable question primary")
            if state.get("status") == RECOVERY_REFUSED:
                question_transport._promote_owed(path, held["intent"])
                held = question_transport.owned_by("inventory", path, None)
            # T6/T17: repay the checkpoint before any clearing or review read.
            if held["state"].get("owed_answer"):
                recovering = True
                question_transport.merge_owed_answer(session)
                held = question_transport.owned_by("inventory", path, None)
                recovering = False
            if state.get("status") == RECOVERY_REFUSED and held["present"]:
                # Repay debt before an operator can remove reconciled sidecars.
                # Refusal and its consumed decision remain sticky (F2).
                return _transition(StopState.REFUSED, "evidence_present").code
            if held["intent"] is not None or held["marker"] is not None or held["state"]["mid_write"]:
                recovering = True
                question_transport._open_slots(session, stop=True)
                if question_transport._blocked_recovery(path):
                    raise question_transport.RecoveryUnknown(RECOVERY_UNKNOWN)
                # Start replay can have copied a write-ahead answer into .state.
                # Merge before clearing cleanup_error or reading the checkpoint.
                question_transport.merge_owed_answer(session)
                recovering = False
        if (state.get("status") in (RECOVERY_REFUSED, RECOVERY_UNKNOWN)
                or state.get("recovery_failures") or state.get("cleanup_error")):
            if state.get("status") == RECOVERY_REFUSED:
                _transition(StopState.REFUSED, "operator_reconciled")
            else:
                _transition(StopState.CLEANUP_OWED if state.get("cleanup_error") else StopState.UNKNOWN, "recovered")
            state.update(status="reconciled", recovery_failures=0)
            if not state.get("review_event"):
                state["pending"] = False
            state.pop("cleanup_error", None)
            if not _store(session, state):
                raise OSError("Stop recovery state was not stored")
        return ""
    except (ExecutionInterrupted, ContainmentFailure):
        raise
    except Exception as exc:  # noqa: BLE001 - the shared table owns every failure class
        return _recovery_code(session, exc, owned=recovering and not isinstance(
            exc, question_transport.OwedWriteFailed))


def gate(session: Path) -> str:
    """Pre-review gate, including the state read, entirely inside the session lock."""
    from g6.harness import question_transport

    try:
        state = _load(Path(session))
        if (state.get("status") in (RECOVERY_REFUSED, RECOVERY_UNKNOWN) or state.get("cleanup_error")
                or question_transport.has_owed_answer(Path(session))):
            return _question_recovery_refused(Path(session))
        return ""
    except (ExecutionInterrupted, ContainmentFailure):
        raise
    except Exception as exc:  # noqa: BLE001 - the state read is part of the locked gate
        try:
            return _recovery_code(Path(session), exc)
        except (ExecutionInterrupted, ContainmentFailure):
            raise
        except Exception as secondary:  # noqa: BLE001 - recording cannot escape the Stop envelope
            return _stop_error(secondary)


def stop_or_ask(session, step):
    """After a Stop step that reviewed: an admitted ``ask`` or ``defer`` continues the stop once, inside the loop's
    own repair limit; everything else, and every second time, returns ``step`` as it is. An uncalibrated decision is
    advice: it never continues or blocks a stop. A decision is read once, by the step whose review made it."""
    try:
        from g6.harness import completion_loop as loop, question_transport
        state = _load(Path(session))
        stop = _STOP.get()
        owner = stop[2] if stop is not None and stop[0] == Path(session) else {}
        # An eligible first ask reaches dispatch's admission gate. All paths
        # that would otherwise consume/expire a decision must check here too.
        asking = (state.get("pending") is True and state.get("action") == "ask"
                  and bool(state.get("review_event")) and state["review_event"] == owner.get("review_event")
                  and state.get("calibrated") is True and type(state.get("used")) is int
                  and state["used"] < control_data.MAX_EXTRA_CONTINUATIONS and _continuable(Path(session)))
        if (step.action == loop.STOP and (not asking or state.get("status") in (RECOVERY_REFUSED, RECOVERY_UNKNOWN))
                and (code := _question_recovery_refused(Path(session)))):
            return _gated(step, code, pending=state.get("pending") is True)
        if state.get("pending") is not True:
            return step
        if not state.get("review_event") or state["review_event"] != owner.get("review_event"):
            state.update(pending=False, status="expired")
            _store(Path(session), state)
            return step
        if (step.action != loop.STOP or state.get("action") not in ("ask", "defer")
                or state.get("calibrated") is not True or type(state.get("used")) is not int
                or state["used"] >= control_data.MAX_EXTRA_CONTINUATIONS):
            _finish_decision(Path(session), state, owner.get("boundary"), "consumed")
            return step
        if not _continuable(Path(session)):
            state["action"] = state["decided"]["action"] = "cannot_complete"
            _finish_decision(Path(session), state, owner.get("boundary"), "consumed")
            return step
        def finish(sendable, *, occurrence_id=None):
            # Recovery refusal never reaches this continuation callback.
            held = loop._load(Path(session))
            prior_state = dict(state, decided=dict(state.get("decided") or {}))
            previous = {}
            for name in ("state.json.new", "state.sha256.new", "state.json", "state.sha256", STATE):
                try:
                    previous[name] = (Path(session) / name).read_bytes()
                except FileNotFoundError:
                    previous[name] = None
            completed = False
            try:
                confirmation = _transition(StopState.PENDING, "confirmed")
                held["check_repairs"] = held.get("check_repairs", 0) + confirmation.spend
                for key in ("done", "reviewed", "started"):
                    held.pop(key, None)
                loop._save(Path(session), held)
                state["used"] += confirmation.spend
                if state["action"] == "ask" and not sendable:
                    state["action"] = state["decided"]["action"] = "defer"
                event = _finish_decision(Path(session), state, owner.get("boundary"), "consumed", continued=True,
                                         occurrence_id=occurrence_id)
                completed = bool(event)
                return event
            finally:
                # Stop signals propagate after cleanup. Once the decision was
                # published, its spend stands even if acknowledgement failed.
                if not completed and not state.get("decision_event"):
                    interrupted = sys.exception()
                    if interrupted is not None and not isinstance(interrupted, Exception):
                        _transition(StopState.PENDING, "base_exception")
                    _transition(StopState.PENDING, "unconfirmed")
                    state.clear()
                    state.update(prior_state)
                    try:
                        for name, data in previous.items():
                            path = Path(session) / name
                            if name == STATE:
                                _store(session, data)
                            elif data is None:
                                path.unlink(missing_ok=True)
                            elif not path.exists() or path.read_bytes() != data:
                                question_transport._atomic_slot_file(path, data)
                    except (ExecutionInterrupted, ContainmentFailure):
                        raise
                    except Exception:
                        if interrupted is None or isinstance(interrupted, Exception):
                            raise

        if state["action"] == "ask":
            try:
                result = _ask(Path(session), state, owner, before_dispatch=finish)
                if result is not None and result.result in (RECOVERY_REFUSED, RECOVERY_UNKNOWN):
                    error_type = (question_transport.RecoveryRefused if result.result == RECOVERY_REFUSED
                                  else question_transport.RecoveryUnknown)
                    # Dispatch also returns refusal from failed-start cleanup.
                    # Let the confirmed-decision guard below record cleanup_error.
                    raise error_type(result.result)
            except Exception as exc:  # noqa: BLE001 - committed outcomes survive every bookkeeping error
                if state.get("decision_event") and state.get("pending") is False:
                    _post_spend_error(Path(session), exc)
                else:
                    return _recovery_step(Path(session), step, exc)
        if state.get("pending") is True:
            if code := _question_recovery_refused(Path(session)):
                return _gated(step, code, pending=True)
            finish(False)  # no selected question, frame or checkpoint reached dispatch: only a deferral
        needed = state.get("needed") if state.get("needed") in control_data.NEEDED else "unknown"
        return loop.Step(loop.CONTINUE, CONTINUE_TEXT.format(needed=needed.replace("_", " ")))
    except Exception as exc:  # noqa: BLE001 - the Stop hook must never raise or authorize an uncertain continuation
        return _recovery_step(Path(session), step, exc)


def _ask(session: Path, state: dict, owner: dict, *, before_dispatch):
    """Send only the shared selector's question, with the tree as it stands when asking."""
    frame = _frame()
    if frame is None:
        return
    from g6.harness import completion_loop, question_transport
    from g6.harness.workflow.record import event_id

    review = owner["review"]
    checkpoint = completion_loop._patch_now(review["root"], review["base"])
    if not checkpoint:
        return
    # Name the decision before either write, but append it only once reservation and dispatch are durable.
    # The typed writer derives this same id from the occurrence, even though the decision is appended later.
    occurrence = digest(["g6.control.ask.v1", frame.boundary.session_id, state["review_event"]])
    candidate_event = event_id(getattr(frame.boundary, "run", ""), "control_decision", occurrence)

    def record(sendable):
        return before_dispatch(sendable, occurrence_id=occurrence if sendable else None)

    return question_transport.ask_selected(frame.boundary, session, owner.get("candidates", []),
                                           artifact=state["artifact"], candidate_event=candidate_event,
                                           pre_checkpoint_sha256=checkpoint, _before_dispatch=record)


# --- diagnosis: predict, then one discriminator, then read it -----------------------------------------------------------

def diagnosis(root, task: str, base: str, assessment: dict, *, deadline: float, clock=time.monotonic) -> dict:
    """W2 step 10 for the review that just ran. Hypotheses come from ``diagnose.diagnose`` (at most three are taken
    up). A hypothesis whose discriminator's result this review already holds gets no prediction: recording one now
    would be after the fact. Otherwise its competing predictions are recorded first; then, for a failing accepted
    check with no base-commit run, one confined base run of that check (at most 30 seconds, inside the review's own
    time) is the discriminator, and its result is written as ``check_observed`` and read by ``diagnose.reassess``.
    Returns what was done, for the caller's own record; it changes nothing in ``assessment``."""
    done = {"status": "off", "predicted": [], "observed": [], "results": {}}
    try:
        frame = _frame()
        if switched_off(DIAGNOSIS) or frame is None or not isinstance(assessment, dict):
            return done
        from g6.harness.workflow import diagnose as rules
        from g6.harness.workflow.obstacle import stated_outcome
        from g6.harness.workflow.record import now

        boundary = frame.boundary
        record, task_id = boundary.record, boundary.task
        events = record.events(task=task_id)
        found = rules.diagnose(events, assessment=assessment, outcome=stated_outcome({"goal": task}, (), task_id))
        done["status"] = found.status
        at_base = rules._at_base(assessment)
        ran = False
        for hypothesis in found.hypotheses[:MAX_HYPOTHESES]:
            failing = _failing_checks(assessment, hypothesis)
            if hypothesis.why_code == "accepted_check_blocks" and any(check in at_base for check in failing):
                continue      # the base run is already known: a prediction now would be post hoc
            recorded = any(e.kind == "prediction" and e.data.get("hypothesis") == hypothesis.id for e in events)
            if not recorded:
                # In the session's own run, so the self-view counts them (its rows are scoped to that task and run).
                if not rules.record_predictions(record, task_id, hypothesis, at=now(), run=boundary.run):
                    continue  # the record did not take the prediction: nothing is recorded, nothing is run
                done["predicted"].append(hypothesis.id)
            hashed = hashlib.sha256(hypothesis.id.encode("utf-8")).hexdigest()
            if (hypothesis.why_code != "accepted_check_blocks" or ran or not failing or deadline - clock() < 5
                    or any(e.kind == "check_observed" and e.data.get("hypothesis") == hashed for e in frame._events())):
                continue      # not this rule's check, no time for it, or its one discriminator already ran
            ran = True     # one discriminator for a review, whatever it shows
            try:
                result, receipt = base_runner(Path(root), base, failing[:1], min(DISCRIMINATOR_S, deadline - clock()))
            except Exception:  # noqa: BLE001 - refused or failed: nothing was observed, the predictions stay open
                continue
            observed = observe(frame, hypothesis.id, hypothesis.check["observable"],
                               result if result in ("passes", "fails") else "unknown", receipt=receipt)
            if observed is not None:
                done["observed"].append(hypothesis.id)
                done["results"][hypothesis.id] = reassess(frame, hypothesis.id)
    except Exception:  # noqa: BLE001 - a diagnosis never fails or changes the review
        pass
    return done


def _failing_checks(assessment: dict, hypothesis) -> list[str]:
    wanted = getattr(hypothesis.obstacle, "requirement", "")
    return [str(c.get("id")) for req in assessment.get("requirements") or [] if isinstance(req, dict)
            and str(req.get("id", ""))[:200] == wanted for c in req.get("checks") or []
            if isinstance(c, dict) and c.get("verdict") == "failed"]


def observe(frame, hypothesis_id: str, observable: str, result: str, *, receipt: str | None = None):
    """One ``check_observed``: the hypothesis as the SHA-256 of its recorded 32-character id, the observable in the
    registry's spelling. The event id, or None when it was not stored."""
    data = dict(hypothesis=hashlib.sha256(hypothesis_id.encode("utf-8")).hexdigest(),
                observable=_OBSERVABLES.get(observable, observable), result=result)
    if receipt:
        data["receipt_event"] = receipt
    return _id(_write(frame.boundary, "check_observed", data))


def reassess(frame, hypothesis_id: str) -> str:
    """``diagnose.reassess`` over this session's ``check_observed`` rows for the hypothesis, given back in the
    spellings ``diagnose`` wrote its predictions in (the typed rows keep the registry's)."""
    from g6.harness.workflow import diagnose as rules
    from g6.harness.workflow.record import now

    back = {registry: spelled for spelled, registry in _OBSERVABLES.items()}
    hashed = hashlib.sha256(hypothesis_id.encode("utf-8")).hexdigest()
    later = [replace(e, data={**e.data, "observable": back.get(e.data.get("observable"), e.data.get("observable"))})
             for e in frame._events() if e.kind == "check_observed" and e.data.get("hypothesis") == hashed
             and e.data.get("result") != "unknown"]
    return rules.reassess(frame.boundary.record, frame.boundary.task, hypothesis_id, later, at=now(),
                          run=frame.boundary.run)


def lines(assessment: dict) -> list[str]:
    """What a Stop's report says of the advisory reasons: nothing when there is none."""
    found = [one for one in assessment.get("reasons_advisory") or [] if isinstance(one, dict)]
    if not found:
        return []
    return ["Process notes (advisory; they change no outcome):",
            *(f"- {one.get('code')}: {one.get('detail')}" for one in found)]
