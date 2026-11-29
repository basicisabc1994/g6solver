# SPDX-License-Identifier: Apache-2.0
"""The five-field session sequence index; no event bodies and no model work under its lock."""
from __future__ import annotations

from pathlib import Path

from g6.core.ledger import canonical
from g6.core.decoder_limits import json_value
from g6.harness.workflow import policy
from g6.harness.workflow._store import admit, plain, write_whole
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.typed_schema import MAX_U, accepts
from g6.workforce.receipt_store import _locked

SESSION_SCHEMA = "workflow_session_v1"
_FIELDS = {"schema", "session_id", "next_seq", "current_task", "closed"}
ACCOUNTING_SCHEMA = "workflow_session_usage_v1"


class SessionRefused(ValueError):
    """Only codes this module emits; no stored value is used to construct one."""

    def __init__(self, code: str) -> None:
        if code not in {"session_invalid", "session_closed", "sequence_exhausted"}:
            code = "session_invalid"
        self.code = code
        super().__init__(code)


def _unique(pairs: list[tuple[str, object]]) -> dict:
    if len({key for key, _ in pairs}) != len(pairs):
        raise SessionRefused("session_invalid")
    return dict(pairs)


def session_path(record: ProjectRecord, session_id: str) -> Path:
    if not accepts("H", session_id):
        raise SessionRefused("session_invalid")
    return record.root / policy.SESSIONS / (session_id + policy.SESSION_SUFFIX)


def load_session(record: ProjectRecord, session_id: str, task: str) -> dict:
    """Read only the index, while holding its lock; absence starts at zero, damage never does."""
    path = session_path(record, session_id)
    if not accepts("H", task):
        raise SessionRefused("session_invalid")
    if not plain(path):
        return dict(schema=SESSION_SCHEMA, session_id=session_id, next_seq=0, current_task=task, closed=False)
    if path.stat().st_size > 1024:
        raise SessionRefused("session_invalid")
    body = json_value(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    if (type(body) is not dict or set(body) != _FIELDS or body["schema"] != SESSION_SCHEMA
            or body["session_id"] != session_id or not accepts("U", body["next_seq"])
            or not accepts("H", body["current_task"]) or type(body["closed"]) is not bool):
        raise SessionRefused("session_invalid")
    return body


def load_accounting(record: ProjectRecord, session_id: str) -> dict:
    """Closed conservative counters and touched identities, read under the writer gate; no event bodies."""
    path = session_path(record, session_id).with_name(session_id + policy.SESSION_ACCOUNTING)
    if not plain(path):
        return dict(schema=ACCOUNTING_SCHEMA, session_id=session_id, event_count=0, new_bytes=0, runs=[])
    if path.stat().st_size > 4 * 1024 * 1024:
        raise SessionRefused("session_invalid")
    body = json_value(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    if (type(body) is not dict or set(body) != {"schema", "session_id", "event_count", "new_bytes", "runs"}
            or body["schema"] != ACCOUNTING_SCHEMA or body["session_id"] != session_id
            or not accepts("U", body["event_count"]) or not accepts("U", body["new_bytes"])
            or type(body["runs"]) is not list or len(body["runs"]) > 20_000):
        raise SessionRefused("session_invalid")
    for pair in body["runs"]:
        if (type(pair) is not list or len(pair) != 2 or not accepts("H", pair[0])
                or type(pair[1]) is not int or not 0 <= pair[1] < 2**128):
            raise SessionRefused("session_invalid")
    if len({(p[0], p[1]) for p in body["runs"]}) != len(body["runs"]):
        raise SessionRefused("session_invalid")
    return body


def reserve_sequence(record: ProjectRecord, session_id: str, task: str, *, accounting: dict | None = None) -> int:
    """Durably reserve BEFORE append. Caller holds the writer gate; release this lock before a run-chain lock.

    Artifact/loop locks precede the writer gate, then this sequence lock. A failure after this write leaves a gap.
    No retries silently fill a gap. No model work occurs while any of these locks is held.
    """
    path = session_path(record, session_id)
    admit(path)
    with _locked(path):
        body = load_session(record, session_id, task)
        if body["closed"]:
            raise SessionRefused("session_closed")
        seq = body["next_seq"]
        if seq == MAX_U:
            raise SessionRefused("sequence_exhausted")
        if accounting is not None:
            # Both are durable before append. A crash between these writes can only overstate usage.
            write_whole(path.with_name(session_id + policy.SESSION_ACCOUNTING), canonical(accounting) + "\n")
        write_whole(path, canonical({**body, "next_seq": seq + 1, "current_task": task}) + "\n")
        return seq


def close_session(record: ProjectRecord, session_id: str, task: str) -> None:
    path = session_path(record, session_id)
    admit(path)
    with _locked(path):
        body = load_session(record, session_id, task)
        write_whole(path, canonical({**body, "closed": True}) + "\n")


__all__ = ["session_path", "reserve_sequence"]
