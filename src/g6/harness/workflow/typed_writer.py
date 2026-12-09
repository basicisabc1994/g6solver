# SPDX-License-Identifier: Apache-2.0
"""One nonfatal typed append path; the existing Event and ProjectRecord own the hash chain.

This module observes no product boundary itself. Callers supply host identities and already known facts. It reads
only this project's workflow record, never referenced artifacts, and calls no model. A session writer gate serialises
retry lookup, accounting, reservation and append. The separate sequence lock is released BEFORE the chain append.
"""
from __future__ import annotations

import dataclasses
import json
import os
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from g6.core.ledger import canonical, digest
from g6.harness.workflow import policy, typed_schema as schema
from g6.harness.workflow._store import (OFF_CODE, RecordLockFailed, RecordOff, RecordUnreadable,
                                       _settlement_seen, _settling, admit)
from g6.harness.workflow.record import (TIME_FORMAT, Event, EventRefused, ProjectRecord, Ref, event_id, format_time,
                                       now, workflow_source)
from g6.harness.workflow.session_store import (SessionRefused, close_session, load_accounting, load_session,
                                               reserve_sequence, session_path)
from g6.workforce.receipt_store import _locked

MAX_EVENTS = 20_000
MAX_BYTES = 8 * 1024 * 1024
RESERVE_EVENTS = 100
RESERVE_BYTES = 64 * 1024
MISSING_CODES = schema.REASONS | frozenset({OFF_CODE, "envelope_invalid", "session_invalid", "session_closed",
    "sequence_exhausted", "lock_failed", "append_failed", "record_unreadable", "internal_error", "storage_limit",
    "sequence_gap", "count_mismatch", "execution_meter_unavailable", "retry_mismatch",
    "event_id_conflict", "reserved_event_id"}) | frozenset(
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


def _new_bytes(record: ProjectRecord, event: Event, entries: list[dict] | None = None) -> int:
    if entries is None:
        entries = record.run_chain(event.task, event.run).entries()
    entry = dict(seq=len(entries), kind=event.kind, id=event.event_id, body=event.to_body(),
                 body_sha256="a" * 64, prev="a" * 64, entry_sha256="a" * 64)
    return _line_bytes(entry)


def _held(record: ProjectRecord, session_id: str,
          chains: dict[tuple[str, str], list[dict]] | None = None) -> tuple[list[Event], int]:
    events, size = [], 0
    if chains is None:
        usage = load_accounting(record, session_id)
        chains = {(task, f"{run:032x}"): record.run_chain(task, f"{run:032x}").entries()
                  for task, run in usage["runs"]}
    for entries in chains.values():
        for entry in entries:
            body = entry["body"]
            data = body["data"]
            if (body["kind"] in schema.REGISTRY and type(data.get("w_version")) is int
                    and data["w_version"] == 1 and data.get("session_id") == session_id):
                try:
                    event = Event.from_body(entry["body"])
                except EventRefused:
                    continue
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


def _append(record: ProjectRecord, event: Event, usage: dict, entries: list[dict]) -> Event:
    addition = _new_bytes(record, event, entries)
    # Up to 16 extra sequence digits if another session appends to this run between the read and append.
    # The counter is deliberately conservative; the event bytes themselves remain unchanged.
    updated = {**usage, "event_count": usage["event_count"] + 1, "new_bytes": usage["new_bytes"] + addition + 16}
    with _locked(session_path(record, event.data["session_id"])):
        index = session_path(record, event.data["session_id"])
        existed = (os.path.lexists(index), os.path.lexists(index.with_name(
            event.data["session_id"] + policy.SESSION_ACCOUNTING)))
        previous_state = load_session(record, event.data["session_id"], event.task)
        previous_usage = load_accounting(record, event.data["session_id"])
        saved = tuple(path.read_bytes() if present else None for path, present in zip(
            (index, index.with_name(event.data["session_id"] + policy.SESSION_ACCOUNTING)), existed, strict=True)
        ) if event.kind == "candidate_approval" else None
    seq = reserve_sequence(record, event.data["session_id"], event.task, accounting=updated)
    # The gate is still held: deletion either lists this reservation, or this check withdraws it.
    if not record.run_chain(event.task, event.run).exists():
        if event.kind == "candidate_approval":
            raise RecordUnreadable("the reserved approval run can no longer be read")
        _withdraw_reservation(record, event, previous_state, previous_usage, existed=existed)
        raise EventRefused("the run is no longer held")
    usage.update(updated)
    event = dataclasses.replace(event, data={**event.data, "seq": seq})
    try:
        if not record.append(event):  # False must never be reported as a stored event
            raise OSError
    except Exception:
        if event.kind == "candidate_approval":
            # Still under the writer gate. An exception alone says nothing about whether the line was written.
            try:
                _require_approval_absent(record, event)
                _withdraw_reservation(record, event, previous_state, previous_usage, existed=existed, saved=saved)
            except Exception:
                raise RecordUnreadable("an approval write outcome cannot be established") from None
            usage.clear()
            usage.update(previous_usage)
        raise
    entries.append({})  # only the cached chain length is needed for another marker in this call
    return event


def _require_approval_absent(record: ProjectRecord, event: Event) -> None:
    """Only a readable, still-enabled run proves absence; a missing chain is unknown here."""
    chain = record.run_chain(event.task, event.run)
    admit(chain.path)
    token = _settling.set(True)
    seen_token = _settlement_seen.set(set())
    try:
        # Bypass entries()'s ordinary missing-as-empty shortcut and retain strict read/stat race checks.
        with chain.open(write=False) as held:
            if any(entry["id"] == event.event_id and canonical(entry["body"]) == canonical(event.to_body())
                   for entry in held.entries()):
                raise RecordUnreadable("the approval event already holds its reservation")
        admit(chain.path)
    finally:
        _settlement_seen.reset(seen_token)
        _settling.reset(token)


def _restore_approval_files(index, accounting, saved: tuple[bytes | None, bytes | None]) -> None:
    """Under the gate and index lock, restore both files or retain their exact reserved bytes.

    Move the reserved index aside before changing accounting. Keep that reversible copy until the prior pair
    is in place; even failure to clean it up must roll back. An unchanged accounting file is never rewritten
    during rollback, so a Windows reader that blocked its removal cannot also block restoring the index.
    """
    from g6.harness.workflow._store import _replace_bytes

    reserved = (index.read_bytes(), accounting.read_bytes())
    # Keep the aside out of lifecycle's session-name glob: it is not an independent session to expire or scrub.
    aside = index.with_name(index.name + ".withdraw-" + uuid.uuid4().hex + policy.PART)
    try:
        os.replace(index, aside)
        if saved[1] is None:
            accounting.unlink()
        else:
            _replace_bytes(accounting, saved[1], preserve_part=True)
        if saved[0] is not None:
            _replace_bytes(index, saved[0], preserve_part=True)
        aside.unlink()
    except OSError:
        # Restore accounting before publishing the reserved index, also when a later cleanup failed.
        if not os.path.lexists(accounting) or accounting.read_bytes() != reserved[1]:
            _replace_bytes(accounting, reserved[1], preserve_part=True)
        if os.path.lexists(aside):
            try:
                os.replace(aside, index)
            except OSError:
                # The same reader that blocked aside cleanup may also block its rename. Restore the pair
                # from bytes first; if cleanup is still blocked, the private aside is outside session scans.
                _replace_bytes(index, reserved[0], preserve_part=True)
                aside.unlink()
        elif not os.path.lexists(index) or index.read_bytes() != reserved[0]:
            _replace_bytes(index, reserved[0], preserve_part=True)
        raise


def _withdraw_reservation(record: ProjectRecord, event: Event, state: dict, usage: dict, *,
                          existed: tuple[bool, bool] = (True, True),
                          saved: tuple[bytes | None, bytes | None] | None = None) -> None:
    """Take back this writer's reservation and any prior references to runs already removed."""
    from g6.harness.workflow.lifecycle import _change_session_files, _remove

    session = event.data["session_id"]
    index = session_path(record, session)
    accounting = index.with_name(session + policy.SESSION_ACCOUNTING)
    runs = [] if saved is not None else [
        pair for pair in usage["runs"] if record.run_chain(pair[0], f"{pair[1]:032x}").exists()]
    with _locked(index):
        paths = [index, index.with_name(index.name + policy.PART),
                 accounting, accounting.with_name(accounting.name + policy.PART)]
        if saved is not None:
            # Clean approval refusal restores the exact pre-reservation files, including a prompt-only binding.
            _restore_approval_files(index, accounting, saved)
            return
        if not any(existed):
            _change_session_files(paths, preserve_time=False)
            return
        if runs:
            tasks = sorted({pair[0] for pair in runs})
            current = state.get("current_task")
            updates = [
                (accounting, canonical({**usage, "runs": runs}) + "\n"),
                (index, canonical({**state, "current_task": current if current in tasks else tasks[0]}) + "\n")]
        elif state.get("current_task") and (record.root / "tasks" / state["current_task"]).is_dir():
            # A retained task's earlier bare reservations belong to it even without touched-run accounting.
            updates = [(accounting, canonical({**usage, "runs": []}) + "\n"), (index, canonical(state) + "\n")]
        else:
            _change_session_files(paths, preserve_time=False)
            return
        missing = [p for p, present in zip((index, accounting), existed, strict=True) if not present]
        _change_session_files(paths, [(p, text) for p, text in updates if str(p) not in {str(m) for m in missing}],
                              preserve_time=False)
        _remove(missing)


def _limit(record: ProjectRecord, event: Event, events: list[Event], size: int, category: str,
           usage: dict, entries: list[dict]) -> None:
    """One storage marker, inside the reserve. No truncation and no fabricated execution measurements."""
    if any(e.kind == "limit_reached" and "storage_limit" in e.missing for e in events):
        return
    # These are writer observations, independent of the refused caller's attribution, artifacts and clock.
    writer_envelope = dict(at=now(), provenance="host_observed", baseline_sha256="", artifact_sha256="", refs=())
    budgets = [e for e in events if e.kind == "budget_snapshot"]
    next_seq = event.data["seq"]
    if budgets:
        budget_id = max(budgets, key=lambda e: (e.data["seq"], e.event_id)).event_id
    else:
        # A storage limit may be the first fact of a session. Establish an explicitly incomplete budget anchor;
        # zero execution placeholders are missing, never measurements. No execution cap is enforced here.
        budget_id = event_id(event.run, "budget_snapshot", "workflow.storage_budget:" + event.data["session_id"])
        data = {k: event.data[k] for k in ("w_version", "session_id", "seq", "phase")}
        data.update(scope="session", meter_id=digest(["workflow.storage", event.data["session_id"]]),
                    max_requests=0, max_seconds=0, max_runs=0, requests=0, runs=0, seconds=0, complete=False)
        budget = dataclasses.replace(event, **writer_envelope, kind="budget_snapshot", event_id=budget_id, data=data,
                         missing=("execution_meter_unavailable", *schema.missing_fields("budget_snapshot", data)))
        if usage["event_count"] + 2 > MAX_EVENTS or size + _new_bytes(record, budget, entries) + 16 + 4096 > MAX_BYTES:
            raise _StorageLimit
        written = _append(record, budget, usage, entries)
        next_seq = written.data["seq"] + 1
        events = [*events, written]
        size = usage["new_bytes"]
    data = {k: event.data[k] for k in ("w_version", "session_id", "seq", "phase")}
    data.update(budget_event=budget_id, category=category, position=len(events) if category == "events" else size,
                cap=MAX_EVENTS - RESERVE_EVENTS if category == "events" else MAX_BYTES - RESERVE_BYTES,
                action="partial", meter_source="g6")
    marker = dataclasses.replace(event, **writer_envelope, kind="limit_reached", event_id=event_id(
        event.run, "limit_reached", "workflow.storage_limit:" + event.data["session_id"]), data=data,
        missing=("storage_limit", *schema.missing_fields("limit_reached", data)))
    marker = dataclasses.replace(marker, data={**marker.data, "seq": next_seq})
    if usage["event_count"] >= MAX_EVENTS or size + _new_bytes(record, marker, entries) + 16 > MAX_BYTES:
        raise _StorageLimit
    _append(record, marker, usage, entries)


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
        if ident in (event_id(run, "limit_reached", digest([session_id, "storage_limit"])),
                     event_id(run, "budget_snapshot", digest([session_id, "storage_budget"]))):
            return WriteResult("missing", ident, occurrence, missing=("reserved_event_id",))
        if not isinstance(refs, tuple) or len(refs) > 50 or any(
                not isinstance(ref, Ref) or not schema.accepts("H", ref.id) for ref in refs):
            return WriteResult("missing", missing=("envelope_invalid",))
        clock_text = now()
        clock = datetime.strptime(clock_text, TIME_FORMAT)
        stamp = clock_text if at is None else at
        if type(stamp) is not str:
            return WriteResult("missing", ident, occurrence, missing=("envelope_invalid",))
        parsed = datetime.strptime(stamp, TIME_FORMAT)
        if format_time(parsed) != stamp:
            return WriteResult("missing", ident, occurrence, missing=("envelope_invalid",))
        event = Event(project=record.project, task=task, run=run, event_id=ident, kind=kind, at=stamp,
                      provenance=provenance, sources=(workflow_source(record.project),),
                      baseline_sha256=baseline_sha256, artifact_sha256=artifact_sha256, refs=refs,
                      data=payload, missing=schema.missing_fields(kind, payload))
        if not record.run_chain(task, run).exists():
            return WriteResult("missing", ident, occurrence, missing=("envelope_invalid",))
        path = session_path(record, session_id)
        admit(path)
        stage = "lock"
        with _locked(path.with_name(session_id + policy.SESSION_WRITER)):
            stage = "session"
            usage = load_accounting(record, session_id)
            stage = "read"
            runs = {(t, f"{r:032x}") for t, r in usage["runs"]} | {(task, run)}
            chains = {pair: record.run_chain(*pair).entries() for pair in runs}
            target = chains[task, run]
            if not target:
                return WriteResult("missing", ident, occurrence, missing=("envelope_invalid",))
            events, actual_bytes = _held(record, session_id, chains)
            for entry in target:
                if entry["id"] == ident:
                    previous = Event.from_body(entry["body"])
                    if (previous.data.get("session_id") != session_id or type(previous.data.get("w_version")) is not int
                            or previous.data["w_version"] != 1 or schema.validate(previous.kind, previous.data)):
                        return WriteResult("missing", ident, occurrence, missing=("event_id_conflict",))
                    old, proposed = previous.to_body(), event.to_body()
                    for body in (old, proposed):
                        body["data"].pop("seq")
                        body.pop("missing")  # derived optional names and writer-owned incomplete codes
                        if at is None:
                            body.pop("at")  # an omitted timestamp is writer-owned
                    if canonical(old) != canonical(proposed):
                        return WriteResult("missing", ident, occurrence, missing=("retry_mismatch",))
                    if previous.kind == "session_close":
                        stage = "session"
                        close_session(record, session_id, task)
                    return WriteResult("duplicate", ident, occurrence, previous.data["seq"], previous.missing)
            if parsed > clock + timedelta(seconds=60):
                return WriteResult("missing", ident, occurrence, missing=("envelope_invalid",))
            stage = "lock"
            with _locked(path):
                stage = "session"
                state = load_session(record, session_id, task)
            positions = [e.data["seq"] for e in events]
            if len(set(positions)) != len(positions) or any(seq >= state["next_seq"] for seq in positions):
                return WriteResult("missing", ident, occurrence, missing=("session_invalid",))
            # An index ahead of accounting names reserved positions without events, never a dead session.
            usage["event_count"] = max(usage["event_count"], state["next_seq"], len(events))
            usage["new_bytes"] = max(usage["new_bytes"], actual_bytes)
            usage["runs"] = [[t, int(r, 16)] for t, r in sorted(runs)]
            size = usage["new_bytes"]
            if state["closed"] or any(e.kind == "session_close" for e in events):
                return WriteResult("missing", ident, occurrence, missing=("session_closed",))
            if kind not in ("session_close", "limit_reached") and any(
                    e.kind == "limit_reached" and "storage_limit" in e.missing for e in events):
                return WriteResult("missing", ident, occurrence, missing=("storage_limit",))
            event = dataclasses.replace(event, data={**payload, "seq": state["next_seq"]})
            incomplete = _incomplete(events, state["next_seq"], payload) if kind == "session_close" else ()
            if incomplete:
                # Preserve the caller's data for exact retry identity. These codes override completeness claims.
                event = dataclasses.replace(event, missing=(*incomplete, *event.missing))
            stage = "read"
            addition = _new_bytes(record, event, target) + 16
            # External limit markers may use part of the reserve. Keep room for the writer's storage anchor,
            # storage marker and final close even when repeated execution-limit markers exhaust their allowance.
            if kind == "session_close":
                count_cap, bytes_cap = MAX_EVENTS, MAX_BYTES
            elif kind == "limit_reached":
                count_cap, bytes_cap = MAX_EVENTS - 3, MAX_BYTES - RESERVE_BYTES // 2
            else:
                count_cap, bytes_cap = MAX_EVENTS - RESERVE_EVENTS, MAX_BYTES - RESERVE_BYTES
            if usage["event_count"] >= count_cap or size + addition > bytes_cap:
                category = "events" if usage["event_count"] >= count_cap else "storage"
                stage = "append"
                _limit(record, event, events, size, category, usage, target)
                return WriteResult("missing", ident, occurrence, missing=("storage_limit",))
            stage = "append"
            written = _append(record, event, usage, target)
            if kind == "session_close":
                close_session(record, session_id, task)
            return WriteResult("written", ident, occurrence, written.data["seq"], written.missing)
    except RecordOff:
        return WriteResult("off", missing=(OFF_CODE,))
    except RecordLockFailed:
        code = "lock_failed"
    except RecordUnreadable:
        code = "record_unreadable"
    except EventRefused as refused:
        code = getattr(refused, "code", "envelope_invalid")
    except SessionRefused as refused:
        code = refused.code
    except _StorageLimit:
        code = "append_failed"  # no durable marker: never claim a recorded storage refusal
    except OSError:
        code = "lock_failed" if stage == "lock" else "append_failed"
    except ValueError:
        code = "session_invalid" if stage == "session" else "envelope_invalid"
    except Exception:  # noqa: BLE001 - telemetry must not change the caller's return value
        code = "internal_error"
    return WriteResult("missing", ident, occurrence, missing=(code,))


__all__ = ["WriteResult", "append_typed"]
