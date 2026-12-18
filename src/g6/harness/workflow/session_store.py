# SPDX-License-Identifier: Apache-2.0
"""One atomic session document, with read-only support for the legacy index/accounting pair."""
from __future__ import annotations

from contextlib import nullcontext
from contextvars import ContextVar
import os
from pathlib import Path

from g6.core.ledger import canonical
from g6.core.decoder_limits import json_value
from g6.core.fs_probe import exists as named_exists
from g6.harness.workflow import policy
from g6.harness.workflow._store import RecordUnreadable, _replace, _rewrite_mtime, admit, on_disk, plain
from g6.harness.workflow._session_locks import held, session_gate
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.typed_schema import MAX_U, accepts
from g6.workforce.receipt_store import _locked

SESSION_SCHEMA = "workflow_session_v1"
_FIELDS = {"schema", "session_id", "next_seq", "current_task", "closed"}
ACCOUNTING_SCHEMA = "workflow_session_usage_v1"
STATE_SCHEMA = "workflow_session_state_v1"
_RESERVATION_ONLY = object()
_cleanup_legacy: ContextVar[bool] = ContextVar("workflow_session_cleanup", default=True)


class SessionRefused(ValueError):
    """Only codes this module emits; no stored value is used to construct one."""

    def __init__(self, code: str) -> None:
        if code not in {"session_invalid", "session_closed", "sequence_exhausted", "storage_limit"}:
            code = "session_invalid"
        self.code = code
        super().__init__(code)


def _unique(pairs: list[tuple[str, object]]) -> dict:
    if len({key for key, _ in pairs}) != len(pairs):
        raise SessionRefused("session_invalid")
    return dict(pairs)


def session_path(record: ProjectRecord, session_id: str) -> Path:
    if not isinstance(session_id, str) or not accepts("H", os.path.normcase(session_id)):
        raise SessionRefused("session_invalid")
    return on_disk(record.root / policy.SESSIONS / (session_id + policy.SESSION_STATE))


def legacy_paths(path: Path, session: str) -> tuple[Path, Path]:
    return (on_disk(path.with_name(session + policy.SESSION_SUFFIX)),
            on_disk(path.with_name(session + policy.SESSION_ACCOUNTING)))


def session_mtime(path: Path) -> int | None:
    """Under the gate, retain the sweep's representative clock: state, legacy index, then usage."""
    try:
        names = {os.path.normcase(entry.name) for entry in path.parent.iterdir()}
    except FileNotFoundError:
        return None
    except OSError:
        raise RecordUnreadable("the session clock cannot be read") from None
    session = path.name[:-len(policy.SESSION_STATE)]
    for candidate in (path, *legacy_paths(path, session)):
        if os.path.normcase(candidate.name) in names:
            if not plain(candidate):
                raise RecordUnreadable("the session clock can no longer be read")
            return candidate.stat().st_mtime_ns
    return None


def _discard_legacy(path: Path, session: str, *, strict: bool = False) -> int:
    """The published state wins, even when interrupted cleanup leaves one or both obsolete peers."""
    removed = 0
    for legacy in legacy_paths(path, session):
        try:
            if named_exists(legacy):
                legacy.unlink()
                removed += 1
        except FileNotFoundError:
            pass
        except OSError:
            if strict:
                failure = OSError("obsolete session removal unfinished")
                failure.removed = removed
                raise failure from None
            # A reader may hold an obsolete file; retry on a later open, never fall back to it.
    return removed


def _read_state(path: Path, session: str, *, preserve_io_errors: bool = False) -> dict | None:
    """Deletion must distinguish an intact file held open elsewhere from decoded damage."""
    if not plain(path):
        return None
    try:
        if path.stat().st_size > 4 * 1024 * 1024 + 2048:
            raise ValueError
        document = json_value(path.read_bytes(), object_pairs_hook=_unique)
        if type(document) is not dict or set(document) != {"schema", "version", "index", "accounting"}:
            raise ValueError
        if document["schema"] != STATE_SCHEMA or type(document["version"]) is not int or document["version"] != 1:
            raise ValueError
        _check_session(document["index"], session)
        _check_accounting(document["accounting"], session)
        return document
    except OSError:
        if preserve_io_errors:
            raise
        raise RecordUnreadable("the session state cannot be read") from None
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, MemoryError):
        raise RecordUnreadable("the session state cannot be read") from None


def _published(path: Path, session: str, *, cleanup: bool = True) -> dict | None:
    # Removing obsolete peers is a write: it takes the writer gate only when a
    # published state and a legacy peer both exist, so the folder already does.
    # Review-time reads (the frame's history and binding reads) turn it off.
    document = _read_state(path, session)
    if document is not None and cleanup and _cleanup_legacy.get():
        try:
            if any(named_exists(p) for p in legacy_paths(path, session)):
                with session_gate(path, session=session, locker=_locked):
                    _discard_legacy(path, session)
        except OSError:
            pass
    return document


def load_pair(record: ProjectRecord, session_id: str, task: str, *, cleanup: bool = True) -> tuple[dict, dict]:
    """Select one representation once. A damaged authority never falls back to older bytes."""
    if not accepts("H", task):
        raise SessionRefused("session_invalid")
    document = _published(session_path(record, session_id), session_id, cleanup=cleanup)
    if document is not None:
        return document["index"], document["accounting"]
    return _load_session(record, session_id, task), _load_accounting(record, session_id)


def load_session(record: ProjectRecord, session_id: str, task: str, *, part: bool = False) -> dict:
    if not accepts("H", task):
        raise SessionRefused("session_invalid")
    document = _published(session_path(record, session_id), session_id)
    return document["index"] if document is not None else _load_session(record, session_id, task, part=part)


def write_state(path: Path, index: dict, accounting: dict, *, admitted: bool = False) -> None:
    """Admit before creating a temp; exactly one replace publishes both components."""
    if not admitted:
        admit(path)
    _check_session(index, index["session_id"])
    _check_accounting(accounting, index["session_id"])
    document = dict(schema=STATE_SCHEMA, version=1, index=index, accounting=accounting)
    token = _rewrite_mtime.set(session_mtime(path))
    try:
        _replace(path, canonical(document) + "\n")
    finally:
        _rewrite_mtime.reset(token)
    _discard_legacy(path, index["session_id"])


def _load_session(record: ProjectRecord, session_id: str, task: str, *, part: bool = False) -> dict:
    """Read only the index, while holding its lock; absence starts at zero, damage never does."""
    path = on_disk(session_path(record, session_id).with_name(session_id + policy.SESSION_SUFFIX))
    if part:
        path = on_disk(path.with_name(path.name + policy.PART))
    if not accepts("H", task):
        raise SessionRefused("session_invalid")
    if not plain(path):
        return dict(schema=SESSION_SCHEMA, session_id=session_id, next_seq=0, current_task=task, closed=False)
    if path.stat().st_size > 1024:
        raise SessionRefused("session_invalid")
    body = json_value(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    _check_session(body, session_id)
    return body


def _check_session(body: object, session_id: str) -> None:
    if (type(body) is not dict or set(body) != _FIELDS or body["schema"] != SESSION_SCHEMA
            or not isinstance(body["session_id"], str)
            or os.path.normcase(body["session_id"]) != os.path.normcase(session_id)
            or not accepts("U", body["next_seq"])
            or not accepts("H", body["current_task"]) or type(body["closed"]) is not bool):
        raise SessionRefused("session_invalid")


def load_accounting(record: ProjectRecord, session_id: str, *, part: bool = False) -> dict:
    document = _published(session_path(record, session_id), session_id)
    return document["accounting"] if document is not None else _load_accounting(record, session_id, part=part)


def _load_accounting(record: ProjectRecord, session_id: str, *, part: bool = False) -> dict:
    """Closed conservative counters and touched identities, read under the writer gate; no event bodies."""
    path = on_disk(session_path(record, session_id).with_name(session_id + policy.SESSION_ACCOUNTING))
    if part:
        path = on_disk(path.with_name(path.name + policy.PART))
    if not plain(path):
        return dict(schema=ACCOUNTING_SCHEMA, session_id=session_id, event_count=0, new_bytes=0, runs=[])
    if path.stat().st_size > 4 * 1024 * 1024:
        raise SessionRefused("session_invalid")
    body = json_value(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    _check_accounting(body, session_id)
    return body


def _check_accounting(body: object, session_id: str) -> None:
    """The same closed body is required at decoding and reservation."""
    if (type(body) is not dict or set(body) != {"schema", "session_id", "event_count", "new_bytes", "runs"}
            or body["schema"] != ACCOUNTING_SCHEMA or not isinstance(body["session_id"], str)
            or os.path.normcase(body["session_id"]) != os.path.normcase(session_id)
            or not accepts("U", body["event_count"]) or not accepts("U", body["new_bytes"])
            or type(body["runs"]) is not list or len(body["runs"]) > 20_000):
        raise SessionRefused("session_invalid")
    for pair in body["runs"]:
        if (type(pair) is not list or len(pair) != 2 or not accepts("H", pair[0])
                or type(pair[1]) is not int or not 0 <= pair[1] < 2**128):
            raise SessionRefused("session_invalid")
    if len({(p[0], p[1]) for p in body["runs"]}) != len(body["runs"]):
        raise SessionRefused("session_invalid")


def _approval_observations(record: ProjectRecord, session: str) -> tuple | None:
    """Read chains under the writer gate, before acquiring the state-file lock."""
    if not hasattr(record, "session_approval_runs"):
        return None
    from g6.harness.workflow import typed_writer

    return typed_writer._held(record, session)


def _with_approval_positions(index: dict, usage: dict, observed: tuple | None) -> tuple[dict, dict]:
    """Before a direct state write, retain approval positions whose publication was interrupted."""
    if observed is None:
        return index, usage
    events, size = observed
    ahead = [e for e in events if e.data["seq"] >= index["next_seq"]]
    if not ahead:
        return index, usage
    positions = [e.data["seq"] for e in events]
    if not all(e.kind == "candidate_approval" for e in ahead) or len(set(positions)) != len(positions):
        raise SessionRefused("session_invalid")
    next_seq = max(positions) + 1
    runs = sorted({(p[0], p[1]) for p in usage["runs"]} | {(e.task, int(e.run, 16)) for e in events})
    return ({**index, "next_seq": next_seq},
            {**usage, "event_count": max(usage["event_count"], next_seq),
             "new_bytes": max(usage["new_bytes"], size), "runs": [list(pair) for pair in runs]})


def reserve_sequence(record: ProjectRecord, session_id: str, task: str, *,
                     accounting: dict | object = _RESERVATION_ONLY, minimum: int = 0) -> int:
    """Durably reserve BEFORE append. Supplied accounting requires the caller to hold the writer gate.

    Artifact/loop locks precede the writer gate, then this sequence lock. A failure after this write leaves a gap.
    Without accounting, acquire the gate and charge one no-append position, preserving bytes and touched runs.
    Release this lock before a run-chain lock. No retries fill a gap; no model work occurs under these locks.
    Reserving an event for an earlier task never changes the accepted current task.
    """
    if not accepts("U", minimum):
        raise SessionRefused("session_invalid")
    reservation_only = accounting is _RESERVATION_ONLY
    if not reservation_only:
        _check_accounting(accounting, session_id)
    path = session_path(record, session_id)
    admit(path)
    gate = path.with_name(session_id + policy.SESSION_WRITER)
    with (_locked(gate) if reservation_only else nullcontext()), held(gate):
        observed = _approval_observations(record, session_id) if reservation_only else None
        with _locked(path), held(path):
            body = load_session(record, session_id, task)
            if body["closed"]:
                raise SessionRefused("session_closed")
            if reservation_only:
                from g6.harness.workflow import typed_writer

                accounting = load_accounting(record, session_id)
                body, accounting = _with_approval_positions(body, accounting, observed)
            seq = max(body["next_seq"], minimum)
            if seq >= MAX_U:
                raise SessionRefused("sequence_exhausted")
            if reservation_only:
                accounting = {**accounting, "event_count": max(accounting["event_count"], seq) + 1}
                _check_accounting(accounting, session_id)
                if (accounting["event_count"] > typed_writer.MAX_EVENTS - typed_writer.RESERVE_EVENTS
                        or accounting["new_bytes"] >= typed_writer.MAX_BYTES - typed_writer.RESERVE_BYTES):
                    raise SessionRefused("storage_limit")
            if accounting["event_count"] <= seq:
                raise SessionRefused("session_invalid")
            write_state(path, {**body, "next_seq": seq + 1}, accounting)
            return seq


def bind_current_task(record: ProjectRecord, session_id: str, task: str) -> None:
    """Bind an accepted prompt without consuming a sequence position or changing accounting."""
    path = session_path(record, session_id)
    admit(path)
    # An absent session already has this task as its default. A repeated prompt
    # also needs no publication. Check approval recovery before taking this
    # read-only exit; unpublished approval positions still require a real write.
    body, usage = load_pair(record, session_id, task)
    if body["closed"]:
        raise SessionRefused("session_closed")
    if body["current_task"] == task:
        recovered, _ = _with_approval_positions(body, usage, _approval_observations(record, session_id))
        if recovered == body:
            return
    with session_gate(path, session=session_id, locker=_locked):
        observed = _approval_observations(record, session_id)
        with _locked(path), held(path):
            body = load_session(record, session_id, task)
            if body["closed"]:
                raise SessionRefused("session_closed")
            original = body
            body, usage = _with_approval_positions(body, load_accounting(record, session_id), observed)
            if body["current_task"] != task or body != original:
                write_state(path, {**body, "current_task": task}, usage)


def close_session(record: ProjectRecord, session_id: str, task: str) -> None:
    path = session_path(record, session_id)
    admit(path)
    with session_gate(path, session=session_id, locker=_locked):
        observed = _approval_observations(record, session_id)
        with _locked(path), held(path):
            body = load_session(record, session_id, task)
            body, usage = _with_approval_positions(body, load_accounting(record, session_id), observed)
            write_state(path, {**body, "closed": True}, usage)


__all__ = ["session_path", "reserve_sequence"]
