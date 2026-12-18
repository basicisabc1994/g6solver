# SPDX-License-Identifier: Apache-2.0
"""One hash-chained file of the workflow record, opened under the rules ``g6.harness.question_store`` set for its own:
one writer at a time (a sidecar lock), regular files only (never a link or a second name for a file kept elsewhere),
and a chain that does not check out is unreadable, never read as empty.

A chain opened with ``head=True`` also keeps its last entry's hash beside it after every write and checks the chain
against it on every open, so a file cut back to an earlier prefix is unreadable too. Decisions and feedback use that,
because a truncated one would undo a dismissal or a cooldown; a run's chain does not, because a shortened run only
loses observations, which reads as missing coverage.
"""
from __future__ import annotations

import os
import re
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from g6.core import fs_probe as _fs_probe
from g6.core.ledger import ChainLedger as _CoreLedger, LedgerError
from g6.core.fs_probe import exists as named_exists
from g6.core.storage import PathRefused, plain_file
from g6.harness.workflow import policy
from g6.workforce.receipt_store import _locked

CODE = "G6_E_WORKFLOW_RECORD_UNREADABLE"
OFF_CODE = "G6_E_WORKFLOW_RECORD_OFF"
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")
# Preserve the expiry clock through a session publication without changing the two-argument rewrite hook.
_rewrite_mtime: ContextVar[int | None] = ContextVar("workflow_rewrite_mtime", default=None)
# Settlement and positively observed withdrawal chains must never turn a failed read into empty history.
_settling: ContextVar[bool] = ContextVar("workflow_pending_settlement", default=False)
# Positive observations belong to this scan only; a later missing name is a concurrent change.
_settlement_seen: ContextVar[set[Path] | None] = ContextVar("workflow_settlement_seen", default=None)


class RecordOff(Exception):
    """The workflow record is off, so nothing is added to it. The message is ``policy.enabled``'s fixed reason."""

    code = OFF_CODE

    def __init__(self, why: str) -> None:
        self.why = why
        super().__init__(f"[{OFF_CODE}] {why}")


def admit(path: Path) -> None:
    """The record's switch, at the one place a file under ``workflow/<project>/`` is opened for writing: every entry
    of every store, every head, and a run's folder pass here before anything is created on disk. With the record off
    it raises ``RecordOff``. The files the person's own requests write (``policy.WRITTEN_WHEN_OFF``: the inspection
    file and the receipts) are written either way; removing what is held needs no admission."""
    if path.name in policy.WRITTEN_WHEN_OFF:
        return
    on, why = policy.enabled()
    if not on:
        raise RecordOff(why)


class RecordUnreadable(Exception):
    """A part of the workflow record that cannot be read. The message names no path and repeats no stored content."""

    code = CODE

    def __init__(self, why: str) -> None:
        self.why = why
        super().__init__(f"[{CODE}] a part of the workflow record G6 holds for this project cannot be read ({why}); "
                         "the review is not affected. Deleting that part of the record removes it.")


class RecordLockFailed(RecordUnreadable):
    """An opened chain lock timed out; existing readers retain their closed unreadable interface."""


def on_disk(path: Path) -> Path:
    """Keep spelling lookup failures inside the record's unreadable boundary."""
    try:
        return _fs_probe.on_disk(path)
    except OSError:
        raise RecordUnreadable("its on-disk name cannot be read") from None


class _CheckedLedgerPath(type(Path())):
    """Adapt the core loader without editing its certificate-bound implementation."""

    def exists(self) -> bool:
        return named_exists(self)


class _RequiredLedgerPath(_CheckedLedgerPath):
    """A positively observed path: a failed stat must never mean absence."""

    def exists(self) -> bool:
        self.stat()
        return True


class ChainLedger(_CoreLedger):
    """Keep the core loader, but propagate failed name probes throughout its read.

    The property adapts the path after the core constructor normalizes it with Path().
    Its later stat and read still propagate disappearance, closing the check/read race.
    All workflow loads use this constructor; requiring a name changes metadata checks,
    not the number of ledger reads or the constructor seam used to observe them.
    """

    def __init__(self, path: str | Path | None = None, *, expect_head: str | None = None,
                 validate: Callable | None = None, required: bool = False) -> None:
        self._path_type = _RequiredLedgerPath if required else _CheckedLedgerPath
        super().__init__(path, expect_head=expect_head, validate=validate)

    @property
    def _path(self) -> Path | None:
        return self._required_path

    @_path.setter
    def _path(self, path: Path | None) -> None:
        self._required_path = self._path_type(path) if path is not None else None


def plain(path: Path) -> bool:
    """Whether ``path`` holds a plain file; False when nothing is there; ``RecordUnreadable`` for anything else."""
    if not (_present(path) if _settling.get() else _readable_name(path)):
        return False
    try:
        plain_file(path)
    except (PathRefused, OSError):
        raise RecordUnreadable("its place holds something that is not a plain file") from None
    return True


def _readable_name(path: Path) -> bool:
    """Read-side absence only; cleanup keeps raw OSError so it cannot authorize deletion as damage."""
    try:
        return named_exists(path)
    except OSError:
        raise RecordUnreadable("its place cannot be stated") from None


def _present(path: Path) -> bool:
    """Settlement absence needs a readable parent and an unlisted name, never a failed stat."""
    seen = _settlement_seen.get()
    try:
        names = {entry.name for entry in path.parent.iterdir()}
        try:
            os.lstat(path)
        except FileNotFoundError:
            if path.name not in names and (seen is None or path not in seen):
                return False
            raise RecordUnreadable("a listed file can no longer be read") from None
    except OSError:
        raise RecordUnreadable("its place cannot be read") from None
    if seen is not None:
        seen.add(path)
    return True


def write_whole(path: Path, text: str) -> None:
    """``text`` written whole beside ``path``, readable by its owner only, then moved into place; admitted first."""
    admit(path)
    _replace(path, text)


def _replace(path: Path, text: str) -> None:
    writer = _atomic_state_bytes if path.name.endswith(policy.SESSION_STATE) else _replace_bytes
    writer(path, text.encode("utf-8"), mtime=_rewrite_mtime.get())


def _replace_bytes(path: Path, data: bytes, *, preserve_part: bool = False, mtime: int | None = None) -> None:
    """Replace exact bytes; a rollback/scrub can leave an existing unreadable part untouched."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # A stopped preserving write must still be discoverable by session expiry, without touching its peer's part.
    part = path.with_name(uuid.uuid4().hex + uuid.uuid4().hex + policy.SESSION_SUFFIX + policy.PART
                          if preserve_part else path.name + policy.PART)
    descriptor = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if mtime is not None:
            try:
                os.utime(part, ns=(mtime, mtime))
            except OSError:
                pass
        os.replace(part, path)
    finally:
        if preserve_part and named_exists(part):
            part.unlink()


def _sync_directory(folder: Path) -> None:
    """Persist the publication where directory fsync is supported (Windows has no directory fd)."""
    if os.name == "nt":
        return
    import errno

    descriptor = os.open(folder, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        try:
            os.fsync(descriptor)
        except OSError as failure:
            if failure.errno not in (errno.EINVAL, errno.ENOTSUP, errno.EBADF):
                raise
    finally:
        os.close(descriptor)


def _atomic_state_bytes(path: Path, data: bytes, *, mtime: int | None = None) -> None:
    """One publication under the session gate. A stranded temp is never read as committed state."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + policy.PART)
    if plain(part):
        part.unlink()
    try:
        descriptor = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if mtime is not None:
            os.utime(part, ns=(mtime, mtime))
        os.replace(part, path)
        _sync_directory(path.parent)
    finally:
        if named_exists(part):
            part.unlink()


class _Open:
    """A chain held open under its lock."""

    def __init__(self, chain: Chain, ledger: ChainLedger, write: bool) -> None:
        self._chain, self._ledger, self._write = chain, ledger, write

    def entries(self) -> list[dict]:
        try:
            return self._ledger.entries()
        except (RecursionError, MemoryError):
            raise RecordUnreadable("a stored JSON record exceeds decoder limits") from None

    def has(self, kind: str, ident: str) -> bool:
        try:
            return any(entry["kind"] == kind and entry["id"] == ident for entry in self._ledger.entries())
        except (RecursionError, MemoryError):
            raise RecordUnreadable("a stored JSON record exceeds decoder limits") from None

    def append(self, kind: str, ident: str, body: dict) -> bool:
        """One entry, and its head kept; False when this kind and id are already there (a retry). ``LedgerError``
        when the chain's own rules refuse it. Only a chain opened for writing (and so admitted) takes one."""
        if not self._write:
            raise RecordOff("a chain opened to read takes no entry")
        if self.has(kind, ident):
            return False
        try:
            self._ledger.append(kind, ident, body)
        except (RecursionError, MemoryError):
            raise RecordUnreadable("a stored JSON record exceeds decoder limits") from None
        if self._chain.keeps_head:
            try:
                write_whole(self._chain.head, self._ledger.head() + "\n")
            except (RecursionError, MemoryError):
                raise RecordUnreadable("a stored JSON record exceeds decoder limits") from None
        return True


class Chain:
    def __init__(self, path: Path, validate: Callable | None = None, *, head: bool = False) -> None:
        self.path, self.keeps_head, self._validate = path, head, validate
        self.head = path.with_name(path.name.removesuffix(policy.RUN_SUFFIX) + policy.HEAD)

    def exists(self) -> bool:
        present = _present if _settling.get() else _readable_name
        return present(self.path) or self.keeps_head and present(self.head)

    def _kept(self) -> str | None:
        if not self.keeps_head or not plain(self.head):
            return None
        try:
            text = self.head.read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            raise RecordUnreadable("its head cannot be read") from None
        if not _HEX64.match(text):
            raise RecordUnreadable("its head is not the hash of an entry")
        return text

    def _ledger(self) -> tuple[ChainLedger, bool]:
        """The chain, read and checked, and whether its kept head is one entry behind it (a stop between a write and
        its head: the next write puts the head right)."""
        kept = self._kept()
        present = plain(self.path)
        if _settling.get() and not present:
            raise RecordUnreadable("a previously present chain can no longer be read")
        # The kept head commits the staged body before its move. Read-only opens select it without writing.
        part = self.path.with_name(self.path.name + policy.PART)
        if self.keeps_head and kept and present:
            try:
                if plain(part):
                    staged = ChainLedger(part, validate=self._validate, required=True)
                    if staged.head() == kept:
                        return staged, False
            except (RecordUnreadable, LedgerError, OSError, UnicodeError, RecursionError, MemoryError):
                pass  # An uncommitted or invalid stage is not authority for the chain.
        try:
            # A positively observed path must also fail closed inside the core loader's
            # existence check. Its Path.exists() would otherwise swallow a later EACCES.
            ledger = ChainLedger(self.path, validate=self._validate, required=present or _settling.get())
        except (LedgerError, OSError, UnicodeError, RecursionError, MemoryError) as exc:
            if isinstance(exc, (RecursionError, MemoryError)):
                exc = ValueError("a JSON record exceeds decoder limits")
            # the ledger's own words name entries and rules, never a stored value
            raise RecordUnreadable(str(exc)[:300] if isinstance(exc, LedgerError) else "it cannot be opened") from None
        try:
            if self.keeps_head and ledger.head() != (kept or ""):
                entries = ledger.entries()
                before = entries[-2]["entry_sha256"] if len(entries) >= 2 else ""
                if not entries or before != (kept or ""):
                    raise RecordUnreadable("its chain does not end at the head G6 kept after its last write")
                return ledger, True
        except (RecursionError, MemoryError):
            raise RecordUnreadable("a stored JSON record exceeds decoder limits") from None
        return ledger, False

    @contextmanager
    def open(self, *, write: bool = True) -> Iterator[_Open]:
        """The chain under its lock, for a read and a write that must not be separated. Opened for writing it is
        admitted first (``admit``: with the record off, nothing is created); opened to read, it writes nothing."""
        if write:
            admit(self.path)
        acquired = False
        try:
            with _locked(self.path):
                acquired = True
                ledger, behind = self._ledger()
                if write and getattr(ledger, "path", self.path) == self.path.with_name(self.path.name + policy.PART):
                    os.replace(ledger.path, self.path)
                    ledger, behind = self._ledger()
                if behind and write:
                    write_whole(self.head, ledger.head() + "\n")
                yield _Open(self, ledger, write)
        except TimeoutError:
            if not acquired:
                raise RecordLockFailed("its lock could not be acquired") from None
            raise RecordUnreadable("it cannot be opened or written") from None
        except OSError:
            raise RecordUnreadable("it cannot be opened or written") from None
        except (RecursionError, MemoryError):
            raise RecordUnreadable("it cannot be opened or written") from None

    def entries(self) -> list[dict]:
        """Every entry, in order; ``[]`` when nothing is stored (and then nothing is created)."""
        if not self.exists():
            return []
        with self.open(write=False) as held:
            return held.entries()

    def keep(self, kept: Callable[[list[dict]], list[dict]]) -> int:
        """Rewrite the chain with only the entries ``kept`` returns from all of them, in their order: a deletion. It
        adds no entry, so it is not admitted and works with the record off. The kept entries are chained afresh beside
        the file and moved into place with their head; when none is kept, the chain's files are removed. Returns how
        many entries went. Read damage is ``RecordUnreadable``, a busy lock ``RecordLockFailed``, and a failed
        rewrite ``OSError``; neither of the latter two authorises whole-file removal."""
        if not self.exists():
            return 0
        part = self.path.with_name(self.path.name + policy.PART)
        acquired = False
        removed_file = False
        try:
            with _locked(self.path):
                acquired = True
                ledger, _ = self._ledger()
                if getattr(ledger, "path", self.path) == part:
                    os.replace(part, self.path)
                    ledger = self._ledger()[0]
                entries = ledger.entries()
                staying = kept(entries)
                if len(staying) == len(entries):
                    return 0
                if named_exists(part):
                    part.unlink()
                if staying:
                    fresh = ChainLedger(part)          # the entries passed the store's own rules when written
                    for entry in staying:
                        fresh.append(entry["kind"], entry["id"], entry["body"])
                    if self.keeps_head:
                        old_head = self._kept()
                        _replace(self.head, fresh.head() + "\n")
                        try:
                            os.replace(part, self.path)
                        except OSError:
                            if old_head is not None:
                                _replace(self.head, old_head + "\n")
                            else:
                                self.head.unlink()
                            raise
                    else:
                        os.replace(part, self.path)
                else:
                    for path in (self.path, self.head):
                        if named_exists(path):
                            path.unlink()
                            removed_file |= path == self.path
                return len(entries) - len(staying)
        except TimeoutError:
            if not acquired:
                raise RecordLockFailed("its lock could not be acquired") from None
            failure = OSError("record rewrite unfinished")
            failure.removed = int(removed_file)
            raise failure from None
        except (OSError, LedgerError, RecursionError, MemoryError):
            # Only _ledger's RecordUnreadable means read damage. A failed rewrite never authorises removal.
            failure = OSError("record rewrite unfinished")
            failure.removed = int(removed_file)
            raise failure from None

    def append(self, kind: str, ident: str, body: dict) -> bool:
        with self.open() as held:
            return held.append(kind, ident, body)

    def files(self) -> tuple[Path, ...]:
        """The chain's file and its sidecars, for removal."""
        return tuple(self.path.with_name(self.path.name + suffix) for suffix in ("", policy.LOCK, policy.PART)) + (
            self.head, self.head.with_name(self.head.name + policy.PART))
