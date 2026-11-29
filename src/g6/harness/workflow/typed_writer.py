# SPDX-License-Identifier: Apache-2.0
"""One nonfatal typed append path; the existing Event and ProjectRecord own the hash chain.

This module observes no product boundary itself. Callers supply host identities and already known facts. It reads
only this project's workflow record, never referenced artifacts, and calls no model. A session writer gate serialises
retry lookup, accounting, reservation and append. The separate sequence lock is released BEFORE the chain append.
"""
from __future__ import annotations

import dataclasses
import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from g6.core.ledger import digest
from g6.harness.workflow import policy, typed_schema as schema
from g6.harness.workflow._store import OFF_CODE, RecordOff, RecordUnreadable, admit
from g6.harness.workflow.record import Event, EventRefused, ProjectRecord, Ref, event_id, now, workflow_source
from g6.harness.workflow.session_store import SessionRefused, close_session, load_session, reserve_sequence, session_path
from g6.workforce.receipt_store import _locked

MAX_EVENTS = 20_000
MAX_BYTES = 8 * 1024 * 1024
RESERVE_EVENTS = 100
RESERVE_BYTES = 64 * 1024
MISSING_CODES = schema.REASONS | frozenset({OFF_CODE, "envelope_invalid", "session_invalid", "session_closed",
    "sequence_exhausted", "lock_failed", "append_failed", "record_unreadable", "internal_error", "storage_limit",
    "sequence_gap", "count_mismatch", "execution_meter_unavailable"}) | frozenset(
        key for fields in schema.REGISTRY.values() for key, spec in fields.items() if spec.endswith("?"))


class _StorageLimit(Exception):
    """The reserve itself cannot fit a marker; no input or exception text is carried."""


@dataclass(frozen=True)
class WriteResult:
    status: Literal["written", "duplicate", "missing", "off"]
    event_id: str = ""
    occurrence_id: str = ""
    seq: int | None = None
    missing: tuple[str, ...] = ()


def _line_bytes(entry: dict) -> int:
    # The exact ChainLedger file encoding: sorted keys, ordinary JSON separators, UTF-8 and one LF.
    return len((json.dumps(entry, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8"))


def _new_bytes(record: ProjectRecord, event: Event) -> int:
    entries = record.run_chain(event.task, event.run).entries()
    entry = dict(seq=len(entries), kind=event.kind, id=event.event_id, body=event.to_body(),
                 body_sha256="a" * 64, prev="a" * 64, entry_sha256="a" * 64)
    return _line_bytes(entry)


def _held(record: ProjectRecord, session_id: str) -> tuple[list[Event], int]:
    events, size = [], 0
    for task in record.tasks():
        for run in record.runs(task):
            for entry in record.run_chain(task, run).entries():
                data = entry["body"]["data"]
                if data.get("w_version") == 1 and data.get("session_id") == session_id:
                    event = Event.from_body(entry["body"])
                    if schema.validate(event.kind, event.data):
                        raise RecordUnreadable("a typed entry has invalid fields")
                    events.append(event)
                    size += _line_bytes(entry)
    return events, size


def _incomplete(events: list[Event], seq: int, data: Mapping) -> tuple[str, ...]:
    reasons = []
    positions = sorted(e.data["seq"] for e in events)
    if len(positions) != seq or any(position != i for i, position in enumerate(positions)):
        reasons.append("sequence_gap")
    if (data["event_count"] != len(events) + 1
            or data["turn_count"] != sum(e.kind == "turn_open" for e in events)
            or data["entry_count"] != sum(e.kind == "entry_started" for e in events)):
        reasons.append("count_mismatch")
    if any(e.kind == "limit_reached" and e.data["category"] in ("events", "storage") for e in events):
        reasons.append("storage_limit")
    return tuple(reasons)


def _append(record: ProjectRecord, event: Event) -> Event:
    seq = reserve_sequence(record, event.data["session_id"], event.task)
    event = dataclasses.replace(event, data={**event.data, "seq": seq})
    record.append(event)  # the existing writer and existing hash-chain rules, after releasing the sequence lock
    return event


def _limit(record: ProjectRecord, event: Event, events: list[Event], size: int, category: str) -> None:
    """One storage marker, inside the reserve. No truncation and no fabricated execution measurements."""
    if any(e.kind == "limit_reached" and "storage_limit" in e.missing for e in events):
        return
    budgets = [e for e in events if e.kind == "budget_snapshot"]
    if budgets:
        budget_id = budgets[-1].event_id
    else:
        # A storage limit may be the first fact of a session. Establish an explicitly incomplete budget anchor;
        # zero execution placeholders are missing, never measurements. No execution cap is enforced here.
        budget_id = event_id(event.run, "budget_snapshot", digest([event.data["session_id"], "storage_budget"]))
        data = {k: v for k, v in event.data.items() if k in schema.COMMON}
        data.update(scope="session", meter_id=digest(["workflow.storage", event.data["session_id"]]),
                    max_requests=0, max_seconds=0, max_runs=0, requests=0, runs=0, seconds=0, complete=False)
        budget = dataclasses.replace(event, kind="budget_snapshot", event_id=budget_id, data=data, refs=(),
                         missing=("execution_meter_unavailable", *schema.missing_fields("budget_snapshot", data)))
        if len(events) + 2 > MAX_EVENTS or size + _new_bytes(record, budget) + 4096 > MAX_BYTES:
            raise _StorageLimit
        written = _append(record, budget)
        events = [*events, written]
        size += _new_bytes(record, budget)  # conservative: next run position may gain one digit
    data = {k: v for k, v in event.data.items() if k in schema.COMMON}
    data.update(budget_event=budget_id, category=category, position=len(events) if category == "events" else size,
                cap=MAX_EVENTS - RESERVE_EVENTS if category == "events" else MAX_BYTES - RESERVE_BYTES,
                action="partial", meter_source="g6")
    marker = dataclasses.replace(event, kind="limit_reached", event_id=event_id(
        event.run, "limit_reached", digest([event.data["session_id"], "storage_limit"])), data=data, refs=(),
        missing=("storage_limit", *schema.missing_fields("limit_reached", data)))
    if len(events) >= MAX_EVENTS or size + _new_bytes(record, marker) > MAX_BYTES:
        raise _StorageLimit
    _append(record, marker)


def append_typed(record: ProjectRecord, task: str, run: str, kind: str, *, session_id: str,
                 phase: str, data: Mapping, occurrence_id: str | None = None,
                 invocation_id: str | None = None, elapsed_ms: int | None = None,
                 baseline_sha256: str = "", artifact_sha256: str = "", refs: tuple[Ref, ...] = (),
                 provenance: str = "host_observed", at: str | None = None) -> WriteResult:
    """Validate, reserve durably, then append; every ordinary failure is a closed missing result.

    Omit occurrence_id for a new host occurrence. Keep the returned occurrence_id for retries. Only entry_started
    admits retry_of_event, as specified by its owning table. Optional absences are named in the Event's missing array.
    The caller's result is neither taken nor modified. KeyboardInterrupt/SystemExit retain normal host semantics.
    """
    occurrence, ident, stage = "", "", "validation"
    try:
        if not policy.enabled()[0]:
            return WriteResult("off", missing=(OFF_CODE,))
        if not isinstance(data, Mapping):
            return WriteResult("missing", missing=("data_type",))
        if set(data) & set(schema.COMMON):
            return WriteResult("missing", missing=("unknown_key",))
        payload = {**data, "w_version": 1, "session_id": session_id, "seq": 0, "phase": phase}
        if invocation_id is not None:
            payload["invocation_id"] = invocation_id
        if elapsed_ms is not None:
            payload["elapsed_ms"] = elapsed_ms
        reasons = schema.validate(kind, payload)
        if reasons:
            return WriteResult("missing", missing=reasons)
        if occurrence_id is not None and not schema.accepts("H", occurrence_id):
            return WriteResult("missing", missing=("envelope_invalid",))
        occurrence = occurrence_id if occurrence_id is not None else digest(["workflow.occurrence", uuid.uuid4().hex])
        ident = event_id(run, kind, occurrence)
        if not isinstance(refs, tuple) or len(refs) > 50 or any(
                not isinstance(ref, Ref) or not schema.accepts("H", ref.id) for ref in refs):
            return WriteResult("missing", missing=("envelope_invalid",))
        event = Event(project=record.project, task=task, run=run, event_id=ident, kind=kind, at=at or now(),
                      provenance=provenance, sources=(workflow_source(record.project),),
                      baseline_sha256=baseline_sha256, artifact_sha256=artifact_sha256, refs=refs,
                      data=payload, missing=schema.missing_fields(kind, payload))
        path = session_path(record, session_id)
        admit(path)
        stage = "lock"
        with _locked(path.with_name(session_id + policy.SESSION_WRITER)):
            stage = "read"
            events, size = _held(record, session_id)
            for previous in events:
                if previous.event_id == ident:
                    if previous.kind == "session_close":
                        stage = "append"
                        close_session(record, session_id, task)
                    return WriteResult("duplicate", ident, occurrence, previous.data["seq"], previous.missing)
            stage = "lock"
            with _locked(path):
                stage = "session"
                state = load_session(record, session_id, task)
            positions = [e.data["seq"] for e in events]
            if len(set(positions)) != len(positions) or any(seq >= state["next_seq"] for seq in positions):
                return WriteResult("missing", ident, occurrence, missing=("session_invalid",))
            if state["closed"] or any(e.kind == "session_close" for e in events):
                return WriteResult("missing", ident, occurrence, missing=("session_closed",))
            event = dataclasses.replace(event, data={**payload, "seq": state["next_seq"]})
            incomplete = _incomplete(events, state["next_seq"], payload) if kind == "session_close" else ()
            if incomplete:
                event = dataclasses.replace(event, data={**event.data, "inventories_complete": False, "meter_complete": False},
                                missing=(*incomplete, *event.missing))
            stage = "read"
            addition = _new_bytes(record, event)
            # External limit markers may use part of the reserve. Keep room for the writer's storage anchor,
            # storage marker and final close even when repeated execution-limit markers exhaust their allowance.
            if kind == "session_close":
                count_cap, bytes_cap = MAX_EVENTS, MAX_BYTES
            elif kind == "limit_reached":
                count_cap, bytes_cap = MAX_EVENTS - 3, MAX_BYTES - RESERVE_BYTES // 2
            else:
                count_cap, bytes_cap = MAX_EVENTS - RESERVE_EVENTS, MAX_BYTES - RESERVE_BYTES
            if len(events) >= count_cap or size + addition > bytes_cap:
                category = "events" if len(events) >= count_cap else "storage"
                stage = "append"
                _limit(record, event, events, size, category)
                return WriteResult("missing", ident, occurrence, missing=("storage_limit",))
            stage = "append"
            written = _append(record, event)
            if kind == "session_close":
                close_session(record, session_id, task)
            return WriteResult("written", ident, occurrence, written.data["seq"], written.missing)
    except RecordOff:
        return WriteResult("off", missing=(OFF_CODE,))
    except RecordUnreadable:
        code = "record_unreadable"
    except EventRefused:
        code = "envelope_invalid"
    except SessionRefused as refused:
        code = refused.code
    except _StorageLimit:
        code = "storage_limit"
    except OSError:
        code = "lock_failed" if stage == "lock" else "append_failed"
    except ValueError:
        code = "session_invalid" if stage == "session" else "envelope_invalid"
    except Exception:  # noqa: BLE001 - telemetry must not change the caller's return value
        code = "internal_error"
    return WriteResult("missing", ident, occurrence, missing=(code,))


__all__ = ["WriteResult", "append_typed"]
