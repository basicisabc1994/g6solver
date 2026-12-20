# SPDX-License-Identifier: Apache-2.0
"""One step of the design mission at the door: ``g6_invoke("algorithm_design", "autonomous_step", ...)``.

The calling agent writes the candidate; G6 writes no code. ``CallerProposal`` is the mission's engineer, and its one
proposal is the caller's candidate. The step is the mission's own bounded loop (``autonomous.run_agent``): the frozen
tests run on the repository as it is (the baseline, confined and receipted), then on the candidate as a mutant on a
copy (confined, never receipted, never installed), then the coding gate reads a pass. Every run asks for an operating
system boundary, so a run none would confine is refused before it starts (``G6_E_ISOLATION_UNAVAILABLE``), whatever the
person allowed.

The approval a mission's runs need is, at this door, the person's allowance of this sensitive op
(``G6_MCP_SENSITIVE``): ``Allowance`` answers ``run_approver`` as the operator's queue does, bound to the mission's
fingerprint, and the reply names it as the approver. The repair ladder spans calls: the mission's ledger under the G6
home holds every candidate a step of this fingerprint ran, so a candidate run before is refused, and so is a step past
``max_attempts``, before anything runs. A reply is a pass (``qualified-draft`` at most), a counterexample with what the
next repair should address, or a refusal, with the stop state.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import re
from typing import Any
from urllib.parse import unquote

from g6.algorithm_design import autonomous, codes
from g6.algorithm_design.autonomous import (
    AgentBrief, AgentReport, ApprovalRef, DesignMission, PatchProposal, RepoTestsRunner, TestObservation, run_agent,
)
from g6.core.errors import ISOLATION_UNAVAILABLE
from g6.context.redact import mask_paths
from g6.core.ledger import ChainLedger, LedgerError, digest
from g6.operator.queue import APPROVAL_MISMATCH, QueueError

#: Who approved a step's runs: the person, by allowing this sensitive op on their server.
APPROVER = "allowance:algorithm_design.autonomous_step"


def _reply_text(text: str) -> str:
    """Mask exactly, then withhold the whole diagnostic if any rooted path text remains."""
    masked = mask_paths(text)
    view = masked
    for _ in range(3):  # raw and two decoded views, as in the investigator's residual-path rule
        if re.search(r"[A-Za-z]:[/\\]|~[/\\]|(?<![\w>])[/\\]", view):
            return ""
        view = unquote(view)
    return masked


def _isolation_detail(text: str) -> str:
    return _reply_text(text)[:300]


def _reply_fields(value: Any) -> Any:
    """Apply the same fail-closed path policy to every string in the reply, including observation fields."""
    if isinstance(value, str):
        return _reply_text(value)
    if isinstance(value, dict):
        return {_reply_fields(key): _reply_fields(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_reply_fields(item) for item in value]
    return value


class CallerProposal:
    """The engineer of a step: its one proposal is the calling agent's candidate; after it, it proposes nothing."""

    def __init__(self, proposal: PatchProposal) -> None:
        self.proposal = proposal
        self.briefs: list[AgentBrief] = []

    def unavailable(self) -> str:
        return ""

    def propose(self, brief: AgentBrief) -> PatchProposal | None:
        self.briefs.append(brief)
        return self.proposal if len(self.briefs) == 1 else None


class Allowance:
    """The approval of a step's runs at the door: the person's allowance of the op, bound to the mission's fingerprint,
    in the shape of ``ActionQueue.run_approver``; nothing is stored."""

    def __init__(self, binding: str) -> None:
        self.binding = binding

    def run_approver(self, venture_id: str, action_id: str, *, binding: str) -> str:
        if binding != self.binding:
            raise QueueError(f"[{APPROVAL_MISMATCH}] this allowance was given for another mission, not this one")
        return APPROVER


class ConfinedRunner(RepoTestsRunner):
    """``RepoTestsRunner``, noting when a run was refused because no boundary would confine it."""

    unconfined = ""

    def _noted(self, call: Any, *args: Any, **kwargs: Any) -> TestObservation:
        try:
            return call(*args, **kwargs)
        except Exception as exc:
            if getattr(exc, "code", "") == ISOLATION_UNAVAILABLE:
                self.unconfined = _isolation_detail(str(exc)) or "isolation unavailable"
            raise

    def baseline(self, *, tests: tuple[str, ...], timeout_s: int) -> TestObservation:
        return self._noted(super().baseline, tests=tests, timeout_s=timeout_s)

    def run(self, source: str, *, expected_path: str, tests: tuple[str, ...], timeout_s: int) -> TestObservation:
        return self._noted(super().run, source, expected_path=expected_path, tests=tests, timeout_s=timeout_s)


#: The runner a step builds (``mission, *, queue``); a test may stand one in.
RUNNER: Any = ConfinedRunner


@dataclass(frozen=True)
class Step:
    state: str
    code: str
    message: str
    body: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "message", _reply_text(self.message))
        object.__setattr__(self, "body", _reply_fields(self.body))


def _ran_before(ledger: ChainLedger, fingerprint: str) -> list[str]:
    """The candidates earlier steps of this mission ran, in order, from the mission ledger's own entries."""
    runs: set[str] = set()
    attempts: set[str] = set()
    ran: list[str] = []
    try:
        entries = ledger.entries()
    except (RecursionError, MemoryError):
        raise LedgerError("a JSON record exceeds decoder limits") from None
    unstarted = {e["id"] for e in entries if e.get("kind") == "refusal"
                 and e.get("body", {}).get("started") is False
                 and e["body"].get("code") == ISOLATION_UNAVAILABLE}
    for entry in entries:
        run = str(entry.get("id", "")).partition(":")[0]
        body = entry.get("body") if isinstance(entry.get("body"), dict) else {}
        if entry.get("kind") == "mission" and body.get("mission") == fingerprint:
            runs.add(run)
        elif (entry.get("kind") in ("attempt", "observation") and run in runs
              and body.get("patch_digest") and entry["id"] not in attempts and entry["id"] not in unstarted):
            # Old ledgers only have observations. New ones claim the same run-i before entering the runner;
            # its later observation is not a second attempt.
            attempts.add(entry["id"])
            ran.append(str(body["patch_digest"]))
    return ran


def _seen(o: TestObservation) -> dict[str, Any]:
    return {"verdict": o.verdict, "completed": o.completed, "isolated": o.isolated, "backend": o.backend,
            "network": o.network, "failed_tests": list(o.failed_tests), "receipt": o.receipt,
            "candidate_digest": o.candidate_digest}


def _stop(state: str, reason: str, used: int, mission: DesignMission) -> dict[str, Any]:
    return {"state": state, "reason": reason, "attempts_used": used, "max_attempts": mission.max_attempts,
            "remaining_attempts": max(0, mission.max_attempts - used)}


def _refused(code: str, why: str, mission: DesignMission, candidate: PatchProposal, used: int) -> Step:
    return Step("blocked-escalated", code, f"autonomous_step refused: {why}; nothing ran",
                {"outcome": "refused", "reason": why, "stop": _stop("stopped", why, used, mission), "next_repair": None,
                 "mission_fingerprint": mission.fingerprint, "candidate_digest": candidate.fingerprint,
                 "observations": [], "installed": False})


def run(mission: DesignMission, candidate: PatchProposal) -> Step:
    """One step: the caller's ``candidate`` through the mission's confined test, check and repair ladder."""
    mission = replace(mission, approval=ApprovalRef("allowance", APPROVER))
    try:
        book: ChainLedger | None = autonomous._ledger(None)
        before = _ran_before(book, mission.fingerprint)
    except (LedgerError, RecursionError, MemoryError):
        book, before = None, []                    # run_agent reopens it and ends the step as ledger_conflict
    if len(before) >= mission.max_attempts:
        return _refused(codes.REPAIR_LIMIT, f"this mission's {mission.max_attempts} attempts are used", mission,
                        candidate, len(before))
    legacy = digest({"path": candidate.path, "source_sha256": autonomous._sha(candidate.source)})
    if candidate.fingerprint != "unknown" and (candidate.fingerprint in before or legacy in before):
        return _refused(codes.CANDIDATE_REPEATED, "this candidate already ran for this mission; send a different one",
                        mission, candidate, len(before))
    allowance = Allowance(mission.fingerprint)
    try:
        runner = RUNNER(mission, queue=allowance)
    except (ValueError, PermissionError) as exc:      # the repository, the pinned files or the tests do not check out
        return _refused(codes.INPUT_INVALID, str(exc)[:300], mission, candidate, len(before))
    engineer = CallerProposal(candidate)
    report = run_agent(mission, engineer, runner, queue=allowance, ledger=book)
    return _read(report, mission, candidate, engineer, len(before), getattr(runner, "unconfined", ""))


def _read(report: AgentReport, mission: DesignMission, candidate: PatchProposal, engineer: CallerProposal,
          before: int, unconfined: str) -> Step:
    tried = len(report.observations) > 1           # the baseline is first; a candidate's run follows it
    used = before + report.candidate_attempts
    last = report.observations[-1] if tried else None
    body: dict[str, Any] = {
        "run_id": report.run_id, "approved_by": report.approved_by, "mission_fingerprint": mission.fingerprint,
        "candidate_digest": candidate.fingerprint, "chosen_algorithm": report.chosen_algorithm,
        "gate_verdict": report.gate_verdict, "observations": [_seen(o) for o in report.observations],
        "receipts": list(report.receipts), "audit_head": report.audit_head, "unknowns": list(report.unknowns),
        "impact": list(report.impact), "preservation_obligations": list(report.preservation_obligations),
        "architecture_obligations": list(report.architecture_obligations), "installed": False, "next_repair": None}
    if unconfined:
        detail = _isolation_detail(unconfined)
        message = "autonomous_step refused: " + (detail or "isolation unavailable")
        return Step("blocked-escalated", ISOLATION_UNAVAILABLE, message,
                    {**body, "outcome": "refused", "reason": "isolation_unavailable",
                     "stop": _stop("stopped", "isolation_unavailable", used, mission)})
    if report.completion_state == "qualified-draft":
        return Step("qualified-draft", codes.CANDIDATE_PASSED,
                    "the candidate passed the frozen tests in a confined run: a draft for a person's review, not "
                    "installed and not a proof", {**body, "outcome": "pass", "reason": report.reason,
                                                   "stop": _stop("stopped", report.reason, used, mission)})
    if last is not None and last.verdict == "failed" and report.reason in ("agent_exhausted_options",
                                                                           "repair_attempt_limit"):
        brief = engineer.briefs[0]
        remaining = mission.max_attempts - used
        repair = {"failed_tests": list(last.failed_tests), "failure_excerpt": last.log_excerpt[-1200:],
                  "approved_algorithms": list(brief.approved_algorithms),
                  "preservation_checks": list(brief.preservation_checks), "proof_gaps": list(brief.proof_gaps)}
        why = "candidate_failed_frozen_tests"
        return Step("blocked-escalated", codes.COUNTEREXAMPLE,
                    f"the candidate failed {len(last.failed_tests)} frozen test(s) in a confined run; next_repair says "
                    "what the next candidate must address",
                    {**body, "outcome": "counterexample", "reason": why, "next_repair": repair,
                     "stop": _stop("continue" if remaining > 0 else "stopped", why, used, mission)})
    return Step("blocked-escalated", report.code or codes.INPUT_INVALID, f"autonomous_step stopped: {report.reason}",
                {**body, "outcome": "refused", "reason": report.reason,
                 "stop": _stop("stopped", report.reason, used, mission)})


__all__ = ["APPROVER", "Allowance", "CallerProposal", "ConfinedRunner", "RUNNER", "Step", "run"]
