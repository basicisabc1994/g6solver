# SPDX-License-Identifier: Apache-2.0
"""Single-file completion publication and alias-safe session writes.

The checksum detects incomplete or modified bytes, not a same-user forgery.
A same-user writer can plant matching attempt evidence with a recomputed checksum.
The caller holds the session lock throughout publication and delivery.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import uuid

from g6.core import cloud_consent as cloud
from g6.core.decoder_limits import json_value


def canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def replace_bytes(path: Path, body: bytes, *, before_replace=None) -> None:
    """Never open a destination inode for writing, including a planted hard link."""
    fresh = path.with_name(f'.{path.name}.{uuid.uuid4().hex}.new')
    try:
        with fresh.open('xb') as out:
            out.write(body)
            out.flush()
            os.fsync(out.fileno())
        if before_replace is not None:
            before_replace()
        os.replace(fresh, path)
    finally:
        fresh.unlink(missing_ok=True)


class _ExclusivePath(type(Path())):
    """Keep the bound retained writer, changing only its scratch-file creation."""

    def write_bytes(self, data):
        self.unlink(missing_ok=True)
        with self.open('xb') as out:
            return out.write(data)


def write_retained(path: Path, body: bytes) -> None:
    cloud.write_retained(_ExclusivePath(path), body)


def read(session: Path) -> dict | None:
    path = session / 'finish.json'
    if not path.exists():
        return None
    envelope = json_value(path.read_bytes())
    payload = envelope['payload']
    if envelope['sha256'] != cloud.sha256(canonical(payload)):
        raise ValueError('completion record checksum mismatch')
    completion = payload['completion']
    if payload['digest'] != cloud.sha256(canonical(completion)):
        raise ValueError('completion identity mismatch')
    if (not isinstance(completion['report'], str) or not isinstance(completion['state'], dict)
            or not isinstance(payload['state'], dict) or not isinstance(payload['reply'], dict)
            or not isinstance(payload['delivered'], bool) or not isinstance(payload['policy_applied'], bool)):
        raise ValueError('malformed completion record')
    if (any(not isinstance(completion[key], str) for key in ('code', 'ending', 'patch'))
            or set(payload['reply']) != {'action', 'text', 'code', 'note', 'ending'}
            or any(not isinstance(value, str) for value in payload['reply'].values())
            or payload['reply']['action'] not in ('stop', 'continue', 'wait')):
        raise ValueError('malformed completion reply')
    return payload


def attempted(session: Path, record: dict) -> bool:
    """An optional attempt receipt counts only for this checked completion."""
    expected = dict(digest=record['digest'], binding=record['completion']['binding'], delivery_attempted=True)
    try:
        envelope = json_value((session / 'finish_attempt.json').read_bytes())
        payload = envelope['payload']
        return (envelope['sha256'] == cloud.sha256(canonical(payload))
                and payload == expected and payload['delivery_attempted'] is True)
    except (OSError, TypeError, ValueError, KeyError, RecursionError, MemoryError):
        return False


def mark_attempt(session: Path, record: dict) -> None:
    """Fallback when a reader holds finish.json; never write through an alias."""
    payload = dict(digest=record['digest'], binding=record['completion']['binding'], delivery_attempted=True)
    replace_bytes(session / 'finish_attempt.json',
                  canonical(dict(payload=payload, sha256=cloud.sha256(canonical(payload)))))


def clear_attempt(session: Path) -> None:
    try:
        (session / 'finish_attempt.json').unlink(missing_ok=True)
    except OSError:
        # A stale receipt cannot match a different completion. A delivered
        # record remains authoritative if a reader prevents receipt cleanup.
        pass


def publish(session: Path, payload: dict, *, alternate: dict | None = None, unchanged=None) -> dict:
    """Prepare complete candidates before the last identity observation."""
    target = session / 'finish.json'
    candidates = [payload] if alternate is None else [payload, alternate]
    fresh = []
    try:
        for candidate in candidates:
            path = target.with_name(f'.finish.{uuid.uuid4().hex}.new')
            fresh.append(path)
            body = canonical({'payload': candidate, 'sha256': cloud.sha256(canonical(candidate))})
            with path.open('xb') as out:
                out.write(body)
                out.flush()
                os.fsync(out.fileno())
        choice = 0 if unchanged is None or unchanged() else 1
        os.replace(fresh[choice], target)
        # An edit may land inside replace, after the last observation. Publish
        # the already prepared earlier-patch result before returning any reply.
        if unchanged is not None and choice == 0 and not unchanged():
            choice = 1
            os.replace(fresh[choice], target)
        return candidates[choice]
    finally:
        for path in fresh:
            path.unlink(missing_ok=True)
