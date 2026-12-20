# SPDX-License-Identifier: Apache-2.0
"""Between-round improvement: draft proposals, gate records and activation records (W4c).

Draft-only (owner ruling, 2026-12-05). This module proposes a candidate profile, runs the existing held-out gate on
it, and records what a person did on the existing approval surface (``g6.metaharness.surface``). It never moves a
profile head, never edits G6, a check or the person's code, never opens a dialog and never passes a person's name:
activation and rollback stay the person's own acts in the client's dialog. The existing monitor keeps its own
demotion to the previous approved version. At most ``ROUND_BOUND`` tuning rounds are ever opened.

``check`` reads recorded standing without loading workflow code or calling a model. Stop also drafts and gates
a rule-based candidate when learning is allowed. Approval, activation and rollback remain Python-only records.

Contract and stated limits: docs/product_global_specs/w4_improvement_contract.md.
"""
from __future__ import annotations

from g6.core import fs_probe as _fs_probe

import os
import errno
import stat
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from g6.core.consent_callers import guard
from g6.core.ledger import HEAD_DIFFERS, ChainLedger, LedgerCorrupt, canonical, digest
from g6.core.storage import plain_file, state_path
from g6.harness import session_frame
from g6.harness.shared_budget import IMPROVEMENT, BudgetRefused, SharedBudget
from g6.harness.workflow.typed_schema import accepts
from g6.harness.workflow.typed_writer import WriteResult

#: The one locally enrolled improvement workflow: a person declares it under this name and confirms it in the
#: client's dialog. Nothing here enrols it.
WORKFLOW = "g6-review-improvement"
#: The owner's finite bound (2026-12-05). A constant: no setting raises it.
ROUND_BOUND = 4
MAX_PROPOSALS = 3
MAX_ACTIVATIONS = 1
DAY = 24 * 60 * 60.0
#: Prompt text, tool order and optional check selection. Every other profile field is denied to a candidate.
ALLOWED_FIELDS = ("prompt", "pipeline", "extra_checks")
ORIGINS = ("model", "person", "rule")
OFF_ENV = "G6_SELF_IMPROVEMENT"
MAX_SUMMARIES = 50
OUTCOMES = ("supported_within_scope", "defect_detected", "test_integrity_compromised", "insufficient_evidence")
CASE_PREFIX = "g6 review case "
_STORED = ("written", "duplicate")


@dataclass(frozen=True)
class Outcome:
    """What one call did, in closed words. ``event`` is the typed event it wrote, when it wrote one."""

    status: str
    reason: str = "none"
    event: WriteResult | None = None
    detail: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class _CheckResult(WriteResult):
    """A stored observation can still carry a fixed diagnostic for the person."""

    code: str = ""
    why: str = ""
    next_step: str = ""


def enabled() -> bool:
    """``G6_SELF_IMPROVEMENT=off`` means no proposal, evaluation or activation record; never an approval."""
    return os.environ.get(OFF_ENV, "").strip().lower() != "off"


def _now() -> float:
    return time.time()


def round_id(label: str) -> str:
    """The identity of a tuning round its caller names."""
    return digest(["g6.improvement.round.v1", str(label)])


# --- the round's failure summaries (W3b's seam) -------------------------------------------------------------------

def round_summaries(round: str, reader: Callable[[str], Sequence[Mapping]] | None = None) -> tuple[bool, tuple]:
    """``(available, summaries)`` for a round: at most ``MAX_SUMMARIES`` mappings. The default reader is
    ``g6.harness.review_memory.round_summary``; where that is not built, or it fails, nothing is available."""
    try:
        if reader is None:
            from importlib import import_module

            reader = import_module("g6.harness.review_memory").round_summary
        found = reader(round)
        return True, tuple(item for item in found if isinstance(item, Mapping))[:MAX_SUMMARIES]
    except Exception:  # noqa: BLE001 - an absent or failing reader is "not available", never a proposal's failure
        return False, ()


# --- durable state: rounds, attempts and records, under G6's own state folder -------------------------------------

def _ledger_entries(ledger: ChainLedger) -> list[dict]:
    try:
        return ledger.entries()
    except (RecursionError, MemoryError):
        raise LedgerCorrupt("a JSON record exceeds decoder limits") from None


def _ledger_append(ledger: ChainLedger, kind: str, ident: str, body: dict) -> str:
    try:
        return ledger.append(kind, ident, body)
    except (RecursionError, MemoryError):
        raise LedgerCorrupt("a JSON record exceeds decoder limits") from None


class _StateLedger(ChainLedger):
    """Keep each completed append's head before returning, including before any typed event write."""

    def append(self, kind: str, ident: str, body: dict) -> str:
        from g6.harness.workflow._store import write_whole

        head = super().append(kind, ident, body)
        write_whole(self.path.with_suffix(".head"), head)
        self.expect_head = head
        return head


class _State:
    """An append-only hash chain. A project's files cannot carry it, so a workflow's own folder cannot reset a count."""

    def __init__(self) -> None:
        self.path = state_path("improvement", WORKFLOW + ".jsonl")
        self.head = self.path.with_suffix(".head")

    def rows(self) -> list[dict]:
        if not _fs_probe.exists(self.path) and not _fs_probe.exists(self.head):
            return []
        with self.writing() as ledger:
            return _bodies(_ledger_entries(ledger))

    def _ledger(self) -> ChainLedger:
        if _fs_probe.exists(self.head):
            plain_file(self.head)
            expected = self.head.read_text(encoding="ascii")
            if not accepts("H", expected):
                raise LedgerCorrupt("improvement checkpoint is malformed")
        elif _fs_probe.exists(self.path):
            raise LedgerCorrupt("improvement checkpoint is missing")
        else:
            expected = ""
        if _fs_probe.exists(self.path):
            plain_file(self.path)
        try:
            return _StateLedger(self.path, expect_head=expected)
        except (RecursionError, MemoryError):
            raise LedgerCorrupt("a JSON record exceeds decoder limits") from None

    @contextmanager
    def writing(self):
        from g6.workspace._coordination import Coordination

        self.path.parent.mkdir(parents=True, exist_ok=True)
        with Coordination(state_path("improvement", WORKFLOW + ".operation")).mutex():
            yield self._ledger()

    def add(self, kind: str, body: Mapping) -> None:
        with self.writing() as ledger:
            _ledger_append(ledger, kind, str(len(_ledger_entries(ledger)) + 1), dict(body))


def _bodies(entries) -> list[dict]:
    return [{**entry["body"], "_kind": entry["kind"], "_id": entry["id"]} for entry in entries]


def _of(rows, kind: str, **where: Any) -> list[dict]:
    return [row for row in rows if row["_kind"] == kind and all(row.get(k) == v for k, v in where.items())]


def _event(result: WriteResult | None) -> str:
    return result.event_id if result is not None and result.status in _STORED else ""


def _approval_events(boundary, receipt: str) -> list[dict]:
    """Read the ledger, never the journal, as evidence of this project's approved receipt."""
    from g6.harness.workflow.record import ProjectRecord

    if isinstance(boundary.record, ProjectRecord):
        return [event.to_body() for event in boundary.record.approval_events(receipt, task=boundary.task)]
    reader = getattr(boundary.record, "events", None)
    bodies = (event.to_body() for event in reader()) if reader is not None else (
        entry["body"] for entry in boundary.record.run_chain(boundary.task, boundary.run).entries())
    return [body for body in bodies if body["project"] == boundary.record.project
            and body["kind"] == "candidate_approval" and body["data"].get("result") == "approved"
            and body["data"].get("approval_sha256") == receipt]


def _write(frame, kind: str, data: Mapping) -> WriteResult:
    occurrence = digest(["g6.improvement.activation_event.v1", dict(data)]) if kind == "candidate_activated" else None
    boundary = frame.boundary
    if kind == "candidate_approval" and data.get("result") == "approved":
        from g6.harness.workflow import policy

        occurrence = digest(["g6.improvement.approval_event.v1", data["approval_sha256"]])
        if not policy.enabled()[0] or not session_frame._observation_allowed():
            return session_frame.write(boundary, kind, data, occurrence_id=occurrence)
        # The state lock serializes the global receipt journal, lookup and event write.
        # A pending destination is not consumption: only a stored event permits an approval row.
        try:
            from g6.core.decoder_limits import json_value
            from g6.harness.workflow._store import _present, write_whole
            from g6.harness.workflow.record import ProjectRecord

            path = state_path("improvement", "approval_events", data["approval_sha256"] + ".json")
            path.parent.mkdir(parents=True, exist_ok=True)
            if _present(path):
                plain_file(path)
                # Unlike exists(), a late missing stat is unknown after the positive check.
                path.stat()
                pending = json_value(path.read_bytes())
                attribution = pending["boundary"]
                record = (boundary.record if boundary.record.project == attribution["project"]
                          else ProjectRecord(attribution["project"]))
                original = replace(boundary, record=record,
                                   **{k: v for k, v in attribution.items() if k != "project"})
                found = _approval_events(original, data["approval_sha256"])
                if "event" in pending or "seq" in pending:
                    # A completed reference is only a locator. Validate the named ledger event,
                    # including its project, sequence and request, before consuming the receipt.
                    if (type(pending["seq"]) is not int or pending["seq"] < 0 or not any(
                            (body["task"], body["run"], body["event_id"], body["data"]["seq"]) == (
                                original.task, original.run, pending["event"], pending["seq"])
                            for body in found)):
                        return WriteResult("missing", missing=("record_unreadable",))
                    return WriteResult("duplicate", pending["event"], occurrence, pending["seq"])
                if found:
                    body = found[0]
                    pending["boundary"].update(task=body["task"], run=body["run"])
                    write_whole(path, canonical({**pending, "event": body["event_id"], "seq": body["data"]["seq"]}))
                    return WriteResult("duplicate", body["event_id"], occurrence, body["data"]["seq"])
                # A readable destination has no event: void it. Never write to that
                # original session, which may have closed. The current caller owns any new append.
            pending = dict(boundary=dict(project=boundary.record.project, task=boundary.task, run=boundary.run,
                session_id=boundary.session_id, phase=boundary.phase, invocation_id=occurrence))
            for body in _approval_events(boundary, data["approval_sha256"]):
                # Older events can predate this journal and carry another run's event id.
                pending["boundary"].update(task=body["task"], run=body["run"])
                write_whole(path, canonical({**pending, "event": body["event_id"], "seq": body["data"]["seq"]}))
                return WriteResult("duplicate", body["event_id"], occurrence, body["data"]["seq"])
            # Atomically replace a void destination before appending to the current caller's
            # record, so another crash still leaves one recoverable project/request destination.
            write_whole(path, canonical(pending))
            # A retry can enter through a different host invocation. Keep the event envelope stable too.
            boundary = replace(boundary, invocation_id=occurrence)
            event = session_frame.write(boundary, kind, data, occurrence_id=occurrence)
            if _event(event):
                write_whole(path, canonical({**pending, "event": event.event_id, "seq": event.seq}))
            return event
        except Exception:  # noqa: BLE001 - unreadable approval history must never create another approval
            return WriteResult("missing", missing=("record_unreadable",))
    return session_frame.write(boundary, kind, data, occurrence_id=occurrence)


# --- what G6 recorded about the enrolled workflow (no workflow code is loaded) ------------------------------------

def _workspace() -> Path:
    return state_path("metaharness", WORKFLOW)


class StoreLinkBroken(OSError):
    """The store name is present as a link, but its target is explicitly absent."""

    code = "G6_E_IMPROVEMENT_STORE_LINK_BROKEN"
    next_step = "Restore the improvement store link's target, or ask its owner to repair the link, then check again."


def _enrolment() -> dict | None:
    workspace = _workspace()
    try:
        if not _fs_probe.is_file(workspace / "store.jsonl"):
            return None
    except OSError as failure:
        if failure.errno in (errno.ENOENT, errno.ENOTDIR):
            info = _fs_probe.named(workspace / "store.jsonl")
            if info is not None and (stat.S_ISLNK(info.st_mode) or
                                    getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise StoreLinkBroken("the improvement store link has no target") from None
        raise
    from g6.core.decoder_limits import json_value
    from g6.metaharness.api import confirmations_path

    found = dict(workflow="", generation=0, registered=False)
    try:
        confirmed = json_value(confirmations_path(workspace).read_bytes())
        # The host writer records legacy pairs and anchored triples. Read only
        # rows matching the real profile store through its shared reader.
        versions = _heads()[1]
        found.update(workflow=confirmed["workflow_digest"], generation=max(row["version"] for row in versions),
                     registered=accepts("H", confirmed["workflow_digest"]))
    except Exception:  # noqa: BLE001 - no confirmation G6 recorded: the workflow is there, and not registered
        found["registered"] = False
    return found


def enrolled():
    """The enrolled workflow's ``MetaHarness`` through the existing surface, or None. Never enrols one."""
    from g6.metaharness.api import MetaHarness
    from g6.metaharness.surface import Surface

    found = Surface().harness(WORKFLOW)
    return found if isinstance(found, MetaHarness) and _usable(found) else None


def _usable(harness) -> bool:
    return (harness is not None and harness.store is not None and harness.workflow.name == WORKFLOW
            and Path(harness.workspace) == _workspace())


def _resolved(versions: list[dict], row: dict) -> dict:
    """The approved version a version row stands for (a rollback or demotion points at one)."""
    return row if row["kind"] in ("initial", "activate") else versions[row["target_version"]]


def _heads() -> tuple[list[dict], list[dict]]:
    """``(every version row, the rows G6 recorded here)`` of the enrolled workflow's store."""
    from g6.metaharness.api import recorded_versions
    from g6.metaharness.store import ProfileStore

    workspace = _workspace()
    store = ProfileStore(workspace / "store.jsonl")
    return store.versions(), recorded_versions(store, workspace)


# --- standing: what a session may do now ---------------------------------------------------------------------------

def _pin(frame, rows: list[dict]) -> None:
    """A protected breach: pin the last approved profile, stop improvement and write the rollback record.

    Nothing is restored here and no checker byte is touched. When a provisional version is still the head, the
    record says ``partial``: a person moves the head back in the client's dialog."""
    _, snapshot, breach = frame.protection()
    with _State().writing() as ledger:
        rows = _bodies(_ledger_entries(ledger))
        if _of(rows, "stop"):
            return
        stop = dict(reason="protected_breach", at=_now())
        try:
            versions, ours = _heads()
            head = ours[-1]
            current = _resolved(versions, head)
            provisional = _of(rows, "activation", generation=current["version"])
            pinned = versions[provisional[-1]["previous"]] if provisional else current
            event = _write(frame, "candidate_rollback", dict(
                from_generation=head["version"], to_generation=pinned["version"], reason="protected_breach",
                trigger_event=breach or snapshot, status="complete" if pinned is current else "partial",
                restored_sha256=pinned["profile_digest"]))
            stop.update(pinned_generation=pinned["version"], pinned_profile=pinned["profile_digest"], event=_event(event))
        finally:   # improvement stops even where the head cannot be read
            _ledger_append(ledger, "stop", str(len(_ledger_entries(ledger)) + 1), stop)


def _held(frame, rows: list[dict], *, pin: bool = True) -> tuple[str, str] | None:
    """Why nothing may be proposed, evaluated or recorded now, or None; optionally record a breach's pin."""
    from g6.core import stop

    if stop.engaged() is not None:
        return "stopped", "none"
    breached = frame.protection()[0]
    if pin and breached and not _of(rows, "stop"):
        _pin(frame, rows)
    if breached or _of(rows, "stop"):
        return "stopped", "protected"
    if ROUND_BOUND < 1:
        return "draft_only", "no_round_bound"
    if _of(rows, "unauthorized"):
        return "stopped", "budget"
    return None


def _standing(frame) -> dict:
    out: dict[str, Any] = dict(generation=0, status="not_enrolled", reason="none")
    if not enabled():
        return {**out, "status": "paused"}
    try:
        found = _enrolment()
    except StoreLinkBroken as failure:
        return {**out, "status": "stopped", "reason": "unknown", "code": failure.code,
                "why": "The improvement store link is broken; its standing is unknown.",
                "next_step": failure.next_step}
    except OSError:
        return {**out, "status": "stopped", "reason": "unknown", "code": "G6_E_IMPROVEMENT_STORE_UNREADABLE",
                "why": "The improvement store cannot be read; its standing is unknown.",
                "next_step": "Check access to the improvement store, then check again."}
    if found is None:
        return out
    out.update(generation=found["generation"], workflow_sha256=found["workflow"])
    try:
        rows = _State().rows()
    except Exception:  # noqa: BLE001 - a damaged chain is never read as "nothing was counted"
        return {**out, "status": "stopped", "reason": "unknown",
                "code": "G6_E_IMPROVEMENT_STATE_UNREADABLE",
                "why": "Improvement history or its checkpoint cannot be read; counts and standing are unknown.",
                "next_step": "Ask the owner to restore readable improvement history and its checkpoint, then check again."}
    if not found["registered"]:
        return {**out, "status": "draft_only", "reason": "unregistered"}
    rounds = _of(rows, "round")
    if rounds:
        out["round_id"] = rounds[-1]["round_id"]
    held = _held(frame, rows)
    if held is not None:
        return {**out, "status": held[0], "reason": held[1]}
    if frame.learning_held():
        return {**out, "status": "paused", "reason": "protected"}
    recorded = {row["decision"] for row in _of(rows, "activation")}
    waiting = [row for row in _of(rows, "gate", verdict="recommend") if row["decision"] not in recorded]
    if waiting:
        return {**out, "status": "waiting_person", "reason": "no_approval", "round_id": waiting[-1]["round_id"]}
    if len(rounds) >= ROUND_BOUND and _of(rows, "activation", round_id=rounds[-1]["round_id"]):
        return {**out, "status": "stopped", "reason": "budget"}
    # Draft-only: a proposal here is a draft until a person approves it on the existing surface.
    return {**out, "status": "draft_only", "reason": "no_approval"}


def check(frame) -> WriteResult:
    """At each prompt, Stop and bound MCP review: whether a locally enrolled workflow exists, and its standing.

    Never enrols, never opens a dialog, never loads the workflow's code. ``eligible`` is not a status this
    draft-only part writes."""
    try:
        standing = _standing(frame)
        data = dict(generation=standing["generation"], status=standing["status"], reason=standing["reason"])
        for name in ("workflow_sha256", "round_id"):
            if accepts("H", standing.get(name)):
                data[name] = standing[name]
        result = _write(frame, "improvement_checked", data)
        if standing.get("code"):
            return _CheckResult(result.status, result.event_id, result.occurrence_id, result.seq, result.missing,
                                code=standing["code"], why=standing["why"], next_step=standing["next_step"])
        return result
    except Exception:  # noqa: BLE001 - an observation never fails the hook that carries it
        return WriteResult("missing", missing=("internal_error",))


def _ready(frame, harness):
    """``(frame, harness, state rows, refusal)`` for a between-round call."""
    if not enabled():   # off: not even the declared workflow's file is loaded
        return frame, harness, [], Outcome("off")
    frame = frame if frame is not None else session_frame.current()
    harness = harness if harness is not None else enrolled()
    if frame is None or not _usable(harness):
        return frame, harness, [], Outcome("not_enrolled")
    try:
        rows = _State().rows()
    except LedgerCorrupt as exc:
        return frame, harness, [], Outcome("stopped", "budget" if HEAD_DIFFERS in str(exc) else "unknown")
    except Exception:  # noqa: BLE001
        return frame, harness, [], Outcome("stopped", "unknown")
    return frame, harness, rows, None


def _refused(harness) -> Outcome | None:
    """The existing API's own refusal (stopped, unconfirmed, changed workflow), in this module's words."""
    from g6.core import stop

    refusal = harness._refusal()
    if refusal is None:
        return None
    code = refusal.get("code", "")
    return Outcome("stopped" if code == stop.STOPPED else "draft_only", "none" if code == stop.STOPPED
                   else "unregistered", detail={"code": code})


# --- propose -------------------------------------------------------------------------------------------------------

def _inventory(frame):
    """The session's complete protected union with its attachments (``Frame.tool_inventory``)."""
    return frame.tool_inventory()


def _protects(inventory, path: str) -> bool:
    if inventory.status != "complete" or inventory.policy is None:
        return True  # an unknown union protects everything
    relative = path.replace("\\", "/")
    return any(inventory.protects(alias) for alias in {relative, relative.removeprefix("src/")})


def _paths(delta: Mapping) -> list[str]:
    paths = []
    for item in delta.get("files", ()) or ():
        names = [item] if isinstance(item, str) else [item.get("path"), item.get("old_path")]
        paths.extend(str(name) for name in names if name)
    return paths


def propose(round: str, profile_delta: Mapping, origin: str, *, frame=None, harness=None, proposer: str = "",
            reader: Callable[[str], Sequence[Mapping]] | None = None) -> Outcome:
    """A candidate for prompt text, tool order and optional check selection only, under ``MetaHarness.candidate``.

    A delta that names a protected file, or a profile field outside ``ALLOWED_FIELDS``, is recorded
    ``rejected_protected`` and nothing is proposed. Every attempt is counted, durably: at most ``MAX_PROPOSALS``
    per round and per 24 hours, in at most ``ROUND_BOUND`` rounds."""
    frame, harness, rows, refusal = _ready(frame, harness)
    if refusal is not None:
        return refusal
    try:
        delta_sha256 = digest(["g6.improvement.delta.v1", dict(profile_delta)])
    except Exception:  # noqa: BLE001
        return Outcome("refused", "input")
    who = proposer.strip() if origin == "person" else f"auto:improvement:{origin}"
    if origin not in ORIGINS or not accepts("H", round) or not who:
        return Outcome("refused", "input")
    held = _held(frame, rows)
    if held is not None:
        return Outcome(*held)
    with harness._operation():
        refusal = _refused(harness)
        if refusal is not None:
            return refusal
        base = harness._head()[1]
    state, now = _State(), _now()
    with state.writing() as ledger:   # the count and its new row under one lock; no work runs inside it
        rows = _bodies(_ledger_entries(ledger))
        rounds = [row["round_id"] for row in _of(rows, "round")]
        if round not in rounds and len(rounds) >= ROUND_BOUND:
            return Outcome("stopped", "budget")
        attempts = _of(rows, "attempt")
        if (sum(row["round_id"] == round for row in attempts) >= MAX_PROPOSALS
                or sum(now - row["at"] < DAY for row in attempts) >= MAX_PROPOSALS):
            return Outcome("rate_limited", "budget")
        if round not in rounds:
            _ledger_append(ledger, "round", str(len(rows) + 1), dict(round_id=round, at=now, index=len(rounds) + 1))
        attempt = str(len(_ledger_entries(ledger)) + 1)
        _ledger_append(ledger, "attempt", attempt, dict(round_id=round, at=now, origin=origin, delta=delta_sha256))
    paths = _paths(profile_delta)
    denied = sorted(str(key) for key in profile_delta if key not in (*ALLOWED_FIELDS, "files"))
    hits = len(denied)
    if paths:
        inventory = _inventory(frame)
        hits += sum(_protects(inventory, path) for path in paths)
    base_sha256 = base.digest()
    if hits:
        event = _write(frame, "candidate_proposed", dict(
            candidate_sha256=delta_sha256, base_sha256=base_sha256, diff_sha256=delta_sha256, round_id=round,
            files=len(paths), protected_hits=hits, rollback_sha256=base_sha256, origin=origin,
            status="rejected_protected"))
        state.add("proposal", dict(round_id=round, attempt=attempt, status="rejected_protected", event=_event(event)))
        return Outcome("rejected_protected", "protected", event, {"protected_hits": hits, "denied_fields": denied})
    if paths:   # a source change is owner maintenance, never a learning candidate
        state.add("proposal", dict(round_id=round, attempt=attempt, status="refused"))
        return Outcome("refused", "scope")
    known = base.model_dump(mode="json")
    wanted = {**known, **{key: profile_delta[key] for key in ALLOWED_FIELDS if key in profile_delta}}
    available, summaries = round_summaries(round, reader)
    made = {} if wanted == known else harness.candidate(
        wanted, proposer=who, strategy=f"improvement:{origin}",
        source_run_ids=(digest(["g6.improvement.summaries.v1", [dict(item) for item in summaries]]),)
        if summaries else ())
    proposal = made.get("proposal")
    if proposal is None:
        state.add("proposal", dict(round_id=round, attempt=attempt, status="refused"))
        return Outcome("refused", "types" if made else "no_change", detail={"code": made.get("code", "")})
    event = _write(frame, "candidate_proposed", dict(
        candidate_sha256=proposal.candidate_digest, base_sha256=proposal.base_digest,
        diff_sha256=digest(dict(proposal.diff)), round_id=round, files=0, protected_hits=0,
        rollback_sha256=proposal.base_digest, origin=origin, status="proposed"))
    state.add("proposal", dict(round_id=round, attempt=attempt, status="proposed", proposal=proposal.digest(),
                               candidate=proposal.candidate_digest, event=_event(event)))
    return Outcome("proposed", "none", event, {
        "proposal_digest": proposal.digest(), "candidate_digest": proposal.candidate_digest,
        "summaries_available": available, "summaries": len(summaries)})


# --- the host workflow factory: the same review people run ---------------------------------------------------------

def names_an_outcome(output: str) -> bool:
    return output.strip() in OUTCOMES


def same_outcome(output: str, expected: Any) -> bool:
    return output.strip() == expected


@dataclass(frozen=True)
class ReviewCase:
    """One suite case: a repository whose working tree holds a patch, and what the review is asked about it."""

    repo: str
    task: str
    requirements: tuple[Mapping, ...]
    base: str = "HEAD"


class _Silent:
    """The declared model of a model-free review workflow: never asked, and it answers nothing."""

    def complete(self, system: str, user: str, **kwargs: Any) -> str:
        return ""


class _Prompted:
    """The profile's prompt text in front of the review's own instructions: text only, never code or an import."""

    def __init__(self, inner, prompt: str) -> None:
        self._inner, self._prompt = inner, prompt

    def complete(self, system: str, user: str, **kwargs: Any) -> str:
        guarded = guard(self._inner)
        return guarded.complete(f"{self._prompt}\n\n{system}" if self._prompt else system, user, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class ReviewFactory:
    """``ExecutorFactory`` whose every case is one ``review_patch`` call through the recorded profile.

    ``extra_checks`` selects optional test groups the review also runs; ``prompt`` reaches the model the review
    asks (only with ``propose``); ``pipeline`` steps run on the reply in the profile's order. Each case's stated
    requirements and their checks are always sent: a profile has no field that removes them."""

    def __init__(self, cases: Mapping[str, ReviewCase], *, optional_tests: Mapping[str, Sequence[str]] | None = None,
                 review: Callable[..., Mapping] | None = None, propose: bool = False, step: str = "answer",
                 timeout_s: int = 300) -> None:
        self.cases = dict(cases)
        self.optional_tests = {key: tuple(nodes) for key, nodes in (optional_tests or {}).items()}
        self._review, self.propose, self.step, self.timeout_s = review, propose, step, timeout_s
        self.receipts: list[dict] = []
        self.refused_runs = 0
        self._meter: SharedBudget | None = None

    @contextmanager
    def metered(self, meter: SharedBudget):
        """Every review run of one evaluation draws on the proposal's one meter."""
        self._meter, self.refused_runs = meter, 0
        try:
            yield self
        finally:
            self._meter = None

    def __call__(self, ctx) -> Callable[[Any], str]:
        profile = ctx.profile
        tests = [node for key in profile.extra_checks for node in self.optional_tests.get(key, ())]

        def execute(contract: Any) -> str:
            task = str(getattr(contract, "task", ""))
            key = task[len(CASE_PREFIX):] if task.startswith(CASE_PREFIX) else ""
            case = self.cases.get(key)
            if case is None:
                return ""
            ticket = None
            if self._meter is not None:
                try:
                    ticket = self._meter.reserve_run(minimum_seconds=1.0)
                except BudgetRefused:
                    self.refused_runs += 1
                    return ""
            try:
                review = self._review
                if review is None:
                    from g6.harness.patch_review import review_patch as review
                settings: dict[str, Any] = ({"llm": _Prompted(ctx.caller(self.step), profile.prompt)}
                                            if self.propose else {"search": {"propose": False}})
                got = review(case.repo, task=case.task, requirements=[dict(item) for item in case.requirements],
                             tests=list(tests), base=case.base, timeout_s=self.timeout_s, **settings)
            finally:
                if ticket is not None:   # this caller cannot confirm the review's child cleanup
                    self._meter.settle_run(ticket, cleanup_confirmed=False)
            assessment = got.get("assessment") if isinstance(got, Mapping) else None
            answer = str(assessment.get("outcome", "")) if isinstance(assessment, Mapping) else ""
            self.receipts.append({"case": key, "profile": profile.digest(), "outcome": answer, "tests": tuple(tests),
                                  "requirements": tuple(str(item.get("id", "")) for item in case.requirements)})
            del self.receipts[:-1000]
            for step in ctx.pipeline:
                answer = step.run(answer, contract, ctx)
            return answer

        return execute


def review_workflow(cases: Mapping[str, ReviewCase], *, dev: Mapping[str, str], held_out: Mapping[str, str],
                    optional_tests: Mapping[str, Sequence[str]] | None = None, provenance: Mapping[str, str] | None = None,
                    policy=None, model=None, review: Callable[..., Mapping] | None = None, propose: bool = False,
                    timeout_s: int = 300) -> dict[str, Any]:
    """A ``WORKFLOWS`` entry (``g6.metaharness.surface``) for the coding review: ``dev`` and ``held_out`` map a case
    id to the outcome its patch should get. A person declares it and confirms it; this only builds it."""
    from g6.harness import Check
    from g6.metaharness.schema import EvidencePolicy, Model, Suite, SuiteCase, Workflow

    def split(expected: Mapping[str, str]) -> tuple:
        return tuple(SuiteCase(key, key, outcome) for key, outcome in expected.items())

    optional = {key: Check(f"the optional review tests named {key} were selected", names_an_outcome, check_id=key,
                           known_bad=("",), known_good=OUTCOMES[0]) for key in (optional_tests or {})}
    workflow = Workflow(
        name=WORKFLOW, task=CASE_PREFIX + "{input}",
        checks=(Check("the reply is one of the four outcomes of a review", names_an_outcome,
                      check_id="review-outcome", known_bad=("", "fine"), known_good=OUTCOMES[0]),),
        oracle=same_outcome, suite=Suite(dev=split(dev), held_out=split(held_out), provenance=dict(
            provenance or {"dev": "caller", "held_out": "caller"})),
        models={"review": Model(model if model is not None else _Silent())}, optional_checks=optional,
        policy=policy or EvidencePolicy())
    return {"workflow": workflow, "factory": ReviewFactory(
        cases, optional_tests=optional_tests, review=review, propose=propose and model is not None,
        timeout_s=timeout_s)}


# --- gate ----------------------------------------------------------------------------------------------------------

def _reason(code: str) -> str:
    from g6.core import stop
    from g6.metaharness import schema as codes

    return {codes.RECOMMENDED: "all_pass", codes.PROTECTED: "protected", codes.SCHEMA: "types",
            codes.STANDARD_CHANGED: "invariant", codes.NOT_CONFIRMED: "invariant",
            codes.OBJECTIVE_REGRESSED: "regression", codes.NO_GAIN: "regression",
            codes.BUDGET_EXCEEDED: "resource", codes.NOT_COMPUTE_MATCHED: "resource",
            codes.INSUFFICIENT_EVIDENCE: "insufficient", codes.SUITE_CANNOT_DISCRIMINATE: "insufficient",
            codes.HOLDOUT_REUSED: "insufficient", stop.STOPPED: "stopped"}.get(code, "other")


def _won(run: Mapping) -> bool:
    return bool(run.get("released")) and run.get("oracle") == "pass"


def gate(proposal_digest: str, *, frame=None, harness=None, budget: int | None = None) -> Outcome:
    """``MetaHarness.evaluate`` then ``decide`` on a candidate proposed here, followed by ``candidate_gated``.

    A workflow whose executor is not ``ReviewFactory`` is blocked before anything runs, and so is a session whose
    protected set cannot be attested. Every review run draws on one ``SharedBudget(IMPROVEMENT)``. A gate refusal
    says nothing about any coding patch."""
    frame, harness, rows, refusal = _ready(frame, harness)
    if refusal is not None:
        return refusal
    held = _held(frame, rows)
    if held is not None:
        return Outcome(*held)
    proposed = _of(rows, "proposal", proposal=proposal_digest, status="proposed")
    if not proposed:
        return Outcome("refused", "unknown")
    row, state = proposed[-1], _State()

    def blocked(reason: str, **detail: Any) -> Outcome:
        state.add("gate", dict(round_id=row["round_id"], proposal=proposal_digest, decision="", verdict="block",
                               partial=True, event="", at=_now()))
        return Outcome("blocked", reason, detail=detail)

    if not isinstance(harness.factory, ReviewFactory):
        return blocked("other", why="the workflow's executor is not the host review factory")
    if not frame.learning_allowed():
        return blocked("protected")
    proposal, why = harness._recorded("proposal", proposal_digest)
    if proposal is None:
        return blocked("other", why=why)
    from g6.metaharness.api import judging_sha256

    meter = SharedBudget(IMPROVEMENT, frame.boundary, scope="improvement")
    try:
        with meter.work(minimum_seconds=1.0), harness.factory.metered(meter) as factory:
            evaluated = harness.evaluate(proposal, budget=budget)
            report = evaluated.get("report")
            decided = harness.decide(report, proposal) if report is not None else {}
            short = factory.refused_runs > 0
    except BudgetRefused:
        return blocked("resource")
    decision = decided.get("decision")
    if decision is None:
        return blocked(_reason(evaluated.get("code", "")), code=evaluated.get("code", ""))
    verdict = "block" if short else decision.verdict   # runs the meter refused: nothing was measured in full
    reason = "resource" if short else _reason(decision.code)
    event = _write(frame, "candidate_gated", dict(
        proposal_event=row["event"], decision_sha256=decision.digest(), report_sha256=report.digest(),
        held_out_sha256=report.split_digest, judging_sha256=judging_sha256(),
        protected_set_sha256=_inventory(frame).sha256, verdict=verdict, cases=report.n,
        regressions=sum(_won(case["base"]) and not _won(case["candidate"]) for case in report.cases),
        partial=bool(report.partial or short), reason=reason))
    state.add("gate", dict(round_id=row["round_id"], proposal=proposal_digest, decision=decision.digest(),
                           candidate=decision.candidate_digest, verdict=verdict,
                           partial=bool(report.partial or short), event=_event(event), at=_now()))
    return Outcome({"recommend": "recommended", "refuse": "refused", "block": "blocked"}[verdict], reason, event,
                   {"decision_digest": decision.digest(), "report_digest": report.digest(), "verdict": verdict})


# --- approval and activation: records of the person's own acts -----------------------------------------------------

def _consent(harness, decision) -> tuple[str, dict] | None:
    """The existing bound receipt (the surface's ``client_consent`` row) for this decision, or None."""
    from g6.core.adaptation_gate import is_automated

    for row in reversed(harness.ledger.rows("client_consent")):
        body = {key: value for key, value in row.items() if key not in ("_id", "_kind")}
        if body.get("decision_digest") != decision.digest():
            continue
        name = str(body.get("accepted_by") or "").strip()
        bound = (digest(body) == row["_id"] and body.get("method") == "mcp-elicitation"
                 and body.get("candidate_digest") == decision.candidate_digest
                 and body.get("proposal_digest") == decision.proposal_digest
                 and name and not is_automated(name) and name.lower() != decision.proposer.strip().lower())
        return row["_id"], (body if bound else {})
    return None


def _approval_head(harness) -> tuple[list[dict], list[dict]]:
    """Read a stable store snapshot around the file-backed recorded-versions read.

    The state mutex does not exclude a different process's harness operation. In particular,
    _ours can intersect a completed activation after reload; its cached store rows then describe
    the old head. Check the store again before accepting the snapshot, with a bounded retry.
    """
    from g6.core.decoder_limits import json_value
    from g6.metaharness.api import versions_path

    chain = harness.store._chain
    for _ in range(3):
        chain.reload()
        before = chain.head()
        # _ours is a permissive display reader: an unreadable versions file
        # becomes an empty list. Approval must establish a readable snapshot
        # while holding its state mutex, before deciding or recording refusal.
        path = versions_path(harness.workspace)
        recorded = path.read_text(encoding="utf-8")
        rows = json_value(recorded)
        if type(rows) is not list:
            raise ValueError("the recorded versions are not a list")
        identities = {(int(row[0]), str(row[1])) for row in rows
                      if isinstance(row, list) and len(row) in (2, 3)}
        ours, versions = harness._ours(), harness.store.versions()
        expected = [row for row in versions if (row["version"], row["profile_digest"]) in identities]
        chain.reload()
        if (chain.head() == before and path.read_text(encoding="utf-8") == recorded
                and ours == expected):
            return ours, versions
    raise LedgerCorrupt("the approval head changed during its read")


def approve(decision_digest: str, *, frame=None, harness=None) -> Outcome:
    """Validate the existing bound approval receipt for a decision gated here, then write ``candidate_approval``.

    There is no actor argument: an actor string, or a recommendation alone, is never approval. No receipt means
    ``waiting_person``; a forged, partial, stale, self-given or already used one is ``invalid``."""
    frame, harness, rows, refusal = _ready(frame, harness)
    if refusal is not None:
        return refusal
    # Approval only observes holds: even a protected hold must not append a pin row.
    # Keep _held outside the write lock (_pin takes the same mutex for other callers).
    held = _held(frame, rows, pin=False)
    if held is not None:
        return Outcome(*held)
    if frame.learning_held():
        return Outcome("paused", "protected")
    gated = _of(rows, "gate", decision=decision_digest)
    if not decision_digest or not gated:
        return Outcome("invalid", "unknown")   # never gated here: there is no gate event to answer
    state = _State()
    from g6.core import stop
    from g6.metaharness.api import judging_sha256

    try:
        with harness._operation():   # the client's dialog runs in another process: read what it wrote
            decision, _ = harness._recorded("decision", decision_digest)
            confirmed = harness.store.confirmed() or {}
            receipt = _consent(harness, decision) if decision is not None else None
    except (LedgerCorrupt, OSError, ValueError, RecursionError, MemoryError):
        from g6.harness.workflow.record import CODE

        return Outcome("blocked", "unknown", detail={"code": CODE})
    # Release the harness lock before taking the state lock, as activate does.
    # The receipt-use check and both writes must share this one critical section.
    with state.writing() as ledger:
        rows = _bodies(_ledger_entries(ledger))
        if stop.engaged() is not None:
            return Outcome("stopped", "none")
        if _of(rows, "stop") or frame.protection()[0]:
            return Outcome("stopped", "protected")
        if ROUND_BOUND < 1:
            return Outcome("draft_only", "no_round_bound")
        if _of(rows, "unauthorized"):
            return Outcome("stopped", "budget")
        if frame.learning_held():
            return Outcome("paused", "protected")
        gated = _of(rows, "gate", decision=decision_digest)
        if not gated:
            return Outcome("invalid", "unknown")
        row = gated[-1]
        # Never nest _operation here or retain a snapshot captured before this lock.
        try:
            ours, versions = _approval_head(harness)
        except (LedgerCorrupt, OSError, ValueError, RecursionError, MemoryError):
            from g6.harness.workflow.record import CODE

            return Outcome("blocked", "unknown", detail={"code": CODE})
        generation = ours[-1]["version"] if ours else 0
        result, actor, consent_id = "invalid", "none", ""
        # Current: the head is this decision's own activation, or still the base the decision was made against.
        fresh = bool(row["verdict"] == "recommend" and not row["partial"] and decision is not None and ours
                     and (ours[-1]["kind"] == "activate" and ours[-1].get("decision_digest") == decision_digest
                          or _resolved(versions, ours[-1])["profile_digest"] == decision.base_digest)
                     and decision.workflow_digest == harness.workflow.digest()
                     and confirmed.get("judging_sha256") == judging_sha256())
        if fresh and receipt is None:
            result = "missing"
        elif fresh and receipt[1] and not _of(rows, "approval", consent=receipt[0], result="approved"):
            result, actor, consent_id = "approved", "person", receipt[0]
        data = dict(gate_event=row["event"], candidate_sha256=row.get("candidate") or decision_digest, actor=actor,
                    result=result, generation=generation)
        if consent_id:
            data["approval_sha256"] = consent_id
        event = _write(frame, "candidate_approval", data)
        if not _event(event):
            from g6.harness.workflow.record import CODE

            detail = {"result": result}
            if "record_unreadable" in event.missing:
                detail["code"] = CODE
            return Outcome("blocked", "unknown", event, detail)
        _ledger_append(ledger, "approval", str(len(_ledger_entries(ledger)) + 1), dict(
            round_id=row["round_id"], decision=decision_digest, consent=consent_id,
            result=result, event=_event(event), at=_now()))
    return Outcome({"approved": "approved", "missing": "waiting_person"}.get(result, "invalid"),
                   "none" if result == "approved" else "no_approval", event, {"result": result})


def _activation_event(frame, ledger, activation: Mapping) -> WriteResult:
    """Finish an activation's event under its count lock, using its original attribution on retries."""
    rows = _bodies(_ledger_entries(ledger))
    recorded = [row for row in _of(rows, "activated", decision=activation["decision"]) if row["event"]]
    if recorded:
        return WriteResult("duplicate", recorded[-1]["event"])
    approved = _of(rows, "approval", decision=activation["decision"], result="approved")
    gated = _of(rows, "gate", decision=activation["decision"], verdict="recommend")
    if not approved or not gated:
        return WriteResult("missing", missing=("internal_error",))
    attribution = activation.get("boundary")
    if attribution:
        from g6.harness.workflow.record import ProjectRecord

        project = attribution["project"]
        record = (frame.boundary.record if frame.boundary.record.project == project else ProjectRecord(project))
        frame = SimpleNamespace(boundary=replace(frame.boundary, record=record,
                                **{k: v for k, v in attribution.items() if k != "project"}))
    event = _write(frame, "candidate_activated", dict(
        candidate_sha256=activation["candidate"], gate_event=gated[-1]["event"], approval_event=approved[-1]["event"],
        generation=activation["generation"], previous_generation=activation["previous"], provisional=True,
        rollback_sha256=activation["rollback"]))
    if _event(event):
        _ledger_append(ledger, "activated", str(len(_ledger_entries(ledger)) + 1), dict(
            decision=activation["decision"], event=_event(event)))
    return event


def activate(decision_digest: str, *, frame=None, harness=None) -> Outcome:
    """Record an activation a person made on the existing approval surface; this never activates anything.

    Needs the approval recorded here, the store's head to be that person's activation of exactly this decision, a
    fresh ``pre_activation`` protected snapshot, and room in the round and in the last 24 hours. An activation
    past those limits is recorded as unauthorized and stops improvement."""
    frame, harness, rows, refusal = _ready(frame, harness)
    if refusal is not None:
        return refusal
    state = _State()
    if _of(rows, "activation", decision=decision_digest):
        with state.writing() as ledger:
            existing = _of(_bodies(_ledger_entries(ledger)), "activation", decision=decision_digest)
            if existing:
                event = _activation_event(frame, ledger, existing[-1])
                return Outcome("recorded" if _event(event) else "blocked", "none" if _event(event) else "unknown",
                               event, {"duplicate": True})
    held = _held(frame, rows)
    if held is not None:
        return Outcome(*held)
    approved = _of(rows, "approval", decision=decision_digest, result="approved")
    gated = _of(rows, "gate", decision=decision_digest, verdict="recommend")
    if not approved or not gated:
        return Outcome("waiting_person", "no_approval")
    with harness._operation():
        ours = harness._ours()
        head = ours[-1] if ours else {}
        versions = harness.store.versions()
        consents = {row["_id"]: row for row in harness.ledger.rows("client_consent")}
    consent = consents.get(approved[-1]["consent"], {})
    if not (head.get("kind") == "activate" and head.get("decision_digest") == decision_digest
            and head.get("accepted_by") == str(consent.get("accepted_by", "")).strip()
            and head.get("profile_digest") == gated[-1]["candidate"]):
        return Outcome("waiting_person", "no_approval")   # approved, and the person's activation is not the head
    snapshot = frame.snapshot("pre_activation")
    if snapshot.snapshot.status not in _STORED or frame.protection()[0] or frame.learning_held():
        return Outcome(*(_held(frame, _State().rows()) or ("blocked", "protected")))
    round, state, now = gated[-1]["round_id"], _State(), _now()
    if len(ours) < 2:
        return Outcome("waiting_person", "no_approval")
    previous = _resolved(versions, ours[-2])   # the approved version the head stood for before this activation
    with state.writing() as ledger:
        rows = _bodies(_ledger_entries(ledger))
        activations = _of(rows, "activation")
        existing = _of(rows, "activation", decision=decision_digest)
        if existing:
            event = _activation_event(frame, ledger, existing[-1])
            return Outcome("recorded" if _event(event) else "blocked", "none" if _event(event) else "unknown",
                           event, {"duplicate": True})
        if _of(rows, "stop") or _of(rows, "unauthorized"):
            return Outcome("stopped", "protected" if _of(rows, "stop") else "budget")
        if (sum(row["round_id"] == round for row in activations) >= MAX_ACTIVATIONS
                or sum(now - row["at"] < DAY for row in activations) >= MAX_ACTIVATIONS):
            _ledger_append(ledger, "unauthorized", str(len(_ledger_entries(ledger)) + 1), dict(
                round_id=round, decision=decision_digest, generation=head["version"], at=now))
            return Outcome("rate_limited", "budget")
        boundary = frame.boundary
        activation = dict(
            round_id=round, decision=decision_digest, candidate=gated[-1]["candidate"], at=now,
            generation=head["version"], previous=previous["version"], rollback=previous["profile_digest"],
            boundary=dict(project=boundary.record.project, task=boundary.task, run=boundary.run,
                          session_id=boundary.session_id, phase=boundary.phase, invocation_id=boundary.invocation_id))
        _ledger_append(ledger, "activation", str(len(_ledger_entries(ledger)) + 1), activation)
        event = _activation_event(frame, ledger, activation)
    return Outcome("recorded" if _event(event) else "blocked", "none" if _event(event) else "unknown", event,
                   {"generation": head["version"], "previous": previous["version"]})


# --- monitor and rollback ------------------------------------------------------------------------------------------

def _provisional(rows: list[dict], versions: list[dict], ours: list[dict]) -> dict | None:
    """The activation recorded here that the head still stands for, or None."""
    if not ours:
        return None
    current = _resolved(versions, ours[-1])["version"]
    found = _of(rows, "activation", generation=current)
    return found[-1] if found and not _of(rows, "rollback", decision=found[-1]["decision"]) else None


def _restored(frame, state, activation: Mapping, harness, *, reason: str, trigger: str) -> WriteResult:
    """``candidate_rollback`` after the head left a recorded activation: complete only when the head stands for
    exactly the version approved before it, with that version's profile. Another approved version a person chose
    is ``partial``; the monitor landing anywhere else is ``failed``."""
    with harness._operation():
        ours, versions = harness._ours(), harness.store.versions()
    now = _resolved(versions, ours[-1])
    exact = now["version"] == activation["previous"] and now["profile_digest"] == activation["rollback"]
    data = dict(from_generation=activation["generation"], to_generation=now["version"], reason=reason,
                trigger_event=trigger,
                status="complete" if exact else "partial" if reason == "person" else "failed")
    if exact:
        data["restored_sha256"] = now["profile_digest"]
    if not accepts("H", trigger):
        return WriteResult("missing", missing=("field_type",))
    with state.writing() as ledger:
        recorded = [row for row in _of(_bodies(_ledger_entries(ledger)), "rollback", decision=activation["decision"])
                    if row["event"]]
        if recorded:
            return WriteResult("duplicate", recorded[-1]["event"])
        event = _write(frame, "candidate_rollback", data)
        if _event(event):
            _ledger_append(ledger, "rollback", str(len(_ledger_entries(ledger)) + 1), dict(
                decision=activation["decision"], reason=reason, to_generation=now["version"],
                status=data["status"], event=_event(event), at=_now()))
    return event


def monitor(*, frame=None, harness=None) -> Outcome:
    """The existing ``MetaHarness.monitor`` over the head's actual audit pairs, followed by ``candidate_monitored``.

    Only for an activation recorded here that is still the head. The existing monitor's demotion to the previous
    approved version is recorded as ``candidate_rollback``; this module moves nothing itself."""
    frame, harness, rows, refusal = _ready(frame, harness)
    if refusal is not None:
        return refusal
    held = _held(frame, rows)
    if held is not None:
        return Outcome(*held)
    with harness._operation():
        activation = _provisional(rows, harness.store.versions(), harness._ours())
    snapshot = frame.protection()[1]
    if activation is None:
        return Outcome("idle")
    if not snapshot:
        return Outcome("blocked", "protected")
    from g6.metaharness.schema import DRIFT_DEMOTED

    got = harness.monitor()
    audit = got.get("audit") or {}
    pairs = int(audit.get("pairs", 0))
    demoted = got.get("code") == DRIFT_DEMOTED
    action = ("demote" if demoted else "hold" if not audit else "retain" if pairs else "insufficient")
    event = _write(frame, "candidate_monitored", dict(
        candidate_sha256=activation["candidate"], generation=activation["generation"], pairs=pairs,
        drift_signal=demoted, action=action, protected_event=snapshot))
    state = _State()
    state.add("monitored", dict(decision=activation["decision"], action=action, pairs=pairs, event=_event(event)))
    if demoted:
        _restored(frame, state, activation, harness, reason="measured_drift", trigger=_event(event))
    return Outcome({"demote": "demoted", "hold": "held", "retain": "retained"}.get(action, action), "none", event,
                   {"pairs": pairs})


def rollback(*, frame=None, harness=None) -> Outcome:
    """Record a rollback a person made on the existing surface; this never rolls anything back.

    A person may move back while G6 is stopped, so only the off switch holds this record."""
    frame, harness, rows, refusal = _ready(frame, harness)
    if refusal is not None:
        return refusal
    with harness._operation():
        ours, versions = harness._ours(), harness.store.versions()
    head = ours[-1] if ours else {}
    left = [row for row in _of(rows, "activation") if row["generation"] < head.get("version", 0)
            and not _of(rows, "rollback", decision=row["decision"])]
    if head.get("kind") != "rollback" or not left:
        return Outcome("idle")
    recorded = [row for row in _of(rows, "activated", decision=left[-1]["decision"]) if row["event"]]
    approval = [row for row in _of(rows, "approval", decision=left[-1]["decision"], result="approved") if row["event"]]
    gated = [row for row in _of(rows, "gate", decision=left[-1]["decision"], verdict="recommend") if row["event"]]
    trigger = next((group[-1]["event"] for group in (recorded, approval, gated) if group), "")
    event = _restored(frame, _State(), left[-1], harness, reason="person",
                      trigger=trigger)
    return Outcome("rolled_back" if _event(event) else "blocked", "none" if _event(event) else "unknown", event,
                   {"to_generation": _resolved(versions, head)["version"]})


__all__ = ["ALLOWED_FIELDS", "MAX_ACTIVATIONS", "MAX_PROPOSALS", "Outcome", "ROUND_BOUND", "ReviewCase",
           "ReviewFactory", "WORKFLOW", "activate", "approve", "check", "enabled", "enrolled", "gate", "monitor",
           "propose", "review_workflow", "rollback", "round_id", "round_summaries"]
