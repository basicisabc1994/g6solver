# SPDX-License-Identifier: Apache-2.0
"""Byte custody for an explicit home-only learning scope; no automatic intake.

The trusted caller supplies the scope, complete reference inventory and a fresh
protected-set check. This is not a receipt authenticator or an authority gate.
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import stat
from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Literal

from g6.core.ledger import digest
from g6.core.storage import PathRefused, contained, g6_home, plain_file
from g6.distill.ledger import failure_writer, retain_before_write
from g6.harness.protected_inventory import resolve_destination
from g6.harness.workflow_boundary import EventBoundary

MAX_BYTES = 64 * 1024 * 1024
MAX_METHODS = 1_000
MAX_FILES = 50_000
ROOTS = ('distill', 'evidence/outcomes', 'evidence/checks', 'evidence/index', 'evidence/exports',
         'evidence/test_receipts.jsonl', 'evidence/test_learning_bindings.jsonl')
Status = Literal['valid', 'empty', 'gap', 'contaminated', 'unreadable']


def _hash(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('expected a SHA-256 digest')


def _frozen(value):
    # Any spelling Windows reads as distill/held_out (case, trailing dots or spaces), on every platform.
    return [part.rstrip('. ').casefold() for part in value.split('/')][:2] == ['distill', 'held_out']


def _relative(value):
    if not isinstance(value, str) or '\\' in value or ':' in value or any(
            part in ('', '.', '..') for part in value.split('/')):
        raise ValueError('expected a plain relative store path')
    if _frozen(value):
        raise ValueError('frozen evaluator data is not portable learning')
    if not any(value == root or value.startswith(root + '/') for root in ROOTS):
        raise ValueError('outside the learning allowlist')
    # Includes credential-like names before any file is opened.
    from g6.harness.protected_inventory import _secret
    if _secret(value) or any(ord(c) < 32 for c in value):
        raise ValueError('noncarryable store path')
    return value


def _home(path):
    path = Path(os.path.abspath(path))
    return path.parent.resolve() / path.name


@dataclass(frozen=True)
class HomeScope:
    home: Path
    scope_id: str

    def __post_init__(self):
        _hash(self.scope_id)
        object.__setattr__(self, 'home', _home(self.home))


@dataclass(frozen=True)
class File:
    path: str
    mode: int
    length: int
    sha256: str

    def __post_init__(self):
        _relative(self.path)
        _hash(self.sha256)
        if (type(self.mode) is not int or not stat.S_ISREG(self.mode)
                or type(self.length) is not int or not 0 <= self.length <= MAX_BYTES):
            raise ValueError('invalid regular-file metadata')

    def body(self):
        return [self.path, self.mode, self.length, self.sha256]


@dataclass(frozen=True)
class Manifest:
    scope_id: str
    files: tuple[File, ...]
    status: Status
    previous_after_sha256: str | None = None
    entries: int = 0  # logical rows are supplied by the caller's authenticated inventory

    def __post_init__(self):
        _hash(self.scope_id)
        if self.previous_after_sha256 is not None:
            _hash(self.previous_after_sha256)
        if self.status not in ('valid', 'empty', 'gap', 'contaminated', 'unreadable'):
            raise ValueError('invalid manifest status')
        if type(self.entries) is not int or self.entries < 0:
            raise ValueError('invalid entry count')

    @property
    def sha256(self):
        bodies = [f.body() for f in self.files]
        if self.status in ('contaminated', 'unreadable'):
            return digest(['g6.memory_manifest.incomplete.v1', self.scope_id, self.status, bodies])
        return digest(['g6.memory_manifest.v1', self.scope_id, bodies])

    @property
    def writable(self):
        return _fits(self, total_bound=True)


def _fits(manifest, *, total_bound):
    paths = [f.path for f in manifest.files]
    return (manifest.status in ('valid', 'empty') and (manifest.status == 'empty') == (not manifest.files)
            and paths == sorted(set(paths)) and len(paths) <= MAX_FILES
            and (not total_bound or sum(f.length for f in manifest.files) <= MAX_BYTES)
            and manifest.entries <= MAX_METHODS)


def _path(scope, relative):
    _relative(relative)
    path = contained(scope.home, relative, refuse_links=True)
    destination = resolve_destination(scope.home, relative)
    if destination.status != 'plain':
        raise ValueError('unsafe learning destination')
    return path


def _identity(found):
    return (found.st_dev, found.st_ino, found.st_mode, found.st_nlink, found.st_size, found.st_mtime_ns)


def _read(scope, relative):
    path = _path(scope, relative)
    before = plain_file(path)
    if before.st_size > MAX_BYTES:
        raise ValueError('store size limit')
    descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0))
    with os.fdopen(descriptor, 'rb') as stream:
        if _identity(os.fstat(stream.fileno())) != _identity(before):
            raise ValueError('learning file changed while opening')
        data = stream.read(before.st_size + 1)
        if len(data) != before.st_size or _identity(os.fstat(stream.fileno())) != _identity(before):
            raise ValueError('learning file changed while reading')
    if _identity(plain_file(_path(scope, relative))) != _identity(before):
        raise ValueError('learning path changed while reading')
    return File(relative, stat.S_IFREG | stat.S_IMODE(before.st_mode), len(data), hashlib.sha256(data).hexdigest()), data


def _read_member(scope, relative, path):
    """Read a listed member without listing its parents again."""
    before = plain_file(path)
    if before.st_size > MAX_BYTES:
        raise ValueError('store size limit')
    descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0))
    with os.fdopen(descriptor, 'rb') as stream:
        if _identity(os.fstat(stream.fileno())) != _identity(before):
            raise ValueError('learning file changed while opening')
        data = stream.read(before.st_size + 1)
        if len(data) != before.st_size or _identity(os.fstat(stream.fileno())) != _identity(before):
            raise ValueError('learning file changed while reading')
    path = contained(scope.home, relative, refuse_links=True)
    if _identity(plain_file(path)) != _identity(before):
        raise ValueError('learning path changed while reading')
    return File(relative, stat.S_IFREG | stat.S_IMODE(before.st_mode), len(data), hashlib.sha256(data).hexdigest()), data


def _coordination(relative):
    relative = relative.casefold()
    return (relative == 'distill/failure_records.lock' or relative.startswith('distill/authority_intent.')
            or any(part.startswith('.authority-undo-') for part in relative.split('/')))


def snapshot(home_scope: HomeScope) -> Manifest:
    """Hash every regular file in the closed learning allowlist, including additions.

    Missing roots mean an empty store. Unsafe membership is contaminated; failed
    reads are unreadable. Neither result grants a writable scope.
    """
    return _scan(home_scope, total_bound=True)


def _scan(home_scope, *, total_bound):
    files, total = [], 0
    try:
        for root in ROOTS:
            pending = [root]
            while pending:
                relative = pending.pop()
                # Coordination and frozen evaluator artifacts are not learning
                # bytes. Pending undo is never a carryable committed snapshot.
                if _frozen(relative):
                    continue
                if _coordination(relative):
                    if relative.casefold() == 'distill/failure_records.lock':
                        continue
                    raise OSError('uncommitted store')
                if len(files) + len(pending) > MAX_FILES:
                    raise ValueError('store file limit')
                _relative(relative)
                path = (_path(home_scope, relative) if relative == root else
                        contained(home_scope.home, relative, refuse_links=True))
                try:
                    info = os.lstat(path)
                except FileNotFoundError:
                    if relative == root:
                        continue
                    raise  # a listed member disappeared, never silently omit it
                if (stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0)
                        & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                    raise ValueError('unsafe learning member')
                if stat.S_ISDIR(info.st_mode):
                    with os.scandir(path) as stream:
                        names = sorted(child.name for child in stream)
                    if len({name.casefold() for name in names}) != len(names):
                        raise ValueError('case aliases in learning store')
                    if len(names) + len(pending) + len(files) > MAX_FILES:
                        raise ValueError('store file limit')
                    pending.extend(relative + '/' + name for name in names)
                else:
                    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                        raise ValueError('unsafe learning member')
                    entry, _ = _read_member(home_scope, relative, path)
                    total += entry.length
                    if total_bound and total > MAX_BYTES:
                        raise ValueError('store size limit')
                    files.append(entry)
        return Manifest(home_scope.scope_id, tuple(sorted(files, key=lambda f: f.path)), 'valid' if files else 'empty')
    except PathRefused as error:
        status = 'contaminated' if error.outside else 'unreadable'
    except OSError:
        status = 'unreadable'
    except ValueError:
        status = 'contaminated'
    return Manifest(home_scope.scope_id, tuple(sorted(files, key=lambda f: f.path)), status)


def chain(previous_after: Manifest | None, before: Manifest) -> Manifest:
    return _chain(previous_after, before, total_bound=True)


def _chain(previous_after, before, *, total_bound):
    if not _fits(before, total_bound=total_bound):
        return replace(before, status=before.status if before.status in ('contaminated', 'unreadable') else 'gap')
    if previous_after is None:
        return before if before.status == 'empty' else replace(before, status='gap')
    if previous_after.scope_id != before.scope_id:
        return replace(before, status='contaminated', previous_after_sha256=previous_after.sha256)
    status = before.status if (_fits(previous_after, total_bound=total_bound)
                               and previous_after.sha256 == before.sha256) else 'gap'
    return replace(before, status=status, previous_after_sha256=previous_after.sha256)


def record(boundary: EventBoundary, manifest: Manifest, moment: str):
    if moment not in ('before', 'after'):
        raise ValueError('invalid manifest moment')
    return boundary.write('memory_manifest', dict(moment=moment, scope_id=manifest.scope_id,
        manifest_sha256=manifest.sha256,
        **({'previous_after_sha256': manifest.previous_after_sha256} if manifest.previous_after_sha256 else {}),
        files=len(manifest.files), bytes=sum(f.length for f in manifest.files), entries=manifest.entries,
        status=manifest.status, writable=manifest.writable))


def _allowed(scope, learning_allowed: Callable[[], bool]):
    # A callable is intentional: every mutation asks the protected check again.
    if (not callable(learning_allowed) or learning_allowed() is not True
            or os.environ.get('G6_LEARNING', '').lower() == 'off'):
        raise ValueError('learning held')
    if scope.home != _home(g6_home()):
        raise ValueError('learning write outside current G6_HOME')


def backup(scope: HomeScope) -> dict:
    before = snapshot(scope)
    if not before.writable:
        raise ValueError('learning manifest is not writable')
    files = []
    for entry in before.files:
        observed, raw = _read(scope, entry.path)
        if entry != observed:
            raise ValueError('store changed during backup')
        files.append(dict(path=entry.path, mode=entry.mode, length=entry.length, sha256=entry.sha256,
                          data=base64.b64encode(raw).decode('ascii')))
    after = snapshot(scope)
    if not after.writable or after.sha256 != before.sha256:
        raise ValueError('store changed during backup')
    return dict(schema='g6_local_learning_backup_v1', scope_id=scope.scope_id,
                manifest_sha256=before.sha256, files=files)


def validate_backup(bundle: dict, scope_id: str) -> tuple[tuple[File, bytes], ...]:
    """Validate all bytes before opening a destination; no paths from events."""
    if (not isinstance(bundle, dict) or set(bundle) != {'schema', 'scope_id', 'manifest_sha256', 'files'}
            or bundle['schema'] != 'g6_local_learning_backup_v1' or bundle['scope_id'] != scope_id
            or not isinstance(bundle['files'], list) or len(bundle['files']) > MAX_FILES):
        raise ValueError('invalid or foreign local backup')
    values, total = [], 0
    for row in bundle['files']:
        if not isinstance(row, dict) or set(row) != {'path', 'mode', 'length', 'sha256', 'data'}:
            raise ValueError('invalid backup file')
        entry = File(row['path'], row['mode'], row['length'], row['sha256'])
        if _coordination(entry.path):
            raise ValueError('backup names a coordination file')
        if not isinstance(row['data'], str) or len(row['data']) > (MAX_BYTES + 2) // 3 * 4:
            raise ValueError('backup byte limit')
        try:
            raw = base64.b64decode(row['data'], validate=True)
        except (ValueError, TypeError) as error:
            raise ValueError('invalid backup encoding') from error
        total += len(raw)
        if len(raw) != entry.length or hashlib.sha256(raw).hexdigest() != entry.sha256 or total > MAX_BYTES:
            raise ValueError('backup bytes differ')
        values.append((entry, raw))
    files = tuple(entry for entry, _ in values)
    manifest = Manifest(scope_id, files, 'valid' if files else 'empty')
    if not manifest.writable or manifest.sha256 != bundle['manifest_sha256']:
        raise ValueError('backup manifest differs')
    return tuple(values)


def restore(scope: HomeScope, bundle: dict, *, boundary: EventBoundary, learning_allowed: Callable[[], bool]):
    """Restore only to an empty home scope, with the existing undo transaction.

    No permission changes or replacement of an existing selection head. A mode
    unavailable under the destination's normal creation policy fails the restore.
    """
    values = validate_backup(bundle, scope.scope_id)
    _allowed(scope, learning_allowed)
    with failure_writer(reading=True):
        pass
    before = chain(None, snapshot(scope))
    if before.status != 'empty' or not before.writable:
        raise ValueError('restore requires an empty learning store')
    if not _stored(record(boundary, before, 'before')):
        raise ValueError('learning event not recorded')
    with failure_writer():
        for entry, raw in values:
            _allowed(scope, learning_allowed)
            path = _path(scope, entry.path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path = _path(scope, entry.path)
            retain_before_write(path)
            with path.open('xb') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            observed, _ = _read(scope, entry.path)
            if observed != entry:
                raise ValueError('restored file mode or bytes differ')
    after = snapshot(scope)
    if not _stored(record(boundary, after, 'after')):
        raise ValueError('restore committed; its after event is not recorded')
    if not after.writable or after.sha256 != bundle['manifest_sha256']:
        raise ValueError('restored store differs from its bundle')
    return after


def _stored(result):
    return getattr(result, 'status', None) in ('written', 'duplicate')


@dataclass(frozen=True)
class RetainedEntry:
    """Trusted inventory from the owning stores, including index/source/export files.

    A shared JSONL is one dependency, not an independently erasable line. Its
    owner must supply every referencing row; this module never guesses ancestry.
    """
    entry_id: str
    files: tuple[str, ...]
    last_executed_at: str
    library: bool = False
    active: bool = False

    def __post_init__(self):
        _hash(self.entry_id)
        for path in self.files:
            _relative(path)
        if len(set(self.files)) != len(self.files):
            raise ValueError('duplicate entry dependencies')


def expired(entries, *, now: datetime) -> tuple[str, ...]:
    if now.tzinfo is None:
        raise ValueError('expiry needs an explicit timezone')
    result = []
    for entry in entries:
        last = datetime.fromisoformat(entry.last_executed_at)
        if last.tzinfo is None or last > now:
            raise ValueError('invalid genuine execution time')
        if not entry.active and now - last >= timedelta(days=365 if entry.library else 180):
            result.append(entry.entry_id)
    return tuple(sorted(result))


def plan_removal(entries, selected) -> tuple[tuple[str, ...], tuple[str, ...]]:
    entries, selected = tuple(entries), set(selected)
    if len({entry.entry_id for entry in entries}) != len(entries) or not selected <= {e.entry_id for e in entries}:
        raise ValueError('incomplete or duplicate deletion inventory')
    references = Counter(path for entry in entries if entry.entry_id not in selected
                         or any(path.startswith('distill/') for path in entry.files) for path in entry.files)
    candidates = {path for entry in entries if entry.entry_id in selected for path in entry.files}
    # Distill chains/objects are immutable together. Keep them explicitly until
    # an owner-supported ledger deletion transaction exists; never corrupt them.
    retained = {path for path in candidates if references[path] or path.startswith('distill/')}
    return tuple(sorted(candidates - retained)), tuple(sorted(retained))


@dataclass(frozen=True)
class Removal:
    removed: tuple[str, ...]
    retained: tuple[str, ...]
    status: str


def remove(scope: HomeScope, entries, selected, *, boundary: EventBoundary,
           learning_allowed: Callable[[], bool], previous_after: Manifest | None = None,
           reason='explicit_delete') -> Removal:
    if reason not in ('expiry', 'explicit_delete', 'store_reset'):
        raise ValueError('invalid removal reason')
    entries = tuple(entries)
    candidates, retained = plan_removal(entries, selected)
    _allowed(scope, learning_allowed)
    with failure_writer(reading=True):
        pass
    before = _chain(previous_after, _scan(scope, total_bound=False), total_bound=False)
    if not _fits(before, total_bound=False):
        raise ValueError('learning manifest is not writable')
    # Validate every dependency, including references from unselected rows.
    known = {file.path: file for file in before.files}
    for entry in entries:
        for path in entry.files:
            if path not in known:
                raise ValueError('deletion dependency absent from manifest')
    if not _stored(record(boundary, before, 'before')):
        raise ValueError('learning event not recorded')
    removed = []
    with failure_writer():
        for relative in candidates:
            _allowed(scope, learning_allowed)
            entry, _ = _read(scope, relative)
            if entry != known[relative]:
                raise ValueError('deletion dependency changed')
            path = _path(scope, relative)
            retain_before_write(path, after=None)
            path.unlink()
            removed.append(relative)
    after = _scan(scope, total_bound=False)
    after_stored = _stored(record(boundary, after, 'after'))
    status = ('error' if not after_stored or not _fits(after, total_bound=False) else
              'partial' if retained else 'complete')
    removed_stored = _stored(boundary.write('memory_removed', dict(scope_id=scope.scope_id, reason=reason,
        removed=len(removed), retained_dependencies=len(retained), manifest_sha256=after.sha256,
        status=status)))
    return Removal(tuple(removed), retained, status if removed_stored else 'error')
