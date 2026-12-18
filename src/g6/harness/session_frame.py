# SPDX-License-Identifier: Apache-2.0
"""Host-bound observations and optional Stop draft gating, used by completion_hook and MCP dispatch.

Stop uses the existing confirmed improvement workflow's gate; this module adds no model caller or approval.

Ordinary record and snapshot failures are observations with missing data, never hook failures.
Exceptions from dispatched work (including interruption and containment) escape, and so do an operator stop
and an unconfirmed process cleanup raised inside ``bind``, ``bound``, ``turn_close`` or ``_observation_allowed``
(``LETS_THROUGH``). Their callers may catch those signals separately.
A process running as the same user that rewrites both the memo and its digest is outside what G6 can detect here;
the after-side fresh scan still records a protected breach.
"""
from __future__ import annotations

import hashlib
import os
import sys
import threading
import time
import uuid
import warnings
from collections import Counter
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from pathlib import Path

from g6.core import component_process
from g6.core.component_process import ContainmentFailure, ExecutionInterrupted
from g6.core.decoder_limits import json_value
from g6.core.ledger import canonical, digest
from g6.core.storage import contained, plain_file, state_path
from g6.harness import protected_inventory as protection
from g6.harness.protected_observation import SnapshotObservation, record_snapshot
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW, SharedBudget
from g6.harness.workflow import adapters, policy, record, typed_schema, typed_writer
from g6.harness.workflow.typed_writer import WriteResult
from g6.harness.workflow_boundary import EventBoundary
from g6.self_training.merge_gate import ProtectedSet

LETS_THROUGH = (ExecutionInterrupted, ContainmentFailure)

_CURRENT = ContextVar("g6_session_frame", default=None)
_INVOCATION = ContextVar("g6_session_frame_invocation", default=None)
_REVIEW = ContextVar("g6_session_frame_review", default=None)
_STORED = ("written", "duplicate")
_MAX_MANIFEST_BYTES = 16 * 1024 * 1024
_NO_OPENING_BASELINE = object()
PRE_LEARNING_REUSE_SECONDS = 5.0
# Frozen bootstrap identities, relative to the running package's parent (normally src).
# Never add a client home, a task argument, or a live secret/settings file here.
INSTALL_ATTACHMENTS = (
    "g6/skills", "g6/harness/data", "g6/harness/completion_hook.py", "g6/harness/codex_hooks.py",
    "g6/harness/shared_budget.py", "g6/core/stop.py",
    "g6/embodied/adapt_physical_ai/certificate/certificate.json",
    "g6/jobs/duty_of_care/certificate/certificate.json",
    "g6/ml/adapt_automl/certificate/certificate.json",
    "g6/ml/adapt_bayesian/certificate/certificate.json",
    "g6/ml/adapt_sklearn/certificate/certificate.json",
)


def _missing() -> WriteResult:
    return WriteResult("missing", missing=("internal_error",))


def _observation_allowed() -> bool:
    """Start optional observations within the active allowance; propagate host execution signals."""
    try:
        component_process.checkpoint()
        return True
    except LETS_THROUGH:
        raise
    except Exception:
        return False


def _reset(variable, token):
    try:
        variable.reset(token)
    except (ValueError, RuntimeError):
        pass


def _improvement_checked(frame):
    """Recorded standing: an observation that never fails the hook around it."""
    try:
        if frame is not None and _observation_allowed():
            from importlib import import_module

            import_module("g6.harness.improvement").check(frame)
    except Exception:
        pass


def _improvement_draft(frame):
    """Stop's rule-based draft and existing gate; a person still approves and activates through Python."""
    try:
        if frame is None or not _observation_allowed():
            return
        from importlib import import_module

        improvement = import_module("g6.harness.improvement")
        standing = improvement._standing(frame)
        if ((standing["status"], standing["reason"]) != ("draft_only", "no_approval")
                or not frame.learning_allowed()):
            return
        harness = improvement.enrolled()
        if harness is None:
            return
        with harness._operation():
            profile = harness._head()[1]
            checks = sorted(set(harness.workflow.optional_checks) - set(profile.extra_checks))
        if checks:
            delta = {"extra_checks": [*profile.extra_checks, *checks]}
        else:
            reminder = "Check every stated requirement and its checks before reporting the review outcome."
            if reminder in profile.prompt:
                return
            delta = {"prompt": "\n\n".join(part for part in (profile.prompt, reminder) if part)}
        events = [e for e in frame._events() if e.kind in ("review_invoked", "state_bound")
                  and e.task == frame.boundary.task]
        anchor = max(events, key=lambda e: e.data["seq"]).event_id if events else frame.boundary.run
        tuning_round = improvement.round_id(digest([frame.session_id, frame.boundary.task, anchor]))
        if improvement._of(improvement._State().rows(), "round", round_id=tuning_round):
            return
        proposed = improvement.propose(tuning_round, delta, "rule", frame=frame, harness=harness)
        if proposed.status == "proposed" and _observation_allowed():
            improvement.gate(proposed.detail["proposal_digest"], frame=frame, harness=harness)
    except LETS_THROUGH:
        raise
    except Exception:
        pass  # Optional learning never changes the completion hook's result.


def _control(boundary, cell_inputs):
    """The one W2a adapter: (mode, competence write, mode write). May raise."""
    from importlib import import_module

    control_data = import_module("g6.harness.control_data")

    if not _observation_allowed():
        return "slow", None, None
    if cell_inputs is None:
        # An absence identity, never a measured feature cell or calibration claim.
        assessed = write(boundary, "competence_assessed", dict(
            scope_id=digest(["g6.review_cell.unavailable.v1"]), outside_scope=True, n=0, reason="unknown"))
        if assessed.status not in _STORED or not _observation_allowed():
            return "slow", assessed, None
        # Missing features do not authorize a trained claim or bypass the cold
        # audit gate. Only this call's fresh, attributed decision can be linked.
        mode, result = import_module("g6.harness.trained_route").cold_select(
            boundary, "unknown", None, competence_event=assessed.event_id, reason="invalid", unavailable=True)
        return mode, assessed, result
    risk = cell_inputs["risk"]
    cell = control_data.feature_cell(cell_inputs["language"], cell_inputs["ast_kind"],
                                    cell_inputs["test_loading"], risk, cell_inputs["oracle_mask"])
    registry = control_data.read_registry()
    if not _observation_allowed():
        return "slow", None, None
    assessed = control_data.write_competence(boundary, cell, registry)
    if assessed.status not in _STORED or not _observation_allowed():
        return "slow", assessed, None
    known = control_data.competence(cell, registry)
    if not _observation_allowed():
        return "slow", assessed, None
    # W2b part 2: an admitted, current routing policy, where the host mounts one; otherwise the cold rule as before.
    routed = import_module("g6.harness.trained_route").select(boundary, cell, risk, known,
                                                              competence_event=assessed.event_id)
    if routed is not None:
        return routed[0], assessed, routed[1]
    mode, result = import_module("g6.harness.trained_route").cold_select(
        boundary, risk, known, competence_event=assessed.event_id, reason=None)
    return mode, assessed, result


def write(boundary, kind, data, *, artifact_sha256="", refs=(), occurrence_id=None) -> WriteResult:
    """The typed writer, with attribution and its extended envelope kept intact."""
    try:
        if not _observation_allowed():
            return _missing()
        return typed_writer.append_typed(boundary.record, boundary.task, boundary.run, kind,
            session_id=boundary.session_id, phase=boundary.phase, invocation_id=boundary.invocation_id,
            data=data, artifact_sha256=artifact_sha256, refs=refs, occurrence_id=occurrence_id)
    except LETS_THROUGH:
        raise
    except Exception:  # ordinary record failures never affect the observed operation
        return _missing()


class _Boundary(EventBoundary):
    def write(self, kind, data):
        return write(self, kind, data)


@dataclass(frozen=True)
class _ReviewBoundary(_Boundary):
    # A review-only identity isolates fresh decisions when the sink records it.
    # It must not change the attribution expected from older optional envelopes.
    _record_invocation_id: str | None = None


def current() -> Frame | None:
    return _CURRENT.get()


def check_observer(root, ids, *, side, kind="suite", check_sha256=""):
    """Capture check identity before a review run; observe its raw result, never report text.

    A single file uses its byte digest (as receipt check_digests does). A suite of
    files hashes the requested selectors and their captured file digests together.
    Missing capture, frame or record leaves the review untouched.
    """
    frame = None
    ids = tuple(ids)

    def record_check(ran):
        try:
            if (frame is None or current() is not frame or not _observation_allowed() or not policy.enabled()[0]
                    or not check_sha256):
                return
            if not ran.get("isolation", {}).get("backend") or "seconds" not in ran:
                return  # A skipped/refused call is not an execution.
            from g6.workforce import repo_tests

            if "g6_observation" in ran:
                observed = repo_tests.read_observation(ran)
                if observed is None:
                    return
                # The observation runner returns this shape only after its unchanged-source
                # comparison; these are the same flags its receipt producer records.
                completed = observed["g6_observation"]["result"] in {"passed", "failed"}
                unchanged = True
            else:
                if type(ran.get("changed")) is not list:
                    return
                report = repo_tests.read_report(ran)
                # This event counts terminal executions, including failures. The runner's
                # completed flag still means pytest's clean exit and is never rewritten.
                completed = bool(report.valid and report.verdict in repo_tests.RAN and report.phases
                    and not report.data.get("degraded") and not report.data.get("collection_stopped")
                    and not report.omitted and not report.collection_errors
                    and all("teardown" in phases or phases.get("collection") == "skipped"
                            for phases in report.phases.values()))
                unchanged = not ran["changed"]
            from g6.workforce import receipt_store

            # Prefer the snapshot attached to this execution. A missing receipt does not
            # erase its evidence; a conflicting or malformed snapshot must not be replaced.
            if "check_digests" in ran:
                check_digests = ran["check_digests"]
            else:
                receipt = receipt_store.lookup_learning(ran.get("receipt", ""),
                    artifact_digest=ran.get("source_before", ""), _observations=True)
                check_digests = receipt.get("check_digests", {}) if receipt else {}
            sources = {node: check_digests.get(node.partition("::")[0]) for node in ids}
            if not sources or any(not isinstance(sha, str) or len(sha) != 64
                    or any(c not in "0123456789abcdef" for c in sha) for sha in sources.values()):
                return
            files = {node.partition("::")[0]: sha for node, sha in sources.items()}
            executed_sha256 = next(iter(files.values())) if len(files) == 1 else digest({
                "checks": list(ids), "sources": sources})
            if executed_sha256 != check_sha256:
                return  # The captured bytes were not the bytes the runner executed.
            verdict = observed["verdict"] if "g6_observation" in ran else report.verdict
            data = dict(check_sha256=executed_sha256, side=side, kind=kind,
                        verdict=verdict if verdict in {"passed", "failed", "not_run", "timed_out"} else "error",
                        completed=completed, source_unchanged=unchanged, seconds=ran["seconds"])
            if ran.get("receipt"):
                data["receipt_sha256"] = ran["receipt"]
            with frame._entry_lock:
                data["run_index"] = frame._check_run_index
                frame._check_run_index += 1
            frame.boundary.write("check_recorded", data)
        except LETS_THROUGH:
            raise
        except Exception:  # Ordinary recording failures never change the run or review result.
            pass

    try:
        frame = current()
        if frame is not None and _observation_allowed() and policy.enabled()[0] and not check_sha256:
            from g6.harness.workflow.evidence import source_digests

            sources = source_digests(root, ids)
            if sources and all(node in sources for node in ids):
                files = {node.partition("::")[0]: sha for node, sha in sources.items()}
                check_sha256 = next(iter(files.values())) if len(files) == 1 else digest({
                    "checks": list(ids), "sources": sources})
    except LETS_THROUGH:
        raise
    except Exception:
        check_sha256 = ""
    return record_check


def observe(frame, method, *args, **kwargs):
    """Ordinary observer failures preserve the dispatched work; host execution signals propagate."""
    try:
        return getattr(frame, method)(*args, **kwargs) if frame is not None and _observation_allowed() else None
    except LETS_THROUGH:
        raise
    except Exception:
        return None
    finally:
        if method == "snapshot" and args in (("before",), ("after",)):  # the prompt hook's opening and Stop's closing
            _improvement_checked(frame)
        if method == "snapshot" and args == ("after",):
            _improvement_draft(frame)


@contextmanager
def observing_entry(frame, entry, operation_sha256, args_sha256):
    """Fail open only for observation errors; preserve all work exceptions."""
    scope = state = None
    if frame is not None and _observation_allowed():
        try:
            scope = frame.entry(entry, operation_sha256, args_sha256)
            state = scope.__enter__()
        except LETS_THROUGH:
            raise
        except Exception:
            scope = None
    finished = False
    try:
        yield state
        finished = True
    finally:
        if scope is not None:
            try:
                scope.__exit__(*((None, None, None) if finished else sys.exc_info()))
            except LETS_THROUGH:
                raise
            except Exception:
                pass


def bound(repo, task) -> Frame | None:
    """Recover only one explicitly bound, still-open session for this exact task.

    Multiple host sessions are ambiguous. No latest-repository or prose-only guess
    is made. The session index must still name this task; polls use their job context.
    """
    try:
        if not policy.enabled()[0]:
            return None
        project, task_id = adapters.identities(repo, task)
        held = record.ProjectRecord(project)
        candidates = {}
        for event in held.events(task=task_id):
            if (event.kind != "state_bound" or type(event.data.get("w_version")) is not int
                    or event.data["w_version"] != 1):
                continue
            sid = event.data["session_id"]
            try:
                token = typed_writer._cleanup_legacy.set(False)
                try:
                    index = typed_writer.load_session(held, sid, task_id)
                finally:
                    typed_writer._cleanup_legacy.reset(token)
            except LETS_THROUGH:
                raise
            except (typed_writer.RecordUnreadable, ValueError, OSError):
                continue
            if (not index["closed"] and index["current_task"] == task_id
                    and index["next_seq"] > event.data["seq"]):
                prior = candidates.get(sid)
                if prior is None or prior.data["seq"] < event.data["seq"]:
                    candidates[sid] = event
        if len(candidates) != 1:
            return None
        sid, anchor = next(iter(candidates.items()))
        return Frame(EventBoundary(held, task_id, anchor.run, sid, anchor.data["phase"]),
                     Path(repo), task, attachments=INSTALL_ATTACHMENTS)
    except LETS_THROUGH:
        raise
    except Exception:
        return None


@contextmanager
def use(frame):
    token = _CURRENT.set(frame)
    try:
        yield frame
    finally:
        _reset(_CURRENT, token)


@contextmanager
def reviewing(trigger, *, repo=None, base="HEAD", task=None):
    """Open the bound review's readings without changing work or suppressing its errors.

    The latest bound checkpoint is attribution, not fresh artifact evidence. With
    no checkpoint yet, the task identity marks that absence. Stages draw no runs
    or requests from this meter in 0.4.0.
    """
    import sys

    scope = frame = None
    try:
        frame = current()
        if frame is not None and _observation_allowed():
            try:
                states = [e for e in frame._events() if e.kind == "state_bound" and e.task == frame.boundary.task]
            except LETS_THROUGH:
                raise
            except Exception:
                # Checkpoint attribution may be unavailable while review work
                # still runs. Open its scope so unreadable history reports the
                # same slow/not_recorded route as the direct Python door.
                states = []
            checkpoint = (max(states, key=lambda e: e.data["seq"]).data["checkpoint_sha256"]
                          if states else digest(["g6.review.no_checkpoint.v1", frame.boundary.task]))
            if _observation_allowed():
                from g6.harness import control

                inputs = control.cell_inputs(frame.repo if repo is None else repo, base,
                                             frame.task if task is None else task)
                scope = frame.open_review(trigger, checkpoint, cell_inputs=inputs)
                scope.__enter__(readings_only=True)
    except LETS_THROUGH:
        raise
    except Exception:
        scope = None
    try:
        yield
    finally:
        if scope is not None:
            try:
                scope.__exit__(*sys.exc_info())
            except LETS_THROUGH:
                raise
            except Exception:
                pass  # Ordinary observation failures preserve the review result or work exception.
        if trigger == "mcp":  # a Stop review is followed by the Stop hook's closing snapshot, which checks
            _improvement_checked(frame)


def bind(session_id_raw, repo, task, base, *, client, phase, protection_root=None, attachments=None) -> Frame | None:
    """Find the host session's tool_calls run. An unavailable record yields no frame. An operator stop or an unconfirmed
    process cleanup raised inside it (its git command for the repository's top folder) is raised (``LETS_THROUGH``)."""
    try:
        if not policy.enabled()[0] or type(session_id_raw) is not str or not session_id_raw:
            return None
        if not typed_schema.accepts(typed_schema.COMMON["phase"], phase):
            return None
        session_id = hashlib.sha256(session_id_raw.encode("utf-8")).hexdigest()
        project, task_id = adapters.identities(repo, task)
        held = record.ProjectRecord(project)
        baseline = hashlib.sha256(base.encode("utf-8")).hexdigest() if base else ""
        if not _observation_allowed():
            return None
        run = held.start_run(task_id, "tool_calls", "coding:" + session_id,
                             baseline_sha256=baseline, at=record.now())
        if not held.run_chain(task_id, run).exists():
            return None
        return Frame(EventBoundary(held, task_id, run, session_id, phase), Path(repo), task,
                     client=client, protection_root=protection_root, attachments=attachments)
    except LETS_THROUGH:
        raise
    except Exception:
        return None


@dataclass
class Entry:
    """The dispatcher supplies its actual terminal status, without copying its reply."""
    start: WriteResult
    status: str = "completed"
    code: str = "none"
    result_sha256: str = ""
    finish: WriteResult | None = None


def effective_review_meters(held, task, run):
    """Return (effective review snapshots, read status), without writes or cached state.

    A fast meter is presumed discarded until its own invocation links its
    original fast decision and a snapshot. Labels alone never establish it.
    Every consumer interpreting review meters must use this reader; raw event
    listings remain audit history. Unreadable chains establish no effective meter.
    """
    try:
        events = tuple(held.events(task=task, run=run))
        labels = tuple(held.annotations(task))
        events = tuple(event for event in events if event.task == task and event.run == run)
        by_id = {event.event_id: event for event in events}
        snapshots = {event.event_id: event for event in events
                     if event.kind == "budget_snapshot" and event.data.get("scope") == "review"}
        discarded = {event.data.get("target") for event in labels
                     if event.task == task and event.kind == "annotation"
                     and event.data.get("note") == "DISCARDED"}
        latest_modes, original_modes, meter_keys = {}, {}, {}
        for event in events:
            if event.kind != "mode_selected" and event.event_id not in snapshots:
                continue
            attribution = tuple(event.data.get(key) for key in ("session_id", "phase", "invocation_id"))
            if event.kind == "mode_selected":
                latest_modes[attribution] = event
            else:
                # One entry may contain sequential reviews: invocation equality
                # alone cannot make an earlier review's decision this one's.
                original_modes[event.event_id] = latest_modes.get(attribution)
                meter_keys[event.event_id] = (event.data.get("session_id"), event.data.get("meter_id"))
                # Legacy rows may hold lists. Validate even unlinked/slow keys
                # inside this fail-closed block, before returning any readings.
                hash(meter_keys[event.event_id])
                if (any(field not in event.data for field in ("requests", "max_seconds"))
                        or type(event.data.get("complete")) is not bool):
                    return (), "G6_E_WORKFLOW_RECORD_UNREADABLE"
                for field in ("requests", "runs", "seconds", "max_requests", "max_runs", "max_seconds",
                              "input_tokens", "output_tokens", "max_input_tokens", "max_output_tokens"):
                    if (field in event.data and not typed_schema.accepts(
                            typed_schema.REGISTRY["budget_snapshot"][field], event.data[field])):
                        return (), "G6_E_WORKFLOW_RECORD_UNREADABLE"
        committed = set()
        for event in events:
            if event.kind != "review_invoked":
                continue
            anchor = snapshots.get(event.data.get("budget_event"))
            mode = by_id.get(event.data.get("mode_event"))
            if (anchor is None or anchor.event_id in discarded or mode is None
                    or mode.kind != "mode_selected" or mode.data.get("mode") != "fast"
                    or original_modes[anchor.event_id] is not mode
                    or not typed_schema.accepts("H", event.data.get("invocation_id"))
                    or not typed_schema.accepts("H", event.data.get("session_id"))
                    or any(anchor.data.get(key) != event.data.get(key)
                           or mode.data.get(key) != event.data.get(key)
                           for key in ("session_id", "phase", "invocation_id"))):
                continue
            # Both references must precede the original commit, in write order.
            positions = [row.data.get("seq") for row in (mode, anchor, event)]
            if (all(type(position) is int for position in positions)
                    and positions[0] < positions[1] < positions[2]):
                committed.add(meter_keys[anchor.event_id])
        effective = []
        for event in snapshots.values():
            data = event.data
            slow = (data.get("max_seconds"), data.get("max_requests"), data.get("max_runs")) == (
                SLOW_REVIEW.seconds, SLOW_REVIEW.requests, SLOW_REVIEW.runs)
            if event.event_id not in discarded and (slow or meter_keys[event.event_id] in committed):
                effective.append(event)
        return tuple(effective), None
    except LETS_THROUGH:
        raise
    except Exception:
        # Storage-readable legacy rows can still have unusable semantic keys.
        # Ordinary interpretation failures prove no meter; host stops escape.
        return (), "G6_E_WORKFLOW_RECORD_UNREADABLE"


class Review:
    """One review meter; product callers open readings without enforcing guards."""

    def __new__(cls, boundary, *args, **kwargs):
        instance = super().__new__(cls)
        instance._direct_opened = None
        if kwargs.get("_opened", _NO_OPENING_BASELINE) is _NO_OPENING_BASELINE:
            # Direct callers need the same preconstruction history as Frame
            # callers. Link status cannot tell when an unlinked decision ran.
            try:
                from g6.harness import trained_route

                events = trained_route._cold_events(boundary)
                if events is not None:
                    instance._direct_opened = frozenset(event.event_id for event in events)
            except LETS_THROUGH:
                raise
            except Exception:
                pass  # Unknown history cannot authorize a decision or link.
        return instance

    def __init__(self, boundary, trigger, checkpoint_sha256, *, cell_inputs=None,
                 minimum_seconds=0.0, cleanup_confirmed=False, _opened=_NO_OPENING_BASELINE):
        self._owning_invocation = boundary.invocation_id
        # Keep the record's original attribution separate from the identity
        # that distinguishes this review's fresh decisions from another's.
        if boundary.invocation_id is None:
            boundary = _ReviewBoundary(boundary.record, boundary.task, boundary.run,
                boundary.session_id, boundary.phase,
                digest(["g6.session_frame.review.v1", uuid.uuid4().hex]), boundary.invocation_id)
        self.boundary = boundary
        self.mode = "slow"
        self.competence = self.mode_result = self.invoked = None
        self.record_error = None
        self.trigger, self.checkpoint_sha256 = trigger, checkpoint_sha256
        self.minimum_seconds, self.cleanup_confirmed = minimum_seconds, cleanup_confirmed
        self._scope = None
        self._entered = False
        self._depth = 0
        self._lock = threading.Lock()
        self._token = None
        # Pending route state belongs to this constructor, including stops at
        # the optional import immediately before taken(). Isolate it before
        # _control can fail and restore the surrounding context on every exit.
        route_state = window_state = None
        self._opened = None
        try:
            from g6.harness import trained_route

            route_state = trained_route._ROUTE
            window_state = trained_route._WINDOW
            events = trained_route._cold_events(boundary)
            if events is not None:
                # Both entry paths captured history before this constructor;
                # retain it so this read cannot hide a newly appended decision.
                if _opened is _NO_OPENING_BASELINE:
                    self._opened = self._direct_opened
                else:
                    self._opened = _opened
        except LETS_THROUGH:
            raise
        except Exception:
            pass
        route_token = route_state.set(None) if route_state is not None else None
        window_token = window_state.set((boundary, self._opened)) if window_state is not None else None
        try:
            try:
                mode, self.competence, result = _control(boundary, cell_inputs)
                if self.competence is not None and self.competence.status in _STORED:
                    self.mode_result = result
                    if result is not None and result.status in _STORED and mode in ("fast", "slow"):
                        self.mode = mode
            except LETS_THROUGH:
                raise
            except Exception:
                self.mode_result = None
            #: The route consumer's answer (healthy unmounted feature cells retain None).
            self.route = None
            try:
                from importlib import import_module

                self.route = import_module("g6.harness.trained_route").taken()
                if (self.route is not None and self.route["router"] == "cold_rule"
                        and self.competence is not None and self.competence.status in _STORED):
                    # Cold routing and permission to link its audit event are separate.
                    self.mode = self.route["mode"]
            except LETS_THROUGH:
                raise
            except Exception:
                pass
            if self._opened is None:
                self.mode, self.mode_result = "slow", None
                self.route = dict(router="cold_rule", mode="slow", reason="not_recorded")
        finally:
            if window_state is not None:
                window_state.reset(window_token)
            if route_state is not None:
                route_state.reset(route_token)
        # Prove labels writable before any fast snapshot exists. A missing link
        # still makes that meter void to every later effective_review_meters read.
        if self.mode == "fast" and _observation_allowed() and hasattr(boundary.record, "annotate"):
            if not self._annotate_meter(self.competence.event_id, "PROVISIONAL"):
                self.mode, self.mode_result = "slow", None
                self.route = dict(router="cold_rule", mode="slow", reason="not_recorded")
                self._annotation_failed("fast review could not be marked PROVISIONAL")
        # One effective meter. A late ambiguity discards this opening before work begins.
        self.budget = SharedBudget(FAST_REVIEW if self.mode == "fast" else SLOW_REVIEW, boundary)

    def _annotate_meter(self, target, label):
        """Both labels share the existing attributed annotation shape; stops escape."""
        try:
            held = self.boundary.record
            note = dict(target=target, note=label, by="g6.review")
            return held.annotate(record.Event(
                project=held.project, task=self.boundary.task, run=self.boundary.run,
                event_id=record.event_id(self.boundary.run, "annotation", digest(note)),
                kind="annotation", at=record.now(), provenance="attributed_label",
                sources=(record.workflow_source(held.project),), baseline_sha256="",
                artifact_sha256=self.checkpoint_sha256, data=note)) is True
        except LETS_THROUGH:
            raise
        except Exception:
            return False

    def _annotation_failed(self, detail):
        self.record_error = "G6_E_WORKFLOW_RECORD_UNREADABLE"
        warnings.warn("G6_E_WORKFLOW_RECORD_UNREADABLE: " + detail, RuntimeWarning, stacklevel=2)

    def _mode_is_current(self):
        """The final read closes this review's decision window immediately before its link."""
        try:
            from g6.harness import trained_route

            events = trained_route._cold_events(self.boundary)
            if events is None or self._opened is None:
                return False
            matches = [event for event in events if trained_route._fresh_mode(
                self.boundary, event, self._opened, self.competence.event_id, self.mode_result.event_id)]
            return len(matches) == 1 and matches[0].event_id == self.mode_result.event_id
        except LETS_THROUGH:
            raise
        except Exception:
            return False

    def _discard_opening(self):
        """Close the unused meter; a failed correction remains an explicit audit failure."""
        self._scope.__exit__(None, None, None)
        recorded = True
        for result in self.budget.writes:
            if not _observation_allowed():
                recorded = False
                break
            if result.status not in _STORED:
                continue
            if not self._annotate_meter(result.event_id, "DISCARDED"):
                recorded = False
        if not recorded:
            self._annotation_failed("unused review meter could not be marked DISCARDED")
        return recorded

    @contextmanager
    def _readings(self):
        if _observation_allowed():
            self.budget.snapshot()
        try:
            yield self.budget
        finally:
            # No stages drew on this meter; cleanup/accounting completeness is unknown.
            if _observation_allowed():
                self.budget.snapshot()

    def __enter__(self, *, readings_only=False):
        with self._lock:
            if self._depth > 0:
                self._depth += 1
                return self
            if self._entered:
                raise ValueError("a review context can be entered only once")
            self._entered = True
            self._scope = (self._readings() if readings_only else
                           self.budget.work(minimum_seconds=self.minimum_seconds,
                                            cleanup_confirmed=self.cleanup_confirmed))
            self._scope.__enter__()
            entered = False
            try:
                self._token = _REVIEW.set(self)
                self._depth = 1
                before = self.budget.writes[0] if self.budget.writes else None
                if (_observation_allowed() and self.mode_result
                        and self.mode_result.status in _STORED):
                    # An unreadable/missing budget is not an absent decision.
                    # Always close the decision window before considering its
                    # separate opening-budget prerequisite for the link.
                    current_mode = self._mode_is_current()
                    if current_mode and before and before.status in _STORED:
                        self.invoked = write(self.boundary, "review_invoked", dict(
                            checkpoint_sha256=self.checkpoint_sha256, trigger=self.trigger,
                            budget_event=before.event_id, mode_event=self.mode_result.event_id),
                            artifact_sha256=self.checkpoint_sha256)
                    else:
                        self.mode, self.mode_result = "slow", None
                        self.route = dict(router="cold_rule", mode="slow", reason="not_recorded")
                        self._discard_opening()
                        self.budget = SharedBudget(SLOW_REVIEW, self.boundary)
                        self._scope = (self._readings() if readings_only else self.budget.work(
                            minimum_seconds=self.minimum_seconds, cleanup_confirmed=self.cleanup_confirmed))
                        self._scope.__enter__()
                entered = True
            finally:
                if not entered:
                    try:
                        self._scope.__exit__(*sys.exc_info())
                    finally:
                        self._depth = 0
                        if self._token is not None:
                            _reset(_REVIEW, self._token)
        return self

    def __exit__(self, *exc):
        with self._lock:
            if self._depth > 1:
                self._depth -= 1
                return False
            try:
                return self._scope.__exit__(*exc)
            finally:
                self._depth = 0
                if self._token is not None:
                    _reset(_REVIEW, self._token)


class Frame:
    """Attribution and protected baselines for one host session and resolved task.

    Bootstrap must explicitly supply immutable attachments before scans can be complete.
    The default installation root is this running package's source root, never repo.
    """

    _unsaved = False
    _held = False
    _seen_state = False
    _newest = None
    _composition = None
    _full_composition = None
    _last_observation_at = None
    _reusable_observation = None
    _snapshot_moment = None

    def __init__(self, boundary, repo, task, *, client="unknown", protection_root=None, attachments=None):
        self._boundary = _Boundary(boundary.record, boundary.task, boundary.run,
                                   boundary.session_id, boundary.phase, boundary.invocation_id)
        self.session_id, self.repo, self.task, self.phase = boundary.session_id, Path(repo), task, boundary.phase
        self.client = client if client in ("codex", "claude_code") else "unknown"
        self.protection_root = Path(protection_root) if protection_root is not None else Path(__file__).parents[2]
        self.attachments = attachments
        self._baseline = self._previous = None
        self._state_valid = True
        self._breached = False
        self._entries = Counter()
        self._entry_lock = threading.Lock()
        self._check_run_index = 0
        self._tool_protection = None
        self._tool_inventory_lock = threading.Lock()
        if attachments is not None:
            self._restore()

    @property
    def boundary(self):
        active = _INVOCATION.get()
        with self._entry_lock:
            valid = active and active[0] is self and self._entries[active[1]] > 0
        return replace(self._boundary, invocation_id=active[1]) if valid else self._boundary

    def _events(self):
        if not policy.enabled()[0]:
            return []
        boundary = self.boundary
        held = boundary.record
        if not held.run_chain(boundary.task, boundary.run).exists():
            return []
        # The atomic document needs no writer lock to read. Opening an absent
        # session must not create a sessions directory or a lock file.
        token = typed_writer._cleanup_legacy.set(False)
        try:
            usage = typed_writer.load_accounting(held, self.session_id)
        finally:
            typed_writer._cleanup_legacy.reset(token)
        runs = {(task, f"{run:032x}") for task, run in usage["runs"]} | {(boundary.task, boundary.run)}
        events = []
        for task, run in sorted(runs):
            for entry in held.run_chain(task, run).entries():
                body = entry["body"]
                data = body["data"]
                if (body["kind"] in typed_schema.REGISTRY and type(data.get("w_version")) is int
                        and data["w_version"] == 1 and data.get("session_id") == self.session_id):
                    try:
                        events.append(record.Event.from_body(body))
                    except record.EventRefused:
                        continue
        return events

    @staticmethod
    def _duplicate(event):
        return WriteResult("duplicate", event.event_id, seq=event.data["seq"], missing=event.missing)

    def open(self, *, settings_sha256=None, installed_manifest_sha256=None):
        """Once per session. Default settings digest covers this frame's configuration only."""
        try:
            events = self._events()
            existing = next((e for e in events if e.kind == "session_open"), None)
            if existing:
                return self._duplicate(existing)
            data = dict(client=self.client, author_family={"codex": "codex", "claude_code": "claude"}.get(
                self.client, "unknown"), settings_sha256=settings_sha256 if settings_sha256 is not None else
                digest(["g6.session_frame.settings.v1", self.client]),
                store_id=digest(["g6.session_frame.store.v1", self.boundary.record.project]),
                hooks_observed=any(e.kind == "hook_observed" for e in events))
            if installed_manifest_sha256 is not None:
                data["installed_manifest_sha256"] = installed_manifest_sha256
            first = min(events, key=lambda e: e.data["seq"], default=None)
            boundary = replace(self.boundary, task=first.task, run=first.run) if first else self.boundary
            result = write(boundary, "session_open", data,
                           occurrence_id=digest(["g6.session_frame.open.v1", self.session_id]))
            if result.status == "missing" and result.missing == ("retry_mismatch",):
                existing = next((e for e in self._events() if e.kind == "session_open"), None)
                if existing:
                    return self._duplicate(existing)
            return result
        except LETS_THROUGH:
            raise
        except Exception:
            return _missing()

    def hook(self, event):
        """A closed event name or normalised host mapping; occurrence_id identifies a replay."""
        try:
            source = event if isinstance(event, Mapping) else {"event": event}
            data = dict(event=source.get("event"), input_schema=source.get("input_schema", "valid"))
            if "stop_hook_active" in source:
                data["stop_hook_active"] = source["stop_hook_active"]
            return write(self.boundary, "hook_observed", data, occurrence_id=source.get("occurrence_id"))
        except LETS_THROUGH:
            raise
        except Exception:
            return _missing()

    def turn_open(self, checkpoint_sha256):
        """A host prompt is a new turn even when its words are identical."""
        try:
            turns = [e for e in self._events() if e.kind == "turn_open"]
            parent = max(turns, key=lambda e: e.data["seq"], default=None)
            data = dict(turn_id=digest(uuid.uuid4().hex), checkpoint_sha256=checkpoint_sha256,
                        inventory_source="host_hook")
            if parent is not None:
                data["parent_turn_event"] = parent.event_id
            return write(self.boundary, "turn_open", data)
        except LETS_THROUGH:
            raise
        except Exception:
            return _missing()

    def turn_close(self, checkpoint_sha256, *, tool_event=None, changed_files=None, finish=True):
        """Snapshot-only changes do not establish an edit-tool inventory or a check receipt."""
        try:
            events = self._events()
            turns = [e for e in events if e.kind == "turn_open" and e.task == self.boundary.task]
            turn = max(turns, key=lambda e: e.data["seq"], default=None)
            if turn is None or any(e.kind == "turn_close" and e.data["turn_id"] == turn.data["turn_id"]
                                   for e in events):
                return _missing()
            edits = [e for e in events if e.kind == "edit_observed" and e.data["turn_id"] == turn.data["turn_id"]]
            previous = max(edits, key=lambda e: e.data["seq"], default=None)
            before = previous.data["after_sha256"] if previous is not None else turn.data["checkpoint_sha256"]
            data = dict(turn_id=turn.data["turn_id"], checkpoint_sha256=checkpoint_sha256, status="unknown")
            edit = None
            if before != checkpoint_sha256 and tool_event is not None and changed_files is not None:
                count = changed_files() if callable(changed_files) else changed_files
                edit = write(self.boundary, "edit_observed", dict(turn_id=turn.data["turn_id"],
                    tool_event=tool_event, before_sha256=before, after_sha256=checkpoint_sha256,
                    changed_files=count, observation="snapshot_only"))
                if edit.status in _STORED:
                    data.update(first_edit_event=edit.event_id, last_edit_event=edit.event_id)
            if edits:
                data["first_edit_event"] = min(edits, key=lambda e: e.data["seq"]).event_id
                if edit is None or edit.status not in _STORED:
                    data["last_edit_event"] = previous.event_id
            return write(self.boundary, "turn_close", data) if finish else edit
        except LETS_THROUGH:
            raise
        except Exception:
            return _missing()

    @contextmanager
    def entry(self, entry, operation_sha256, args_sha256, *, occurrence_id=None):
        derived = occurrence_id is not None and typed_schema.accepts("H", occurrence_id)
        invocation = digest(["g6.session_frame.invocation.v1", occurrence_id if derived else uuid.uuid4().hex])
        boundary = replace(self._boundary, invocation_id=invocation)
        state = Entry(_missing())
        token = None
        started = time.monotonic()
        counted = False
        finished = False
        try:
            with self._entry_lock:
                self._entries[invocation] += 1
                counted = True
            token = _INVOCATION.set((self, invocation))
            state.start = write(boundary, "entry_started", dict(
                entry=entry, operation_sha256=operation_sha256, args_sha256=args_sha256), occurrence_id=occurrence_id)
            yield state
            finished = True
        finally:
            exc = None if finished else sys.exception()
            if exc is not None:
                state.status, state.code = "error", "internal"
                named = {cls.__name__ for cls in type(exc).__mro__}
                if (not isinstance(exc, Exception)
                        or "ExecutionInterrupted" in named and getattr(exc, "stopped", False) is True):
                    state.status, state.code = "cancelled", "stopped"
                elif "ContainmentFailure" in named:
                    state.code = "isolation"
                elif "BudgetExhausted" in named:
                    state.status, state.code = "refused", "budget"
                elif isinstance(exc, TimeoutError):
                    state.status, state.code = "timeout", "budget"
            try:
                if state.start.status in _STORED:
                    data = dict(start_event=state.start.event_id, status=state.status, code=state.code,
                                seconds=max(0.0, time.monotonic() - started))
                    if state.result_sha256:
                        data["result_sha256"] = state.result_sha256
                    state.finish = write(boundary, "entry_finished", data, occurrence_id=occurrence_id)
                else:
                    state.finish = _missing()
            finally:
                if counted:
                    with self._entry_lock:
                        self._entries[invocation] -= 1
                        if self._entries[invocation] == 0:
                            del self._entries[invocation]
                if token is not None:
                    _reset(_INVOCATION, token)

    def open_review(self, trigger, checkpoint_sha256, *, cell_inputs=None,
                    minimum_seconds=0.0, cleanup_confirmed=False) -> Review:
        active = _REVIEW.get()
        boundary = self.boundary
        if (active is not None and active._depth > 0 and active.boundary.session_id == self.session_id
                and active.boundary.record.project == boundary.record.project
                and active.boundary.task == boundary.task and active.boundary.run == boundary.run
                and active._owning_invocation == boundary.invocation_id):
            return active
        opened = None
        try:
            from g6.harness import trained_route

            events = trained_route._cold_events(boundary)
            if events is not None:
                opened = frozenset(event.event_id for event in events)
        except LETS_THROUGH:
            raise
        except Exception:
            pass  # Unknown history cannot authorize a decision or link.
        return Review(boundary, trigger, checkpoint_sha256, cell_inputs=cell_inputs,
                      minimum_seconds=minimum_seconds, cleanup_confirmed=cleanup_confirmed, _opened=opened)

    def bind_state(self, checkpoint_sha256, base_sha256, candidate_sha256, status):
        try:
            binding = digest(["g6.session_frame.binding.v1", self.session_id, self.boundary.record.project,
                              self.boundary.task, checkpoint_sha256, base_sha256, candidate_sha256])
            states = [e for e in self._events() if e.kind == "state_bound"]
            parent = max(states, key=lambda e: e.data["seq"]) if states else None
            if parent and parent.data["binding_sha256"] == binding and parent.data["status"] == status:
                return self._duplicate(parent)
            step = parent.data["step_index"] + 1 if parent else 0
            data = dict(binding_sha256=binding, checkpoint_sha256=checkpoint_sha256,
                        base_sha256=base_sha256, candidate_sha256=candidate_sha256, status=status, step_index=step)
            if parent:
                data["parent_state_event"] = parent.event_id
            return write(self.boundary, "state_bound", data, artifact_sha256=checkpoint_sha256,
                         occurrence_id=digest(["g6.session_frame.state.v1", binding, status, step]))
        except LETS_THROUGH:
            raise
        except Exception:
            return _missing()

    def close(self, *, end="unknown", trustworthy_end=False, inventories_complete=False,
              meter_complete=False, terminal_event=None):
        try:
            with self._entry_lock:
                if any(count > 0 for count in self._entries.values()):
                    return _missing()
            active = _INVOCATION.get()
            if active:
                frame, invocation = active
                with frame._entry_lock:
                    if (frame._entries[invocation] > 0 and frame.session_id == self.session_id
                            and frame._boundary.record.project == self._boundary.record.project):
                        return _missing()
            events = self._events()
            existing = next((e for e in events if e.kind == "session_close"), None)
            if existing:
                return self._duplicate(existing)
            data = dict(turn_count=sum(e.kind == "turn_open" for e in events),
                        entry_count=sum(e.kind == "entry_started" for e in events), event_count=len(events) + 1,
                        inventories_complete=bool(trustworthy_end and inventories_complete),
                        meter_complete=bool(trustworthy_end and meter_complete),
                        end=end if trustworthy_end else "unknown")
            if terminal_event is not None:
                data["terminal_event"] = terminal_event
            return write(self.boundary, "session_close", data,
                         occurrence_id=digest(["g6.session_frame.close.v1", self.session_id]))
        except LETS_THROUGH:
            raise
        except Exception:
            return _missing()

    def _scan(self):
        self._full_composition = None
        saved = self._load_inventory()
        rescan = getattr(protection, "rescan", None)
        if saved is not None and callable(rescan):
            inventory, previous = saved
            try:
                result = rescan(inventory, attachments=self.attachments,
                                workflow_root=self.boundary.record.root.parent)
                manifest = result.manifest
                if (result.outcome == "hashed" and manifest is not None and manifest.status == "complete"
                        and manifest.sha256 == previous.sha256 and manifest.set_sha256 == previous.set_sha256):
                    self._composition = saved
                    return manifest
            except LETS_THROUGH:
                raise
            except Exception:
                pass
        inventory = (self.tool_inventory() if self._snapshot_moment == "before" else
            protection.compose_protected_set(self.protection_root, attachments=self.attachments,
                                             workflow_root=self.boundary.record.root.parent))
        manifest = protection.scan_manifest(inventory)
        self._full_composition = inventory, manifest
        if inventory.status == "complete" and manifest.status == "complete":
            self._composition = inventory, manifest
        return manifest

    def tool_inventory(self):
        """Freeze classification scope once per session; snapshot scans still refresh it.

        Native hooks reconstruct Frames in separate processes. Keep this memo separate
        from snapshot state: a tool-only composition establishes no before attestation.
        payload_sha256 hashes the canonical policy payload including its session/project
        binding; rejecting a memo forces a fresh composition, even with a saved snapshot.
        """
        from g6.harness.workflow._store import plain, write_whole

        with self._tool_inventory_lock:
            if self._tool_protection is not None:
                return self._tool_protection
            path = self._tool_inventory_path()
            binding = digest(["g6.session_frame.tool_inventory.v1", self.boundary.record.project,
                self.session_id, str(self.protection_root.absolute()),
                str(self.boundary.record.root.parent.absolute()), self.attachments or ()])

            def read():
                present = plain(path)
                inventory = None
                if present:
                    if plain_file(path).st_size > _MAX_MANIFEST_BYTES:
                        raise ValueError("oversized tool inventory")
                    with path.open("rb") as handle:
                        raw = handle.read(_MAX_MANIFEST_BYTES + 1)
                    try:
                        body = json_value(raw)
                        if (type(body) is not dict or set(body) != {
                                "binding", "policy", "patterns", "bound", "complete", "attachments", "paths",
                                "status", "unsafe", "payload_sha256"}):
                            raise ValueError("damaged tool inventory")
                        payload_sha256 = body.pop("payload_sha256")
                        if (body["binding"] != binding or payload_sha256 != digest(body)
                                or body["status"] not in ("complete", "incomplete", "unsafe")
                                or type(body["complete"]) is not bool or type(body["policy"]) is not bool
                                or any(type(body[key]) is not list or any(type(word) is not str for word in body[key])
                                       for key in ("patterns", "bound", "attachments", "paths", "unsafe"))
                                or body["paths"] != sorted(set(body["paths"]))
                                or any(not typed_schema.accepts("H", value) for value in body["unsafe"])
                                or body["status"] == "complete" and (not body["policy"] or not body["complete"])):
                            raise ValueError("damaged tool inventory")
                        inventory = protection.ProtectedInventory(self.protection_root.absolute(),
                            ProtectedSet(tuple(body["patterns"]), tuple(body["bound"]), complete=body["complete"])
                                if body["policy"] else None,
                            tuple(body["attachments"]), str(self.boundary.record.root.parent.absolute()),
                            tuple(body["paths"]), body["status"], tuple(body["unsafe"]))
                    except (ValueError, TypeError, KeyError):
                        pass  # Discard damage or a foreign binding and compose afresh below.
                return inventory, present

            inventory, present = read()
            if inventory is None:
                saved = None if present else self._full_composition or self._composition or self._load_inventory()
                inventory = saved[0] if saved is not None else protection.compose_protected_set(
                    self.protection_root, attachments=self.attachments or (),
                    workflow_root=self.boundary.record.root.parent)
                # Prepare the complete write before creating its lock. Reads of
                # an existing memo and observations with no write allowance are inert.
                payload = dict(binding=binding, policy=inventory.policy is not None,
                    patterns=list(inventory.policy.patterns) if inventory.policy else [],
                    bound=list(inventory.policy.bound) if inventory.policy else [],
                    complete=inventory.policy.complete if inventory.policy else False,
                    attachments=list(inventory.attachments), paths=list(inventory.paths),
                    status=inventory.status, unsafe=list(inventory.unsafe))
                body = canonical(dict(payload, payload_sha256=digest(payload)))
                if len(body.encode("utf-8")) > _MAX_MANIFEST_BYTES:
                    raise ValueError("oversized tool inventory")
                plain(path.with_name(path.name + ".part"))
                if _observation_allowed():
                    with typed_writer._locked(path.with_name(path.name + policy.SESSION_WRITER)):
                        # Another process may have published while we composed.
                        saved, _ = read()
                        if saved is not None:
                            inventory = saved
                        elif _observation_allowed():
                            write_whole(path, body)
            self._tool_protection = inventory
            return inventory

    def _tool_inventory_path(self):
        return self._inventory_path().with_suffix(".tool.json")

    def _state_path(self):
        home = state_path()
        folder = hashlib.sha256(self.session_id.encode("utf-8")).hexdigest()[:32]
        name = digest(["g6.session_frame.manifest.v1", self._boundary.record.project,
                       self.session_id]) + ".frame.json"
        return contained(home, Path("completion_loop", folder, name), refuse_links=True)

    def _inventory_path(self):
        path = self._state_path()
        name = digest(["g6.session_frame.inventory.v1", self.boundary.record.project,
                       self.session_id]) + ".inventory.json"
        return contained(state_path(), path.parent / name, refuse_links=True)

    def _load_inventory(self):
        """Load a composition only through a complete, stored manifest anchor."""
        try:
            if (not self._state_valid or not self._baseline or self._baseline[1].status not in _STORED
                    or self._baseline[0].status != "complete"):
                return None
            path = self._inventory_path()
            if plain_file(path).st_size > _MAX_MANIFEST_BYTES:
                return None
            with path.open("rb") as handle:
                raw = handle.read(_MAX_MANIFEST_BYTES + 1)
            if len(raw) > _MAX_MANIFEST_BYTES:
                return None
            body = json_value(raw)
            if (type(body) is not dict or set(body) != {"schema", "patterns", "bound", "complete", "attachments", "paths"}
                    or body["schema"] != "g6.session_frame.inventory.v1" or body["complete"] is not True
                    or any(type(body[key]) is not list or any(type(word) is not str for word in body[key])
                           for key in ("patterns", "bound", "attachments", "paths"))
                    or body["paths"] != sorted(set(body["paths"]))):
                return None
            inventory = protection.ProtectedInventory(Path(self.protection_root).absolute(),
                ProtectedSet(tuple(body["patterns"]), tuple(body["bound"]), complete=True),
                tuple(body["attachments"]), str(Path(self.boundary.record.root.parent).absolute()),
                tuple(body["paths"]), "complete")
            # The latest complete saved observation anchors a replacement composition.
            pair = self._previous if (self._previous and self._previous[1].status in _STORED
                                      and self._previous[0].status == "complete") else self._baseline
            manifest = pair[0]
            if (inventory.sha256 == manifest.set_sha256
                    and inventory.paths == tuple(e.path for e in manifest.entries)):
                return inventory, manifest
        except LETS_THROUGH:
            raise
        except Exception:
            pass
        return None

    def _save_inventory(self, observation):
        """Optional acceleration; an inventory save failure never changes an observation."""
        try:
            if (not _observation_allowed() or self._full_composition is None or self._unsaved
                    or observation.snapshot.status not in _STORED):
                return
            inventory, manifest = self._full_composition
            if (manifest.status != "complete" or inventory.status != "complete" or inventory.policy is None
                    or inventory.sha256 != manifest.set_sha256
                    or inventory.paths != tuple(e.path for e in manifest.entries)):
                return
            from g6.harness.workflow._store import plain, write_whole

            path = self._inventory_path()
            plain(path)
            plain(path.with_name(path.name + ".part"))
            body = canonical(dict(schema="g6.session_frame.inventory.v1", patterns=list(inventory.policy.patterns),
                bound=list(inventory.policy.bound), complete=True, attachments=list(inventory.attachments),
                paths=list(inventory.paths)))
            if len(body.encode("utf-8")) <= _MAX_MANIFEST_BYTES and _observation_allowed():
                write_whole(path, body)
        except LETS_THROUGH:
            raise
        except Exception:
            pass

    def _read_state(self):
        path = self._state_path()
        try:
            os.lstat(path)
        except FileNotFoundError:
            return None
        if plain_file(path).st_size > _MAX_MANIFEST_BYTES:
            raise ValueError
        with path.open("rb") as handle:
            raw = handle.read(_MAX_MANIFEST_BYTES + 1)
        if len(raw) > _MAX_MANIFEST_BYTES:
            raise ValueError
        body = json_value(raw)
        if (set(body) - {"held"} != {"schema", "baseline", "previous"}
                or body["schema"] != "g6.session_frame.manifest.v1" or type(body.get("held", False)) is not bool):
            raise ValueError
        return body

    def _saved_held(self):
        try:
            body = self._read_state()
            if body is not None:
                self._decode_manifest(body["baseline"])
                self._decode_manifest(body["previous"])
                return body.get("held", False)
        except LETS_THROUGH:
            raise
        except OSError:
            raise
        except Exception:
            return True
        return self._seen_state

    def _restore(self):
        try:
            events = self._events()
            self._breached = self._breached or any(
                e.kind == "protected_snapshot" and e.data["status"] == "changed"
                or e.kind == "protected_breach" and e.data["action"] == "stop_improvement" for e in events)
            self._newest = max((e for e in events if e.kind == "protected_snapshot"),
                               key=lambda e: e.data["seq"], default=None)
            body = self._read_state()
            if body is None:
                if self._baseline is not None:
                    raise ValueError
                return
            self._seen_state = True
            self._held = self._held or body.get("held", False)
            self._breached = self._breached or self._held
            self._baseline = self._decode_manifest(body["baseline"])
            self._previous = self._decode_manifest(body["previous"])
            for pair in (self._baseline, self._previous):
                if pair and pair[1].status in _STORED:
                    manifest, result = pair
                    anchor = next((e for e in events if e.kind == "protected_snapshot"
                                   and e.event_id == result.event_id), None)
                    if (anchor is None or anchor.data["set_sha256"] != manifest.set_sha256
                            or anchor.data["manifest_sha256"] != manifest.sha256
                            or anchor.data["status"] not in (manifest.status, "changed")
                            or anchor.data["files"] != len(manifest.entries) or anchor.data["bytes"] != manifest.bytes):
                        raise ValueError
                    if pair is self._baseline:
                        first = min((e for e in events if e.kind == "protected_snapshot"
                                     and e.data["moment"] == "before"), key=lambda e: e.data["seq"], default=None)
                        if first is None or first.event_id != anchor.event_id:
                            raise ValueError
        except LETS_THROUGH:
            raise
        except Exception:
            self._state_valid = False
            self._baseline = self._previous = None

    @staticmethod
    def _decode_manifest(body):
        if body is None:
            return None
        if (set(body) != {"set_sha256", "entries", "status", "unsafe", "event_id", "write_status"}
                or not typed_schema.accepts("H", body["set_sha256"])
                or body["status"] not in ("complete", "partial", "unreadable")
                or body["write_status"] not in ("written", "duplicate", "off", "missing")
                or type(body["entries"]) is not list or len(body["entries"]) > 50_000
                or type(body["unsafe"]) is not list
                or any(not typed_schema.accepts("H", value) for value in body["unsafe"])
                or (body["event_id"] != "" and not typed_schema.accepts("H", body["event_id"]))):
            raise ValueError
        entries = []
        for row in body["entries"]:
            if (type(row) is not list or len(row) != 4 or type(row[0]) is not str
                    or not typed_schema.accepts("U", row[1]) or not typed_schema.accepts("U", row[2])
                    or not typed_schema.accepts("H", row[3])):
                raise ValueError
            entries.append(protection.ManifestEntry(*row))
        if [e.path for e in entries] != sorted({e.path for e in entries}):
            raise ValueError
        return (protection.ProtectedManifest(body["set_sha256"], tuple(entries), body["status"], tuple(body["unsafe"])),
                WriteResult(body["write_status"], body["event_id"]))

    @staticmethod
    def _encode_manifest(pair):
        if pair is None:
            return None
        manifest, result = pair
        return dict(set_sha256=manifest.set_sha256, entries=[[e.path, e.mode, e.length, e.sha256] for e in manifest.entries],
                    status=manifest.status, unsafe=list(manifest.unsafe), event_id=result.event_id, write_status=result.status)

    def _persist(self):
        if not _observation_allowed():
            raise ValueError("optional observation allowance unavailable")
        from g6.harness.workflow._store import plain, write_whole

        if not self._state_valid:
            raise ValueError("damaged frame state remains held")
        if not policy.enabled()[0] or not self._boundary.record.run_chain(self._boundary.task, self._boundary.run).exists():
            raise ValueError("frame record is unavailable")
        path = self._state_path()
        plain(path)
        plain(path.with_name(path.name + ".part"))
        # Saves of one session's frames share that session's writer gate. A session
        # that has stored nothing has no gate yet, and saving a frame must not create
        # its folder or lock: the document's own lock serializes those saves. If the
        # session stores a position meanwhile, the save repeats under its gate, so a
        # gated save that read the hold before this write cannot drop it.
        session = typed_writer.session_path(self._boundary.record, self.session_id)
        gate = session.with_name(self.session_id + policy.SESSION_WRITER)
        stored = self._session_stored()
        self._save(gate if stored else path, path, write_whole)
        if not stored and self._session_stored():
            self._save(gate, path, write_whole)

    def _session_stored(self) -> bool:
        """Whether this frame's workflow session has published a position; a damaged one counts as stored."""
        token = typed_writer._cleanup_legacy.set(False)
        try:
            index = typed_writer.load_session(self._boundary.record, self.session_id, self._boundary.task)
            return index["next_seq"] > 0
        except LETS_THROUGH:
            raise
        except Exception:
            return True
        finally:
            typed_writer._cleanup_legacy.reset(token)

    def _save(self, lock, path, write_whole):
        with typed_writer._locked(lock):
            self._held = self._held or self._saved_held()
            self._breached = self._breached or self._held
            body = canonical(dict(schema="g6.session_frame.manifest.v1", baseline=self._encode_manifest(self._baseline),
                                  previous=self._encode_manifest(self._previous), held=self._held))
            if len(body.encode("utf-8")) > _MAX_MANIFEST_BYTES:
                raise ValueError
            if not _observation_allowed():
                raise ValueError("optional observation allowance unavailable")
            write_whole(path, body)
            self._seen_state = True

    def protection(self) -> tuple[bool, str, str]:
        """Recorded facts for improvement: (drift recorded, newest snapshot event, newest stop_improvement breach).

        Drift is what the record holds, never a hold: a hold, or a record that cannot be read, is ``learning_held``."""
        try:
            events = sorted(self._events(), key=lambda e: e.data["seq"])
            snapshots = [e for e in events if e.kind == "protected_snapshot"]
            stops = [e.event_id for e in events if e.kind == "protected_breach"
                     and e.data["action"] == "stop_improvement"]
            return (bool(stops or any(e.data["status"] == "changed" for e in snapshots)),
                    snapshots[-1].event_id if snapshots else "", stops[-1] if stops else "")
        except Exception:
            return False, "", ""

    def snapshot(self, moment) -> SnapshotObservation:
        self._reusable_observation = None
        self._last_observation_at = None
        if not _observation_allowed():
            self._unsaved = True
            return SnapshotObservation(_missing())
        if self.attachments is None:
            return SnapshotObservation(_missing())
        try:
            restored = not self._unsaved
            if restored:
                self._restore()
            if moment == "before" and self._baseline and self._baseline[1].status in _STORED:
                return SnapshotObservation(WriteResult("duplicate", self._baseline[1].event_id))
            if moment in ("after", "pre_learning", "pre_activation") and (
                    not self._state_valid or (self._baseline is None and moment != "after")
                    or (self._baseline is not None and (self._baseline[1].status not in _STORED
                        or self._baseline[0].status != "complete"))):
                return SnapshotObservation(_missing())
            self._snapshot_moment = moment
            try:
                if not _observation_allowed():
                    self._unsaved = True
                    return SnapshotObservation(_missing())
                manifest = self._scan()
            finally:
                self._snapshot_moment = None
            previous = self._previous if self._baseline is not None else None
            newest = self._newest
            if (restored and self._baseline is not None and newest is not None
                    and (not previous or previous[1].event_id != newest.event_id)
                    and manifest.status == "complete" and newest.data["status"] in ("complete", "changed")
                    and newest.data["set_sha256"] == manifest.set_sha256
                    and newest.data["manifest_sha256"] == manifest.sha256
                    and newest.data["files"] == len(manifest.entries) and newest.data["bytes"] == manifest.bytes):
                previous = manifest, WriteResult("duplicate", newest.event_id, seq=newest.data["seq"])
            if not _observation_allowed():
                self._unsaved = True
                return SnapshotObservation(_missing())
            observation = record_snapshot(self.boundary, manifest, moment=moment, previous=previous)
        except LETS_THROUGH:
            raise
        except Exception:
            self._state_valid = False
            return SnapshotObservation(_missing())
        try:
            if observation.difference and any(k != "missing_manifest" for k in observation.difference.kinds):
                self._breached = True
                if observation.snapshot.status not in _STORED:
                    self._held = True
            pair = manifest, observation.snapshot
            if moment == "before" and self._baseline is None and self._state_valid:
                self._baseline = pair
            if observation.snapshot.status in _STORED:
                self._previous = pair
            self._unsaved = True
            for attempt in range(3):
                try:
                    self._persist()
                except LETS_THROUGH:
                    raise
                except OSError:
                    if attempt < 2 and _observation_allowed():
                        time.sleep((0.02, 0.05)[attempt])
                except Exception:
                    break
                else:
                    self._unsaved = False
                    break
            self._save_inventory(observation)
            self._last_observation_at = time.monotonic()
            if (moment == "pre_learning" and observation.snapshot.status in _STORED and manifest.status == "complete"
                    and self._baseline and not protection.learning_held(manifest, baseline=self._baseline[0])):
                self._reusable_observation = observation
        except LETS_THROUGH:
            raise
        except Exception:
            self._unsaved = True
        return observation

    def learning_held(self) -> bool:
        """Read the recorded hold for metadata only; never scan, persist or admit learning."""
        try:
            return bool(self.attachments is None or not policy.enabled()[0]
                        or os.environ.get("G6_PROTECTED_MONITOR", "").strip().lower() == "off"
                        or os.environ.get("G6_LEARNING", "").strip().lower() == "off"
                        or not self._state_valid or self._unsaved or self._breached or self._held
                        or not self._baseline or not self._previous
                        or self._baseline[1].status not in _STORED or self._previous[1].status not in _STORED
                        or protection.learning_held(self._previous[0], baseline=self._baseline[0]))
        except LETS_THROUGH:
            raise
        except Exception:
            return True

    def learning_allowed(self) -> bool:
        if self.attachments is None or not _observation_allowed():
            return False
        try:
            if not policy.enabled()[0] or os.environ.get("G6_PROTECTED_MONITOR", "").strip().lower() == "off":
                self._reusable_observation = None
                return False
            if self._breached:
                return False
            reusable = (self._reusable_observation is not None and self._last_observation_at is not None
                        and 0 <= time.monotonic() - self._last_observation_at < PRE_LEARNING_REUSE_SECONDS
                        and not self._unsaved)
            observed = self._reusable_observation if reusable else self.snapshot("pre_learning")
            return bool(self._state_valid and not self._unsaved and not self._breached and self._baseline and self._previous
                        and os.environ.get("G6_LEARNING", "").strip().lower() != "off"
                        and self._baseline[1].status in _STORED and observed.snapshot.status in _STORED
                        and not protection.learning_held(self._previous[0], baseline=self._baseline[0]))
        except LETS_THROUGH:
            raise
        except Exception:
            return False


__all__ = ["Frame", "Entry", "Review", "bind", "bound", "current", "use", "write",
           "observe", "observing_entry", "INSTALL_ATTACHMENTS"]
