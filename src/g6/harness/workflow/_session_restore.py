# SPDX-License-Identifier: Apache-2.0
"""Removal-only journal for an approval's exact session-pair withdrawal.

The writer gate precedes the index lock. Journal bytes are recovery material, never event authority.
Only a digest-checked whole pair permits removal of the marker, and that removal is always last.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from g6.core.ledger import canonical
from g6.harness.workflow import policy
from g6.harness.workflow._store import RecordUnreadable, plain
from g6.workforce.receipt_store import _locked

INTENT = ".restore-intent"
_locks: ContextVar[frozenset[Path]] = ContextVar("workflow_session_locks", default=frozenset())
_restoring: ContextVar[frozenset[Path]] = ContextVar("workflow_session_restores", default=frozenset())


def marker_path(index: Path) -> Path:
    return index.with_name(index.name + INTENT)


@contextmanager
def held(*paths):
    """Mark locks already acquired by a caller; keep its lock implementation and acquisition order."""
    token = _locks.set(_locks.get() | set(paths))
    try:
        yield
    finally:
        _locks.reset(token)


@contextmanager
def session_gate(index: Path, *, session: str | None = None, locker=None):
    """Reentrant within this synchronous call, still an OS writer gate across callers."""
    session = index.name.removesuffix(policy.SESSION_SUFFIX) if session is None else session
    path = index.with_name(session + policy.SESSION_WRITER)
    if path in _locks.get():
        yield
        return
    with (_locked(path) if locker is None else locker(path)):
        token = _locks.set(_locks.get() | {path})
        try:
            yield
        finally:
            _locks.reset(token)


@contextmanager
def session_index(index: Path):
    if index in _locks.get():
        yield
        return
    with _locked(index):
        token = _locks.set(_locks.get() | {index})
        try:
            yield
        finally:
            _locks.reset(token)


def _bytes(path: Path) -> bytes | None:
    return path.read_bytes() if plain(path) else None


def _pack(data: bytes | None) -> dict:
    return {"bytes": None if data is None else base64.b64encode(data).decode("ascii"),
            "sha256": None if data is None else hashlib.sha256(data).hexdigest()}


def _unpack(item: dict) -> bytes | None:
    if type(item) is not dict or set(item) != {"bytes", "sha256"}:
        raise ValueError
    if item["bytes"] is None:
        if item["sha256"] is not None:
            raise ValueError
        return None
    value = base64.b64decode(item["bytes"], validate=True)
    if hashlib.sha256(value).hexdigest() != item["sha256"]:
        raise ValueError
    return value


def read_intent(index: Path) -> dict | None:
    marker = marker_path(index)
    try:
        if not plain(marker):
            return None
        if marker.stat().st_size > 24 * 1024 * 1024:
            raise ValueError
        body = json.loads(marker.read_bytes())
        if (type(body) is not dict or set(body) != {"schema", "task", "session", "prior", "reserved", "asides"}
                or body["schema"] != "workflow_session_restore_v1"
                or body["session"] + policy.SESSION_SUFFIX != index.name
                or type(body["task"]) is not str or len(body["task"]) != 64
                or any(c not in "0123456789abcdef" for c in body["task"])
                or type(body["asides"]) is not list or len(body["asides"]) != 3):
            raise ValueError
        if any(type(name) is not str for name in body["asides"]):
            raise ValueError
        aside, index_stage, usage_stage = body["asides"]
        prefix = index.name + ".withdraw-"
        nonce = aside.removeprefix(prefix).removesuffix(policy.PART)
        if (aside != prefix + nonce + policy.PART or len(nonce) != 32
                or any(c not in "0123456789abcdef" for c in nonce)
                or index_stage != aside + ".index" + policy.PART
                or usage_stage != aside + ".usage" + policy.PART):
            raise ValueError
        for key in ("prior", "reserved"):
            if type(body[key]) is not list or len(body[key]) != 2:
                raise ValueError
            body[key] = tuple(_unpack(item) for item in body[key])
        if any(data is None for data in body["reserved"]):
            raise ValueError
        return body
    except (OSError, ValueError, TypeError, KeyError, RecursionError, MemoryError):
        raise RecordUnreadable("a session restore intent cannot be read") from None


def begin(index: Path, accounting: Path, saved: tuple, task: str) -> dict:
    """Write and sync intent with O_EXCL before any move; a failed creation changes no session byte."""
    reserved = (_bytes(index), _bytes(accounting))
    if any(data is None for data in reserved):
        raise RecordUnreadable("a reserved session pair cannot be read")
    aside = index.name + ".withdraw-" + uuid.uuid4().hex + policy.PART
    body = dict(schema="workflow_session_restore_v1", task=task,
                session=index.name.removesuffix(policy.SESSION_SUFFIX),
                prior=[_pack(data) for data in saved], reserved=[_pack(data) for data in reserved],
                asides=[aside, aside + ".index" + policy.PART, aside + ".usage" + policy.PART])
    marker = marker_path(index)
    descriptor = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write((canonical(body) + "\n").encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
    except OSError:
        # No pair mutation has occurred. A creation failure must not strand an incomplete intent.
        marker.unlink()
        raise
    body.update(prior=saved, reserved=reserved)
    return body


def put(path: Path, data: bytes | None, stage: Path) -> None:
    """Idempotent exact-byte restore; its temporary file is named in the durable intent."""
    if _bytes(path) == data:
        return
    if data is None:
        path.unlink()
        return
    plain(stage)  # Refuse linked/nonregular pre-existing recovery material.
    descriptor = os.open(stage, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(stage, path)


def whole(index: Path, accounting: Path, pair: tuple) -> bool:
    return (_bytes(index), _bytes(accounting)) == pair


def finish(index: Path, accounting: Path, body: dict) -> None:
    if not any(whole(index, accounting, body[key]) for key in ("prior", "reserved")):
        raise OSError("session restore unfinished")
    for name in body["asides"]:
        path = index.with_name(name)
        if plain(path):
            path.unlink()
    # No session mutation or aside cleanup may follow publication of a settled pair.
    marker_path(index).unlink()


def restore_pair(index: Path, accounting: Path, body: dict, key: str) -> bool:
    """Each rollback step is independent, even if a reader blocks its peer."""
    for path, data, stage in ((accounting, body[key][1], body["asides"][2]),
                              (index, body[key][0], body["asides"][1])):
        try:
            put(path, data, index.with_name(stage))
        except (OSError, RecordUnreadable):
            pass
    try:
        return whole(index, accounting, body[key])
    except (OSError, RecordUnreadable):
        return False


def recover(index: Path) -> None:
    """The next open settles a whole digest-checked pair, or exposes only unknown until holders release."""
    if not os.path.lexists(marker_path(index)):
        return
    if index in _restoring.get():
        raise RecordUnreadable("a session restore is in progress")
    try:
        with session_gate(index), session_index(index):
            body = read_intent(index)
            if body is None:
                return
            token = _restoring.set(_restoring.get() | {index})
            try:
                accounting = index.with_name(body["session"] + policy.SESSION_ACCOUNTING)
                # Keep an already-whole outcome; otherwise prefer the prior pair, then the reservation.
                if not any(whole(index, accounting, body[key]) for key in ("prior", "reserved")):
                    if not restore_pair(index, accounting, body, "prior"):
                        if not restore_pair(index, accounting, body, "reserved"):
                            raise OSError("session restore unfinished")
                finish(index, accounting, body)
            finally:
                _restoring.reset(token)
    except OSError:
        raise RecordUnreadable("a session restore cannot yet be completed") from None


@contextmanager
def reading(index: Path, session: str, present=plain):
    """Ordinary absent-session reads stay read-only; an intent fences both sides of a read."""
    marker = index.with_name(session + policy.SESSION_SUFFIX + INTENT)
    if present(marker):
        recover(Path(index))
    try:
        yield
    finally:
        if present(marker):
            raise RecordUnreadable("a session restore is in progress")


def owned_paths(index: Path, folder: Path) -> list[Path]:
    """Discover also old stranded asides and stages without trusting any stored path."""
    prefix = index.name + ".withdraw-"
    return [*sorted(p for p in folder.glob(prefix + "*") if p.name.startswith(prefix)),
            *(p for p in folder.glob(index.name + INTENT) if p.name == index.name + INTENT)]
