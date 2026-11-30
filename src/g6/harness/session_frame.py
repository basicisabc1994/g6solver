# SPDX-License-Identifier: Apache-2.0
"""Host-bound session observations. No hook wiring, model calls or review decisions.

Record and snapshot failures are observations with missing data, never hook failures.
Exceptions from dispatched work (including interruption and containment) still escape.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from pathlib import Path

from g6.core.ledger import canonical, digest
from g6.core.storage import contained, plain_file
from g6.harness import protected_inventory as protection
from g6.harness.protected_observation import SnapshotObservation, record_snapshot
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW, SharedBudget
from g6.harness.workflow import adapters, policy, record, typed_schema, typed_writer
from g6.harness.workflow.typed_writer import WriteResult
from g6.harness.workflow_boundary import EventBoundary

_CURRENT = ContextVar("g6_session_frame", default=None)
_INVOCATION = ContextVar("g6_session_frame_invocation", default=None)
_STORED = ("written", "duplicate")
_MAX_MANIFEST_BYTES = 16 * 1024 * 1024


def _missing() -> WriteResult:
    return WriteResult("missing", missing=("internal_error",))


def write(boundary, kind, data, *, artifact_sha256="", refs=(), occurrence_id=None) -> WriteResult:
    """The typed writer, with attribution and its extended envelope kept intact."""
    try:
        return typed_writer.append_typed(boundary.record, boundary.task, boundary.run, kind,
            session_id=boundary.session_id, phase=boundary.phase, invocation_id=boundary.invocation_id,
            data=data, artifact_sha256=artifact_sha256, refs=refs, occurrence_id=occurrence_id)
    except Exception:  # record failures never affect the observed operation
        return _missing()


class _Boundary(EventBoundary):
    def write(self, kind, data):
        return write(self, kind, data)


def current() -> Frame | None:
    return _CURRENT.get()


@contextmanager
def use(frame):
    token = _CURRENT.set(frame)
    try:
        yield frame
    finally:
        _CURRENT.reset(token)


def bind(session_id_raw, repo, task, base, *, client, phase) -> Frame | None:
    """Find the host session's tool_calls run. An unavailable record yields no frame."""
    try:
        if not policy.enabled()[0] or type(session_id_raw) is not str or not session_id_raw:
            return None
        if not typed_schema.accepts(typed_schema.COMMON["phase"], phase):
            return None
        session_id = hashlib.sha256(session_id_raw.encode("utf-8")).hexdigest()
        project, task_id = adapters.identities(repo, task)
        held = record.ProjectRecord(project)
        baseline = hashlib.sha256(base.encode("utf-8")).hexdigest() if base else ""
        run = held.start_run(task_id, "tool_calls", "coding:" + session_id,
                             baseline_sha256=baseline, at=record.now())
        if not held.run_chain(task_id, run).exists():
            return None
        return Frame(EventBoundary(held, task_id, run, session_id, phase), Path(repo), task,
                     client=client)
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


class Review:
    """Use as a context manager; its one budget owns every nested stage and retry."""

    def __init__(self, boundary, trigger, checkpoint_sha256, *, cell_inputs=None,
                 minimum_seconds=0.0, cleanup_confirmed=False):
        self.boundary = boundary
        self.mode = "slow"
        self.competence = self.mode_result = self.invoked = None
        self.trigger, self.checkpoint_sha256 = trigger, checkpoint_sha256
        self.minimum_seconds, self.cleanup_confirmed = minimum_seconds, cleanup_confirmed
        self._scope = None
        self._entered = False
        try:
            # W2a is deliberately optional on I0; it alone owns these two facts.
            from g6.harness.control_data import write_competence, write_mode

            self.competence = write_competence(boundary, cell_inputs if cell_inputs is not None else {})
            if self.competence.status in _STORED:
                mode, result = write_mode(boundary, self.competence.event_id)
                self.mode_result = result
                if result.status in _STORED and mode in ("fast", "slow"):
                    self.mode = mode
        except Exception:
            self.mode_result = None
        # Exactly one meter, including the fallback. No session-wide meter exists.
        self.budget = SharedBudget(FAST_REVIEW if self.mode == "fast" else SLOW_REVIEW, boundary)

    def __enter__(self):
        if self._entered:
            raise ValueError("a review context can be entered only once")
        self._entered = True
        self._scope = self.budget.work(minimum_seconds=self.minimum_seconds,
                                       cleanup_confirmed=self.cleanup_confirmed)
        self._scope.__enter__()
        # work() writes the budget's before snapshot. Never invent its id after a failure.
        before = self.budget.writes[0] if self.budget.writes else None
        if (before and before.status in _STORED and self.mode_result
                and self.mode_result.status in _STORED):
            self.invoked = write(self.boundary, "review_invoked", dict(
                checkpoint_sha256=self.checkpoint_sha256, trigger=self.trigger,
                budget_event=before.event_id, mode_event=self.mode_result.event_id),
                artifact_sha256=self.checkpoint_sha256)
        return self

    def __exit__(self, *exc):
        return self._scope.__exit__(*exc)


class Frame:
    """Attribution and protected baselines for one host session and resolved task.

    Bootstrap must explicitly supply immutable attachments before scans can be complete.
    The default installation root is this running package's source root, never repo.
    """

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
        self._restore()

    @property
    def boundary(self):
        active = _INVOCATION.get()
        return replace(self._boundary, invocation_id=active[1]) if active and active[0] is self else self._boundary

    def _events(self):
        return [e for e in self.boundary.record.events()
                if e.data.get("session_id") == self.session_id and e.data.get("w_version") == 1]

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
            return write(self.boundary, "session_open", data,
                         occurrence_id=digest(["g6.session_frame.open.v1", self.session_id]))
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
        except Exception:
            return _missing()

    @contextmanager
    def entry(self, entry, operation_sha256, args_sha256):
        invocation = digest(["g6.session_frame.invocation.v1", uuid.uuid4().hex])
        token = _INVOCATION.set((self, invocation))
        boundary = self.boundary
        started = time.monotonic()
        state = Entry(write(boundary, "entry_started", dict(
            entry=entry, operation_sha256=operation_sha256, args_sha256=args_sha256)))
        try:
            yield state
        except BaseException as exc:
            state.status, state.code = "error", "internal"
            if isinstance(exc, TimeoutError):
                state.status, state.code = "timeout", "budget"
            elif isinstance(exc, (KeyboardInterrupt, SystemExit)) or type(exc).__name__ == "ExecutionInterrupted":
                state.status, state.code = "cancelled", "stopped"
            elif type(exc).__name__ == "ContainmentFailure":
                state.code = "isolation"
            raise
        finally:
            try:
                data = dict(start_event=state.start.event_id, status=state.status, code=state.code,
                            seconds=max(0.0, time.monotonic() - started))
                if state.result_sha256:
                    data["result_sha256"] = state.result_sha256
                state.finish = write(boundary, "entry_finished", data)
            finally:
                _INVOCATION.reset(token)

    def open_review(self, trigger, checkpoint_sha256, *, cell_inputs=None,
                    minimum_seconds=0.0, cleanup_confirmed=False) -> Review:
        return Review(self.boundary, trigger, checkpoint_sha256, cell_inputs=cell_inputs,
                      minimum_seconds=minimum_seconds, cleanup_confirmed=cleanup_confirmed)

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
        except Exception:
            return _missing()

    def close(self, *, end="unknown", trustworthy_end=False, inventories_complete=False,
              meter_complete=False, terminal_event=None):
        try:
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
        except Exception:
            return _missing()

    def _scan(self):
        inventory = protection.compose_protected_set(self.protection_root, attachments=self.attachments or (),
                                                     workflow_root=self.boundary.record.root.parent)
        manifest = protection.scan_manifest(inventory)
        # An unconfigured bootstrap has no attestation for its required runtime attachments.
        return replace(manifest, status="partial") if self.attachments is None else manifest

    def _state_path(self):
        from g6.harness.completion_hook import folder

        home = folder(self.session_id)
        name = digest(["g6.session_frame.manifest.v1", self.boundary.record.project,
                       self.boundary.task, self.boundary.run]) + ".frame.json"
        return contained(home, name, refuse_links=True)

    def _restore(self):
        try:
            path = self._state_path()
            if not os.path.lexists(path):
                return
            if plain_file(path).st_size > _MAX_MANIFEST_BYTES:
                raise ValueError
            with path.open("rb") as handle:
                raw = handle.read(_MAX_MANIFEST_BYTES + 1)
            if len(raw) > _MAX_MANIFEST_BYTES:
                raise ValueError
            body = json.loads(raw)
            if (set(body) != {"schema", "baseline", "previous"} or body["schema"] != "g6.session_frame.manifest.v1"):
                raise ValueError
            self._baseline = self._decode_manifest(body["baseline"])
            self._previous = self._decode_manifest(body["previous"])
            events = [e for e in self._events()
                      if e.task == self.boundary.task and e.run == self.boundary.run]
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
            self._breached = self._breached or any(
                e.kind == "protected_snapshot" and e.data["status"] == "changed"
                or e.kind == "protected_breach" and e.data["action"] == "stop_improvement" for e in events)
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
        from g6.harness.workflow._store import plain, write_whole

        if not self._state_valid:
            raise ValueError("damaged frame state remains held")
        path = self._state_path()
        plain(path)
        plain(path.with_name(path.name + ".part"))
        body = canonical(dict(schema="g6.session_frame.manifest.v1", baseline=self._encode_manifest(self._baseline),
                              previous=self._encode_manifest(self._previous)))
        if len(body.encode("utf-8")) > _MAX_MANIFEST_BYTES:
            raise ValueError
        write_whole(path, body)

    def snapshot(self, moment) -> SnapshotObservation:
        try:
            self._restore()
            manifest = self._scan()
            observation = record_snapshot(self.boundary, manifest, moment=moment, previous=self._previous)
            if observation.difference and any(k != "missing_manifest" for k in observation.difference.kinds):
                self._breached = True
            pair = manifest, observation.snapshot
            if moment == "before" and self._baseline is None and self._state_valid:
                self._baseline = pair
            self._previous = pair
            self._persist()
            return observation
        except Exception:
            self._state_valid = False
            return SnapshotObservation(_missing())

    def learning_allowed(self) -> bool:
        try:
            observed = self.snapshot("pre_learning")
            return bool(self._state_valid and not self._breached and self._baseline and self._previous
                        and os.environ.get("G6_LEARNING", "").strip().lower() != "off"
                        and self._baseline[1].status in _STORED and observed.snapshot.status in _STORED
                        and not protection.learning_held(self._previous[0], baseline=self._baseline[0]))
        except Exception:
            return False


__all__ = ["Frame", "Entry", "Review", "bind", "current", "use", "write"]
