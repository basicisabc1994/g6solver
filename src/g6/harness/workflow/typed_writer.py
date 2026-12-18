# SPDX-License-Identifier: Apache-2.0
"""One nonfatal typed append path; the existing Event and ProjectRecord own the hash chain.

This module observes no product boundary itself. Callers supply host identities and already known facts. It reads
only this project's workflow record, never referenced artifacts, and calls no model. A session writer gate serialises
retry lookup, accounting, reservation and append. The separate sequence lock is released BEFORE the chain append.
"""
from __future__ import annotations

import dataclasses
import errno
import json
import os
import stat
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from g6.core.ledger import canonical, digest
from g6.harness.workflow import policy, typed_schema as schema
from g6.harness.workflow._session_locks import held, session_gate
from g6.harness.workflow._store import (OFF_CODE, RecordLockFailed, RecordOff, RecordUnreadable,
                                       _settlement_seen, _settling, admit)
from g6.harness.workflow.record import (TIME_FORMAT, Event, EventRefused, ProjectRecord, Ref, event_id, format_time,
                                       _SessionHintUnreadable, now, workflow_source)
from g6.harness.workflow.session_store import (SessionRefused, close_session, load_accounting, load_session,
                                               _cleanup_legacy, reserve_sequence, session_path, write_state)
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
    # A cut after an append can precede publication of its run identity. Discover that
    # evidence even when the next call belongs to another run. Recovery files never supply authority.
    if record is not None and hasattr(record, "session_approval_runs"):
        for task, run in record.session_approval_runs(session_id):
            if (task, run) in chains:
                continue
            entries = record.run_chain(task, run).entries()
            if any(entry["kind"] in schema.REGISTRY
                   and type(entry["body"]["data"].get("w_version")) is int
                   and entry["body"]["data"]["w_version"] == 1
                   and entry["body"]["data"].get("session_id") == session_id for entry in entries):
                chains[task, run] = entries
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
    index = session_path(record, event.data["session_id"])
    with _locked(index), held(index):
        previous_state = load_session(record, event.data["session_id"], event.task)
        previous_usage = load_accounting(record, event.data["session_id"])
        existed = any(_session_present(p) for p in (
            index, index.with_name(event.data["session_id"] + policy.SESSION_SUFFIX),
            index.with_name(event.data["session_id"] + policy.SESSION_ACCOUNTING)))
    updated["runs"] = [list(pair) for pair in sorted(
        {tuple(pair) for pair in previous_usage["runs"]} | {tuple(pair) for pair in updated["runs"]})]
    if event.kind == "candidate_approval":
        # No disk reservation to withdraw: only strict checked absence may discard the in-memory proposal.
        # Admission precedes the append. Even a later switch-off must retain a stored/unknown position.
        admit(index)
        seq = event.data["seq"]
        if seq == schema.MAX_U:
            raise SessionRefused("sequence_exhausted")
        proposed = {**previous_state, "next_seq": seq + 1}
        event = dataclasses.replace(event, data={**event.data, "seq": seq})
        try:
            if not record.run_chain(event.task, event.run).exists():
                raise RecordUnreadable("the approval run can no longer be read")
            if not record.append(event):
                raise OSError
        except Exception:
            try:
                _require_approval_absent(record, event)
            except Exception:
                try:
                    write_state(index, proposed, updated, admitted=True)
                except Exception:
                    pass  # Publication failure keeps exact old/new bytes; event evidence survives for retry.
                raise RecordUnreadable("an approval write outcome cannot be established") from None
            raise
        try:
            write_state(index, proposed, updated, admitted=True)
        except Exception:
            raise RecordUnreadable("the approval state could not be published") from None
    else:
        options = {"minimum": event.data["seq"]} if event.data["seq"] > previous_state["next_seq"] else {}
        seq = reserve_sequence(record, event.data["session_id"], event.task, accounting=updated, **options)
        event = dataclasses.replace(event, data={**event.data, "seq": seq})
        if _ordinary_stat(record.run_chain(event.task, event.run).path) is None:
            if not _withdraw_reservation(record, event, previous_state, previous_usage, existed=existed,
                                         charge=addition + 16):
                raise RecordUnreadable("the event already holds its reservation")
            raise EventRefused("the run is no longer held")
        try:
            if not record.append(event):
                raise OSError
        except _SessionHintUnreadable:
            # The hint failed before the ledger append. Withdraw only this reservation from current state;
            # other append failures keep their existing unknown-outcome/gap rules.
            if not _withdraw_reservation(record, event, previous_state, previous_usage, existed=existed,
                                         charge=addition + 16):
                raise RecordUnreadable("the event already holds its reservation") from None
            raise
    usage.update(updated)
    entries.append({})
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


def _ordinary_stat(path):
    """Only lstat ENOENT/ENOTDIR prove absence of the name, never a missing link target."""
    try:
        named = os.lstat(path)
    except OSError as failure:
        if failure.errno in (errno.ENOENT, errno.ENOTDIR):
            return None
        raise RecordUnreadable("the reserved run cannot be stated") from None
    if (not stat.S_ISREG(named.st_mode) or getattr(named, "st_nlink", 1) > 1
            or getattr(named, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise RecordUnreadable("the reserved run is not a regular file")
    try:
        current = os.stat(path)
    except OSError:
        raise RecordUnreadable("the reserved run can no longer be stated") from None
    if (not stat.S_ISREG(current.st_mode) or getattr(current, "st_nlink", 1) > 1
            or getattr(current, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise RecordUnreadable("the reserved run is not a regular file")
    return current


def _session_present(path) -> bool:
    """A failed name probe is absence only for ENOENT/ENOTDIR, never for access or sharing errors."""
    try:
        named = os.lstat(path)
    except OSError as failure:
        if failure.errno in (errno.ENOENT, errno.ENOTDIR):
            return False
        raise RecordUnreadable("the session name cannot be stated") from None
    if (not stat.S_ISREG(named.st_mode) or getattr(named, "st_nlink", 1) > 1
            or getattr(named, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise RecordUnreadable("the session name is not a regular file")
    return True


def _withdraw_reservation(record: ProjectRecord, event: Event, state: dict, usage: dict, *,
                          existed: bool = True, charge: int = 0) -> bool:
    """Under the writer gate, withdraw only on proven absence; unknown reads retain every position."""
    from g6.harness.workflow.lifecycle import _remove

    session = event.data["session_id"]
    index = session_path(record, session)
    with session_gate(index, session=session, locker=_locked):
        chain = record.run_chain(event.task, event.run)
        if _ordinary_stat(chain.path) is not None:
            # A positive observation followed by disappearance is unknown, never an empty chain.
            token = _settling.set(True)
            seen_token = _settlement_seen.set({chain.path})
            try:
                with chain.open(write=False) as opened:
                    if any(entry["id"] == event.event_id for entry in opened.entries()):
                        return False
            finally:
                _settlement_seen.reset(seen_token)
                _settling.reset(token)
        with _locked(index), held(index):
            # The old arguments describe the caller's reservation, never the publication to restore.
            if not any(_session_present(path) for path in (
                    index, index.with_name(session + policy.SESSION_SUFFIX),
                    index.with_name(session + policy.SESSION_ACCOUNTING))):
                return True  # Deletion already removed it; withdrawal must never recreate it.
            current = load_session(record, session, event.task)
            accounting = load_accounting(record, session)
            seq = event.data["seq"]
            reserved = current["next_seq"] > seq
            next_seq = current["next_seq"] - int(reserved and current["next_seq"] == seq + 1)
            # Every current locator needs a present run. An older absent locator must not
            # keep a brand-new reservation alive or stand in for retained event evidence.
            runs = [pair for pair in accounting["runs"]
                    if _ordinary_stat(record.run_chain(pair[0], f"{pair[1]:032x}").path) is not None]
            updated = {**accounting, "runs": runs, "event_count": accounting["event_count"] - int(reserved),
                       "new_bytes": accounting["new_bytes"] - (charge if reserved else 0)}
            if updated["event_count"] < 0 or updated["new_bytes"] < 0:
                raise RecordUnreadable("the reservation charge cannot be established")
            candidates = []
            # A removed task may be replaced by a retained run's task; a later accepted binding wins.
            if current["current_task"] == event.task:
                try:
                    task_info = os.lstat(record.root / "tasks" / event.task)
                except OSError as failure:
                    if failure.errno not in (errno.ENOENT, errno.ENOTDIR):
                        raise RecordUnreadable("the current task cannot be stated") from None
                    candidates = sorted({(task, run) for task, run in [*runs, *usage["runs"]]
                                         if task != event.task})
                else:
                    if (not stat.S_ISDIR(task_info.st_mode)
                            or getattr(task_info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                        raise RecordUnreadable("the current task is not a directory")
            if not candidates:
                # Only an otherwise empty newly-created session may disappear. Later bindings/closure survive.
                if (not existed and not next_seq and not runs and not current["closed"]
                        and current["current_task"] == event.task):
                    _remove([index, index.with_name(index.name + policy.PART)])
                    return True
                write_state(index, {**current, "next_seq": next_seq}, updated)
                return True
        # Prior accounting is a locator only. Check the named session events under the writer
        # gate, with the index lock released before taking any chain lock. Never restore old
        # counters, positions, closure or run inventory from that locator.
        tasks = set()
        for task, run in candidates:
            chain = record.run_chain(task, f"{run:032x}")
            observed = _ordinary_stat(chain.path)
            if observed is None:
                continue
            token = _settling.set(True)
            seen_token = _settlement_seen.set({chain.path})
            try:
                if any(e.project == record.project and e.task == task and e.run == f"{run:032x}"
                       and e.kind in schema.REGISTRY and not schema.validate(e.kind, e.data)
                       and e.data["session_id"] == session
                       for e in record.events(task=task, run=f"{run:032x}")):
                    tasks.add(task)
                after = _ordinary_stat(chain.path)
                if after is None or any(getattr(observed, key, None) != getattr(after, key, None)
                                        for key in ("st_dev", "st_ino", "st_mode")):
                    raise RecordUnreadable("a retained run changed during withdrawal")
            finally:
                _settlement_seen.reset(seen_token)
                _settling.reset(token)
        with _locked(index), held(index):
            if (load_session(record, session, event.task) != current
                    or load_accounting(record, session) != accounting):
                raise RecordUnreadable("the session changed during withdrawal")
            if tasks:
                current = {**current, "current_task": sorted(tasks)[0]}
            if (not existed and not next_seq and not runs and not current["closed"]
                    and current["current_task"] == event.task):
                _remove([index, index.with_name(index.name + policy.PART)])
                return True
            write_state(index, {**current, "next_seq": next_seq}, updated)
    return True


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
    cleanup_token = _cleanup_legacy.set(False)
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
        with session_gate(path, session=session_id, locker=_locked):
            stage = "session"
            usage = load_accounting(record, session_id)
            stage = "read"
            runs = {(t, f"{r:032x}") for t, r in usage["runs"]} | {(task, run)}
            chains = {pair: record.run_chain(*pair).entries() for pair in runs}
            target = chains[task, run]
            if not target:
                return WriteResult("missing", ident, occurrence, missing=("envelope_invalid",))
            events, actual_bytes = _held(record, session_id, chains)
            runs.update((e.task, e.run) for e in events)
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
            with _locked(path), held(path):
                stage = "session"
                state = load_session(record, session_id, task)
            positions = [e.data["seq"] for e in events]
            # An approval can reach the ledger before state publication (process cut or a Windows reader).
            # Only valid approval evidence may advance an unpublished position; never replay older state bytes.
            ahead = [e for e in events if e.data["seq"] >= state["next_seq"]]
            if ahead and all(e.kind == "candidate_approval" for e in ahead):
                state = {**state, "next_seq": max(e.data["seq"] for e in ahead) + 1}
            if len(set(positions)) != len(positions) or any(seq >= state["next_seq"] for seq in positions):
                return WriteResult("missing", ident, occurrence, missing=("session_invalid",))
            # An index ahead of accounting names reserved positions without events, never a dead session.
            usage["event_count"] = max(usage["event_count"], state["next_seq"], len(events))
            usage["new_bytes"] = max(usage["new_bytes"], actual_bytes)
            runs |= {(e.task, e.run) for e in events}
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
    finally:
        _cleanup_legacy.reset(cleanup_token)
    return WriteResult("missing", ident, occurrence, missing=(code,))


__all__ = ["WriteResult", "append_typed"]
