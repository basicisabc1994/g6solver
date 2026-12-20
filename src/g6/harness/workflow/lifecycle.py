# SPDX-License-Identifier: Apache-2.0
"""Local inspection, correction, expiry and deletion of a project's workflow record (design 17.3).

Everything here is local code: no model, no network. ``export`` writes ``inspection.json`` in the project's folder
for the person to open. ``apply_corrections`` reads ``corrections.json`` from the same folder, which the person
writes; a correction appends an annotation or a supersession and never changes a recorded event. ``delete`` and
``expire`` remove files and leave the policy's minimal receipt. None of them touches a review, a question store, a
loop session or the consent ledger: those are kept, and removed, by their own rules.

Problems found in ``corrections.json`` are reported by line or entry number in fixed words. Its content is never
repeated in a message, a result or an exception.
"""
from __future__ import annotations

from g6.core import fs_probe as _fs_probe

from g6.core.decoder_limits import json_value as _decode_json

import json
import math
import os
import re
import shutil
import stat
from collections.abc import Callable
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path

from g6.core.cloud_consent import sha256
from g6.core.ledger import canonical, digest
from g6.core.storage import plain_file, state_path
from g6.harness.workflow import policy
from g6.harness.workflow._session_locks import held
from g6.harness.workflow._store import (Chain, RecordLockFailed, RecordOff, RecordUnreadable, _replace, admit, plain,
                                       write_whole)
from g6.harness.workflow.record import (ANNOTATION_KINDS, TIME_FORMAT, Event, EventRefused, ProjectRecord, event_id,
                                cleanup_ids, format_time, workflow_source)
from g6.workforce.receipt_store import _locked

INSPECTION_SCHEMA = "workflow.inspection.v1"
CORRECTIONS_SCHEMA = "workflow.corrections.v1"
MAX_CORRECTIONS_BYTES = 1_000_000
MAX_NAME = 80
SCOPES = ("run", "task", "project")
HOW_TO_CORRECT = ("To correct an entry, write corrections.json in this folder (schema workflow.corrections.v1: "
                  '{"schema": ..., "corrections": [{"target": <event_id>, "action": "annotate" or "supersede", '
                  '"note": <at most 200 characters>, "by": <your name>}]}) and ask G6 to apply corrections. '
                  "A correction is added beside the entry; the entry itself is never changed.")
_HEX64, _HEX32 = re.compile(r"[0-9a-f]{64}\Z"), re.compile(r"[0-9a-f]{32}\Z")


def _now(now: datetime | None) -> datetime:
    return (now or datetime.now(UTC)).astimezone(UTC)


def _stamp(moment: datetime) -> str:
    return format_time(moment)


def _age_days(at: str, now: datetime) -> float:
    return (now - datetime.strptime(at, TIME_FORMAT).replace(tzinfo=UTC)).total_seconds() / 86400


# -- receipts ---------------------------------------------------------------------------------------------------
def _receipt_path(record: ProjectRecord) -> Path:
    return record.root / policy.RECEIPTS


def _receipt_lock_unopenable(record: ProjectRecord) -> bool:
    """Only a known non-regular lock path permits inspection without the receipt lock."""
    path = record.root / (policy.RECEIPTS + policy.LOCK)
    try:
        return not stat.S_ISREG(path.lstat().st_mode)
    except FileNotFoundError:
        return False


def receipts(project: str) -> tuple[dict, ...]:
    """The deletion and expiry receipts kept for ``project``, oldest first."""
    path = _receipt_path(ProjectRecord(project))
    if not plain(path):
        return ()
    try:
        rows = [_decode_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, ValueError, RecursionError, MemoryError):
        raise RecordUnreadable("its receipts cannot be read") from None
    if not all(isinstance(row, dict) and tuple(row) == policy.RECEIPT_FIELDS
               and type(row["removed"]) is int for row in rows):
        raise RecordUnreadable("its receipts hold something that is not a receipt")
    return tuple(row for row in rows if policy.retained(row.get("at"), "receipts"))


def _write_receipts(record: ProjectRecord, rows: list[dict]) -> None:
    path = _receipt_path(record)
    try:
        if _through_link(path, record.root.parent):
            raise _ReceiptRefused(0)
        # Observation may read hard links for their ages; it never admits either
        # the destination or the O_TRUNC temporary name for writing.
        plain(path)
        plain(path.with_name(path.name + policy.PART))
    except (OSError, RecordUnreadable):
        raise _ReceiptRefused(0) from None
    write_whole(path, "".join(json.dumps(row) + "\n" for row in rows))


def _receipt_lines(record: ProjectRecord, *, observe_only: bool = False) -> tuple[list[dict], bool]:
    """Lenient read; expiry may observe a regular hard-linked file, but never authorise a write to it."""
    try:
        path = _receipt_path(record)
        if observe_only:
            if _through_link(path, record.root.parent):
                raise _RemovalFailed(0)
            info = _fs_probe.named(path)
            if info is None:
                return [], False
            if (not stat.S_ISREG(info.st_mode)
                    or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise _RemovalFailed(0)
        elif not plain(path):
            return [], False
        lines = path.read_bytes().split(b"\n")
    except OSError:
        raise _ReceiptRefused(0) from None
    except RecordUnreadable:
        raise _ReceiptRefused(0) from None
    rows, dropped = [], False
    for line in lines:
        if not line.strip():
            continue
        try:
            row = _decode_json(line.decode("utf-8"))
            if not (isinstance(row, dict) and tuple(row) == policy.RECEIPT_FIELDS
                    and type(row["removed"]) is int):
                raise ValueError
            _age_days(row["at"], _now(None))
        except (ValueError, TypeError, RecursionError, MemoryError):
            dropped = True
            continue
        rows.append(row)
    return rows, dropped


def _receipt_id(scope: str, ident: str) -> str:
    """A scope's receipt identity survives removal of its on-disk name."""
    return sha256(ident.casefold() if scope in ("run", "task") and ident.isascii() else ident)


def _unfinished(record: ProjectRecord, scope: str, ident: str) -> bool:
    return any((row["scope"], row["scope_id_sha256"], row["reason"]) ==
               (scope, _receipt_id(scope, ident), "deletion_unfinished") for row in _receipt_lines(record)[0])


def _receipt(record: ProjectRecord, scope: str, ident: str, removed: int, now: datetime, reason: str) -> dict:
    """One receipt with the policy's fields and nothing else: the scope's id is kept as a digest only."""
    row = dict(zip(policy.RECEIPT_FIELDS, (policy.POLICY_VERSION, scope, _receipt_id(scope, ident), removed, _stamp(now), reason),
                   strict=True))
    kept = _receipt_lines(record)[0]
    if reason in ("deletion_unfinished", "deletion_requested"):
        prior = [r for r in kept if (r["scope"], r["scope_id_sha256"], r["reason"]) ==
                 (scope, row["scope_id_sha256"], "deletion_unfinished")]
        row["removed"] += sum(r["removed"] for r in prior)
        kept = [r for r in kept if r not in prior]
    _write_receipts(record, [*kept, row])
    return row


# -- removal ----------------------------------------------------------------------------------------------------
class _RemovalFailed(OSError):
    """Progress made before an interrupted removal; no stored content or path in the exception."""

    def __init__(self, removed: int, *, unreadable_scan: bool = False):
        self.removed = removed
        self.unreadable_scan = unreadable_scan
        super().__init__("removal unfinished")


class _ReceiptRefused(_RemovalFailed):
    """A receipt name or read was refused before its bytes could be changed."""


class _SessionInventoryUnreadable(RecordUnreadable):
    """A failed session listing, distinct from an in-use file."""


def _session_on_disk(path: Path) -> Path:
    try:
        return _fs_probe.on_disk(path)
    except OSError:
        raise _SessionInventoryUnreadable("the sessions inventory cannot be read") from None


def _remove(paths) -> int:
    """Remove files (and folders, whole); the number of record files removed, sidecars not counted."""
    removed = 0
    try:
        for path in paths:
            if not _fs_probe.exists(path):
                continue
            counted = not os.path.normcase(path.name).endswith(policy.SIDECARS)
            info = path.lstat()
            linked = stat.S_ISLNK(info.st_mode) or bool(
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            if stat.S_ISDIR(info.st_mode) and not linked:
                removed += _remove(list(path.iterdir()))
                path.rmdir()
            else:
                if linked and stat.S_ISDIR(info.st_mode):
                    path.rmdir()  # Windows directory reparse points are unlinked with rmdir.
                else:
                    path.unlink()
                removed += counted
    except OSError as bad:
        raise _RemovalFailed(removed + getattr(bad, "removed", 0)) from None
    return removed


def _through_link(path: Path, root: Path) -> bool:
    """Check ancestors from root outward, before even lstat can cross a link."""
    names = []
    while str(path) != str(root):
        names.append(path)
        parent = path.parent
        if str(parent) == str(path):
            raise _RemovalFailed(0)
        path = parent
    for candidate in reversed(names):
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return True
    return False


def _safe_tasks(record: ProjectRecord) -> tuple[str, ...]:
    folder = record.root / "tasks"
    if _through_link(folder, record.root):
        return ()
    return tuple(task for task in record.tasks() if not _through_link(folder / task, record.root))


def _prune(record: ProjectRecord) -> None:
    """Remove task folders that hold no record any more (only locks, or nothing)."""
    for task in _safe_tasks(record):
        folder = record.root / "tasks" / task
        def held(path: Path) -> bool:
            info = path.lstat()
            if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                return not path.name.endswith(policy.SIDECARS)
            if stat.S_ISDIR(info.st_mode):
                return any(held(child) for child in path.iterdir())
            return not path.name.endswith(policy.SIDECARS)
        if not held(folder):
            _remove([folder])


def _drop_export(record: ProjectRecord, now: datetime | None = None, *, written_before: datetime | None = None,
                 scope: str = "", ident: str = "") -> int:
    """Remove ``inspection.json``: always when ``now`` is None (what it showed has changed), else only when it is
    past its period or G6 cannot tell when it was written. A line-only retry keeps a newer export only when it does
    not list the task or run being deleted."""
    path = record.root / policy.INSPECTION
    readable = record.root / policy.RECORD_MD
    if written_before is not None and not _through_link(path, record.root):
        try:
            body = _decode_json(path.read_text(encoding="utf-8"))
            unnamed = (scope == "task" and all(os.path.normcase(task["task"]) != os.path.normcase(ident)
                                               for task in body["tasks"]) or
                       scope == "run" and all(os.path.normcase(run["run"]) != os.path.normcase(ident)
                                              for task in body["tasks"] for run in task["runs"]))
            if unnamed and _age_days(body["written_at"], written_before) < 0:
                return 0
        except (OSError, ValueError, KeyError, TypeError, RecursionError, MemoryError):
            pass
    _remove([p.with_name(p.name + policy.PART) for p in (path, readable)])
    try:
        present = _fs_probe.exists(path)
    except OSError:
        raise RecordUnreadable("inspection metadata cannot be read") from None
    if not present:
        return _remove([readable])
    if now is not None and not _through_link(path, record.root):
        try:
            written = _decode_json(path.read_text(encoding="utf-8"))["written_at"]
            if _age_days(written, now) <= policy.RETENTION_DAYS["exports"]:
                return 0
        except (OSError, ValueError, KeyError, TypeError, RecursionError, MemoryError):
            pass
    return _remove([path, readable])


def _run_files(record: ProjectRecord, task: str, run: str) -> tuple[Path, ...]:
    return tuple(_fs_probe.on_disk(path) for path in record.run_chain(task, run).files())


def _decision_chains(record: ProjectRecord) -> list[Chain]:
    from g6.harness.workflow.decisions import Decisions

    store = Decisions(record.project)
    return [store._chain("", "project"), *(store._chain(task, "task") for task in _safe_tasks(record))]


def _feedback_chains(record: ProjectRecord) -> list[Chain]:
    from g6.harness.workflow.feedback import FeedbackStore

    return [FeedbackStore(record.project)._chain]


#: Each file whose entries name the run or task they are about (``policy.DELETION`` "entries"): the scopes its entries
#: can be bound to, and where its chains are.
BINDINGS: dict[str, tuple[tuple[str, ...], Callable[[ProjectRecord], list[Chain]]]] = {
    policy.ANNOTATIONS: (("run", "task"), lambda record: [record.annotation_chain(t) for t in _safe_tasks(record)]),
    policy.DECISIONS: (("task",), _decision_chains),
    policy.FEEDBACK: (("task",), _feedback_chains),
}
assert set(BINDINGS) == {name for name, rule in policy.DELETION.items() if rule == "entries"}


def _unbound(scope: str, ident: str) -> Callable[[list[dict]], list[dict]]:
    """The entries not bound to that run or task: an entry is bound when its body names it, or when it closes an
    entry that is (a feedback invitation's close goes with the invitation)."""
    def kept(entries: list[dict]) -> list[dict]:
        gone = {e["id"] for e in entries if isinstance(e["body"], dict)
                and isinstance(e["body"].get(scope), str)
                and os.path.normcase(e["body"][scope]) == os.path.normcase(ident)}
        gone |= {e["id"] for e in entries if isinstance(e["body"], dict) and e["body"].get("invitation") in gone}
        return [e for e in entries if e["id"] not in gone]
    return kept


def _strip(scope: str, ident: str, chains: list[tuple[str, Chain]]) -> tuple[int, int, list[str]]:
    """Remove the entries bound to the run or task from each chain: (entries removed, files removed, the names of the
    files that could not be read and so were removed whole, since what they hold cannot be told apart)."""
    entries = files = 0
    unreadable: list[str] = []
    for name, chain in chains:
        try:
            gone = chain.keep(_unbound(scope, ident))
            if _fs_probe.exists(chain.path):
                entries += gone
            else:
                files += bool(gone)  # A whole file counts once; only entries removed from a kept file count.
        except RecordLockFailed:
            raise _RemovalFailed(entries + files) from None
        except RecordUnreadable:
            try:
                files += _remove(chain.files())
            except OSError as bad:
                raise _RemovalFailed(entries + files + getattr(bad, "removed", 0)) from None
            unreadable.append(name)
        except OSError as bad:
            raise _RemovalFailed(entries + files + getattr(bad, "removed", 0)) from None
    return entries, files, sorted(set(unreadable))


def _bound_chains(record: ProjectRecord, scope: str, targets: list[Path]) -> list[tuple[str, Chain]]:
    """Every chain of an "entries" file that can hold entries bound to this scope, outside what goes whole."""
    def inside(path: Path) -> bool:
        return any(path == t or t in path.parents for t in targets)
    return [(name, chain) for name, (scopes, chains) in BINDINGS.items() if scope in scopes
            for chain in chains(record) if not inside(chain.path)
            and not _through_link(chain.path.parent, record.root) and chain.exists()]


def _holds(chains: list[tuple[str, Chain]], scope: str, ident: str) -> bool:
    busy = False
    for _name, chain in chains:
        try:
            entries = chain.entries()
        except RecordLockFailed:
            busy = True
            continue
        except RecordUnreadable:
            continue
        if len(_unbound(scope, ident)(entries)) != len(entries):
            return True
    if busy:
        raise RecordLockFailed("its lock could not be acquired")
    return False


def _kept(scope: str) -> list[str]:
    """What a deletion of this scope keeps by design, from the policy's table."""
    return [name for name, rule in policy.DELETION.items() if rule == "kept" or rule == "person" and scope != "project"]


def _typed_session(event: Event) -> str:
    """Use the writer's registered, valid version-1 boundary for both snapshot additions and removals."""
    from g6.harness.workflow.typed_schema import REGISTRY, validate

    return event.data["session_id"] if event.kind in REGISTRY and not validate(event.kind, event.data) else ""


class _SessionTimes(dict):
    """One event scan supplies both lifetime times and replacement tasks."""

    def __init__(self):
        super().__init__()
        self.tasks: dict[str, set[str]] = {}
        self.complete = True


def _session_times(record: ProjectRecord, *, unreadable_runs: set[str] | None = None) -> dict[str, list[str]]:
    """Only retained record facts bind a session to a task; no artifact is opened."""
    times = _SessionTimes()
    times.complete = not unreadable_runs
    if hasattr(record, "root"):
        folder = record.root / "tasks"
        if _through_link(folder, record.root):
            raise RecordUnreadable("a linked record folder cannot be scanned")
        for task in record.tasks():
            if _through_link(folder / task / "runs", record.root):
                raise RecordUnreadable("a linked record folder cannot be scanned")
    events = (event for task in record.tasks() if task.casefold() not in unreadable_runs
              for event in record.events(task=task)) if unreadable_runs else record.events()
    for event in events:
        session = _typed_session(event)
        if session:
            times.setdefault(os.path.normcase(session), []).append(event.at)
            times.tasks.setdefault(os.path.normcase(session), set()).add(event.task)
    return times


def _session_inventory(record: ProjectRecord) -> list[tuple[str, Path]]:
    """List session names without choosing a representative or consuming a cleanup pass."""
    folder = record.root / policy.SESSIONS
    # glob suppresses listing failures on Python 3.12. Unknown inventory must reach
    # deletion's incomplete boundary, and expiry's best-effort warning boundary.
    try:
        if _through_link(folder, record.root) or not _fs_probe.is_dir(folder):
            return []
        paths = [path for path in folder.iterdir()
                 if os.path.normcase(path.name).endswith((policy.SESSION_SUFFIX, policy.SESSION_SUFFIX + policy.PART))]
    except OSError:
        raise _SessionInventoryUnreadable("the sessions inventory cannot be read") from None
    found = []
    for path in paths:
        name = path.name[:-len(policy.PART)] if os.path.normcase(path.name).endswith(policy.PART) else path.name
        suffix = (policy.SESSION_STATE if os.path.normcase(name).endswith(policy.SESSION_STATE) else
                  policy.SESSION_ACCOUNTING if os.path.normcase(name).endswith(policy.SESSION_ACCOUNTING)
                  else policy.SESSION_SUFFIX)
        session = name[:-len(suffix)]
        if _HEX64.fullmatch(os.path.normcase(session)):
            found.append((session, path))
    return found


def _session_paths(record: ProjectRecord) -> list[tuple[str, Path]]:
    """One representative: published state, legacy index, usage, then an unpublished temp."""
    def rank(item):
        name = os.path.normcase(item[1].name)
        return (name.endswith(policy.PART), 0 if name.endswith(policy.SESSION_STATE) else
                2 if name.endswith(policy.SESSION_ACCOUNTING) else 1, name)
    found = {}
    for session, path in sorted(_session_inventory(record), key=rank):
        found.setdefault(os.path.normcase(session), (session, path))
    return sorted(found.values())


def _check_session_names(record: ProjectRecord) -> None:
    """Unknown metadata cannot authorise any removal, including removal of the session's run."""
    folder = record.root / policy.SESSIONS
    for _, path in _session_inventory(record):
        try:
            if not _fs_probe.exists(folder / path.name):
                raise RecordUnreadable("a listed session name can no longer be stated")
        except OSError:
            raise RecordUnreadable("a session name cannot be stated") from None


def _session_files(index: Path, session: str) -> list[Path]:
    from g6.harness.workflow.session_store import legacy_paths

    # Remove obsolete representations first. If a Windows reader blocks them, keep the authority;
    # deleting it first could make a leftover legacy pair look like a session from before migration.
    return [candidate for path in (*legacy_paths(index, session), index)
            for candidate in (path, _fs_probe.on_disk(path.with_name(path.name + policy.PART)))]


def _change_session_files(paths: list[Path], replacements: list[tuple[Path, str]] | None = None,
                          *, preserve_time: bool = True) -> int:
    """Removal never restores bytes. Each retained session is scrubbed with one atomic publication."""
    from g6.harness.workflow._store import _replace, _rewrite_mtime
    from g6.harness.workflow.session_store import _discard_legacy, session_mtime

    if replacements is None:
        return _remove(paths)
    removed = 0
    try:
        for path, text in replacements:
            mtime = session_mtime(path) if preserve_time else None
            token = _rewrite_mtime.set(mtime)
            try:
                _replace(path, text)
            finally:
                _rewrite_mtime.reset(token)
            session = path.name[:-len(policy.SESSION_STATE)]
            removed += _discard_legacy(path, session, strict=True)
        return removed + _remove([path for path in paths if os.path.normcase(path.name).endswith(policy.PART)])
    except OSError as failure:
        failure.removed = removed + getattr(failure, "removed", 0)
        raise


def _read_session_files(record: ProjectRecord, session: str, index: Path) -> list[tuple[Path, dict]]:
    """Read each committed file and part independently; damage neither binds nor authorises a scrub."""
    from g6.harness.workflow.session_store import _read_state, _load_accounting, _load_session

    readable = []
    try:
        if plain(index):
            readable.append((index, _read_state(index, session)))
    except (OSError, RecordUnreadable, ValueError, TypeError, RecursionError, MemoryError):
        return []  # Damage to the authority cannot make obsolete legacy bytes authoritative.
    for suffix, loader in ((policy.SESSION_SUFFIX, _load_session), (policy.SESSION_ACCOUNTING, _load_accounting)):
        for part in (False, True):
            path = _session_on_disk(index.with_name(session + suffix + (policy.PART if part else "")))
            try:
                if not plain(path):
                    continue
                body = (loader(record, session, "0" * 64, part=part) if suffix == policy.SESSION_SUFFIX
                        else loader(record, session, part=part))
                # Obsolete legacy files authorise cleanup only; never merge them into published state.
                readable.append((path, body))
            except (OSError, RecordUnreadable, ValueError, TypeError, RecursionError, MemoryError):
                continue
    return readable


def _names_scope(body: dict, scope: str, ident: str) -> bool:
    if scope == "task" and os.path.normcase(ident) in ("0" * 64, "f" * 64):
        return False  # Required current-task placeholders never establish a binding.
    if "index" in body:
        return _names_scope(body["index"], scope, ident) or _names_scope(body["accounting"], scope, ident)
    return (scope == "task" and os.path.normcase(body.get("current_task", "")) == os.path.normcase(ident) or any(
        os.path.normcase(pair[0]) == os.path.normcase(ident) if scope == "task" else pair[1] == int(ident, 16)
        for pair in body.get("runs", [])))


def _session_holds(record: ProjectRecord, scope: str, ident: str) -> bool:
    """Only readable session files naming the scope admit a session-only retry."""
    for session, path in _session_paths(record):
        index = _fs_probe.on_disk(path.with_name(session + policy.SESSION_STATE))
        try:
            gate = _fs_probe.on_disk(path.with_name(session + policy.SESSION_WRITER))
            with _locked(gate), held(gate), _locked(index), held(index):
                if any(_names_scope(body, scope, ident) for _, body in _read_session_files(record, session, index)):
                    return True
        except OSError:
            # A busy gate is not file damage. A read-only observation can admit an unfinished request;
            # every change still requires the writer gate and index lock, followed by a fresh read.
            if any(_names_scope(body, scope, ident) for _, body in _read_session_files(record, session, index)):
                return True
        except _SessionInventoryUnreadable:
            raise
        except (RecordUnreadable, ValueError, TypeError, RecursionError, MemoryError):
            continue  # An unknown session cannot bind an unrelated deletion.
    return False


def _check_session_deletion(record: ProjectRecord, scope: str, ident: str, *, sessions: list) -> None:
    """Check damage using this deletion pass's listing, without consuming another pass.

    Ledger events cannot exclude an accepted current-task binding with no event yet. No damaged
    bytes, unrelated event or obsolete legacy copy can prove that this scope owns no session file.
    Scope files may already be gone; completion still requires checked session cleanup.
    """
    from g6.harness.workflow.session_store import _read_state

    if scope == "project":
        return  # Whole-project removal needs no session decoding.
    for session, path in sessions:
        index = _fs_probe.on_disk(path.with_name(session + policy.SESSION_STATE))
        try:
            if _read_state(index, session, preserve_io_errors=True) is None and path == index:
                raise RecordUnreadable("a listed session state can no longer be read")
            continue
        except (OSError, RecordUnreadable, ValueError, TypeError, RecursionError, MemoryError):
            pass
        # Recheck damage under the gate. A busy but readable unrelated session is not a blocker.
        gate = _fs_probe.on_disk(path.with_name(session + policy.SESSION_WRITER))
        with _locked(gate), held(gate), _locked(index), held(index):
            try:
                if _read_state(index, session, preserve_io_errors=True) is None and path == index:
                    raise RecordUnreadable("a listed session state can no longer be read")
                continue
            except OSError:
                raise _RemovalFailed(0) from None
            except (RecordUnreadable, ValueError, TypeError, RecursionError, MemoryError):
                raise RecordUnreadable("the session state cannot be read") from None


def _delete_sessions(record: ProjectRecord, scope: str, ident: str, *, unreadable_runs: set[str] | None = None) -> int:
    """Scrub readable scope references, one session at a time, until an empty pass (at most three passes)."""
    removed = 0
    scanned = False
    retained = None
    try:
        for _ in range(3):
            affected = failed = unreadable_scan = False
            try:
                sessions = _session_paths(record)
                _check_session_deletion(record, scope, ident, sessions=sessions)
            except RecordUnreadable as bad:
                bad.removed = removed
                raise
            except OSError:
                raise _RemovalFailed(removed) from None
            for session, path in sessions:
                named = False
                try:
                    index = _session_on_disk(path.with_name(session + policy.SESSION_STATE))
                    paths = _session_files(index, session)
                except OSError:
                    raise _SessionInventoryUnreadable("the sessions inventory cannot be read") from None
                acquired = False
                try:
                    gate = _session_on_disk(path.with_name(session + policy.SESSION_WRITER))
                    with _locked(gate), held(gate), _locked(index), held(index):
                        acquired = True
                        if scope == "project":
                            if any(_fs_probe.exists(p) for p in paths):
                                affected = named = True
                                removed += _remove(paths)
                            continue
                        # Recheck after scope removal too: damage between the preflight and this gate
                        # must leave an unfinished receipt, never a false successful deletion.
                        if path == index or _fs_probe.exists(index):
                            from g6.harness.workflow.session_store import _read_state

                            named = True
                            if _read_state(index, session) is None:
                                raise RecordUnreadable("a listed session state can no longer be read")
                            named = False
                        readable = _read_session_files(record, session, index)
                        if not any(_names_scope(body, scope, ident) for _, body in readable):
                            continue
                        affected = named = True
                        authority = [(p, body) for p, body in readable if "index" in body]
                        committed = authority or [(p, body) for p, body in readable
                                                  if not os.path.normcase(p.name).endswith(policy.PART)]
                        parts = [p for p, body in readable if os.path.normcase(p.name).endswith(policy.PART)
                                 and _names_scope(body, scope, ident)]
                        if committed and not any(_names_scope(body, scope, ident) for _, body in committed):
                            if authority and any(not os.path.normcase(p.name).endswith(policy.PART) and "index" not in body
                                                 and _names_scope(body, scope, ident) for p, body in readable):
                                from g6.harness.workflow.session_store import _discard_legacy

                                removed += _discard_legacy(index, session, strict=True)
                            removed += _remove(parts)
                            continue
                        if authority:
                            from g6.harness.workflow.session_store import _discard_legacy

                            # Already-published state remains the retry target if an obsolete peer is busy.
                            removed += _discard_legacy(index, session, strict=True)
                        # Unreadable/unrelated legacy parts are not deletion authority and remain untouched.
                        paths = [p for p in paths if not os.path.normcase(p.name).endswith(policy.PART)
                                 or os.path.normcase(p.name) == os.path.normcase(index.name + policy.PART)
                                 or any(os.path.normcase(str(p)) == os.path.normcase(str(part)) for part in parts)]
                        staying = sorted({tuple(pair) for _, body in (authority or readable)
                                          for pair in body.get("accounting", body).get("runs", [])
                                          if not (os.path.normcase(pair[0]) == os.path.normcase(ident)
                                                  if scope == "task" else pair[1] == int(ident, 16))})
                        tasks = sorted({pair[0] for pair in staying})
                        # Only a session with no remaining task needs the project-wide retained-event scan.
                        if not tasks:
                            if not scanned:
                                scanned = True
                                try:
                                    retained = (_session_times(record, unreadable_runs=unreadable_runs)
                                                if unreadable_runs else _session_times(record))
                                except (RecordUnreadable, EventRefused, OSError):
                                    retained = None
                            if retained is None:
                                failed = unreadable_scan = True
                                continue
                            tasks = sorted(getattr(retained, "tasks", {}).get(os.path.normcase(session), set()))
                            if scope == "task":
                                tasks = [task for task in tasks if os.path.normcase(task) != os.path.normcase(ident)]
                        if not tasks and (retained is None or (getattr(retained, "complete", True)
                                                              and os.path.normcase(session) not in retained)):
                            removed += _change_session_files(paths)
                            continue
                        from g6.harness.workflow.session_store import STATE_SCHEMA, load_pair

                        state, usage = load_pair(record, session, "0" * 64, cleanup=False)
                        runs = [pair for pair in usage["runs"] if not (
                            os.path.normcase(pair[0]) == os.path.normcase(ident)
                            if scope == "task" else pair[1] == int(ident, 16))]
                        if scope == "task" and os.path.normcase(state["current_task"]) == os.path.normcase(ident):
                            if not tasks:
                                if getattr(retained, "complete", True):
                                    raise _RemovalFailed(0)
                                # Keep an unproven-unbound session, without retaining the deleted task binding.
                                # The index requires a hex task even when there is no known replacement task.
                                tasks = ["0" * 64 if ident.casefold() != "0" * 64 else "f" * 64]
                            state = {**state, "current_task": tasks[0]}
                        document = dict(schema=STATE_SCHEMA, version=1, index=state,
                                        accounting={**usage, "runs": runs})
                        # Publication replaces the entire state, then obsolete legacy peers are removed last.
                        removed += _change_session_files(paths, [(index, canonical(document) + "\n")])

                except _SessionInventoryUnreadable:
                    raise
                except (OSError, RecordUnreadable, ValueError, TypeError) as bad:
                    removed += getattr(bad, "removed", 0)
                    if scope == "project" and not acquired and isinstance(bad, OSError) and not isinstance(bad, TimeoutError):
                        # An unopenable lock cannot be held by a writer. Remove damage without reading it.
                        try:
                            affected = True
                            removed += _remove(paths)
                            continue
                        except OSError as failure:
                            removed += getattr(failure, "removed", 0)
                    if named or scope == "project" or any(
                            _names_scope(body, scope, ident) for _, body in _read_session_files(record, session, index)):
                        failed = True
            if failed:
                raise _RemovalFailed(removed, unreadable_scan=unreadable_scan)
            if not affected:
                return removed
        raise _RemovalFailed(removed)
    except (OSError, RecordUnreadable) as bad:
        bad.removed = max(removed, getattr(bad, "removed", 0))
        raise


def _expire_sessions(record: ProjectRecord, moment: datetime, before: dict[str, list[str]] | None,
                     snapshot: tuple[dict[str, list[str]] | None, datetime]) -> int:
    """Remove whole expired pairs from the scan and representative mtime; no accounting or part needs parsing."""
    retained, snapshot_at = snapshot
    if retained is None:
        return 0
    removed = 0
    for session, path in _session_paths(record):
        try:
            index = _fs_probe.on_disk(path.with_name(session + policy.SESSION_STATE))
            gate = _fs_probe.on_disk(path.with_name(session + policy.SESSION_WRITER))
            with _locked(gate), held(gate), _locked(index), held(index):
                index_time = datetime.fromtimestamp(path.stat().st_mtime, UTC)
                if index_time >= snapshot_at or os.path.normcase(session) in retained:
                    continue
                if (moment - index_time).total_seconds() < policy.RETENTION_DAYS["sessions"] * 86400:
                    continue
                times = (before or {}).get(os.path.normcase(session), [])
                newest = (max(datetime.strptime(at, TIME_FORMAT).replace(tzinfo=UTC) for at in times)
                          if times else index_time)
                if (moment - newest).total_seconds() > policy.RETENTION_DAYS["sessions"] * 86400:
                    removed += _change_session_files(_session_files(index, session))
        except (OSError, RecordUnreadable, ValueError, TypeError) as failure:
            removed += getattr(failure, "removed", 0)
            continue
    return removed


# -- locators: the improvement store's record bindings, in a folder every project shares (policy "locators") ------
def _locator_pattern(template: str) -> re.Pattern:
    head, _, rest = template.partition("<")
    return re.compile(re.escape(head) + "[0-9a-f]{64}" + re.escape(rest.partition(">")[2]) + r"\Z")


_LOCATOR_KINDS = ((_locator_pattern(policy.RECEIPT_LOCATOR), "receipt"),
                  (_locator_pattern(policy.SESSION_LOCATOR), "session"))
MAX_LOCATOR_BYTES = 64 * 1024 * 1024        # read whole to look for this project's id
_DECODED_LOCATOR_BYTES = 4 * 1024 * 1024    # decoded only up to the session reader's bound


class _LocatorUnreadable(RecordUnreadable):
    """A locator, or the folder every project's locators share, cannot be read; nothing in it was changed."""


def _locators() -> list[tuple[Path, str]]:
    """Each locator in the shared folder and each ``.part`` beside one, with its kind; empty only when the folder is
    explicitly absent. A name that follows neither template is not G6's and is left alone."""
    try:
        folder = state_path(*policy.LOCATOR_FOLDER)
        info = _fs_probe.named(folder)
        if info is None:
            return []
        if (not stat.S_ISDIR(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise _LocatorUnreadable("the locator folder is not a folder")
        names = sorted(folder.iterdir())
    except (OSError, ValueError):
        raise _LocatorUnreadable("the locator folder cannot be read") from None
    found = []
    for path in names:
        base = path.name.removesuffix(policy.PART)
        kind = next((kind for pattern, kind in _LOCATOR_KINDS if pattern.match(base)), "")
        if kind:
            found.append((path, kind))
    return found


def _read_locator(path: Path, project: str, *, part: bool) -> tuple[dict, os.stat_result] | None:
    """(the file's bindings by project id, its status), or None when the name is gone. Bytes that do not parse hold
    nobody's binding unless they hold this project's id: then the locator is unreadable, and a ``.part`` (never what
    a reader uses) reads as one unknown binding of this project, ``{project: None}``."""
    try:
        if _fs_probe.named(path) is None:
            return None
        info = plain_file(path)
        if info.st_size > MAX_LOCATOR_BYTES:
            raise _LocatorUnreadable("a locator is too large to read")
        content = path.read_bytes()
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        raise _LocatorUnreadable("a locator cannot be read") from None
    try:
        if len(content) > _DECODED_LOCATOR_BYTES:
            raise ValueError("a locator past the decoded bound")
        stored = _decode_json(content)
        # Read the legacy single-project form as the writer does.
        bindings = stored["projects"] if "projects" in stored else {stored["project"]: stored}
        if not isinstance(bindings, dict) or not all(
                isinstance(key, str) and isinstance(binding, dict) and binding.get("project") == key
                for key, binding in bindings.items()):
            raise ValueError("a locator out of its shape")
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, MemoryError):
        if project.encode("ascii") not in content:
            return {}, info
        if not part:
            raise _LocatorUnreadable("a locator naming this project cannot be parsed") from None
        return {project: None}, info
    return bindings, info


def _hint_run(record: ProjectRecord, binding: dict | None) -> Path | None:
    """The run file a session hint names, while it is there. The hint's writers hold that run's lock while they
    read, refresh or write the hint and append, so expiry removes the hint under the same lock."""
    try:
        path = record.run_chain(binding["task"], binding["run"]).path
    except (KeyError, TypeError, EventRefused, RecordUnreadable):
        return None
    return path if _fs_probe.exists(path) else None


def _drop_part(path: Path) -> None:
    """Remove the ``.part`` beside a locator removed whole; a part that is not a plain file is left as it is."""
    part = path.with_name(path.name + policy.PART)
    if _fs_probe.named(part) is None:
        return
    try:
        plain_file(part)
    except ValueError:
        return
    try:
        part.unlink()
    except FileNotFoundError:
        pass


def _change_locator(record: ProjectRecord, path: Path, kind: str,
                    drop: Callable[[dict | None, os.stat_result], bool], *, dry: bool = False,
                    run_lock: bool = False) -> int:
    """Remove this project's binding from one locator when ``drop`` says so: 1 when a binding or a whole locator went
    (or would go, ``dry``), else 0. A receipt locator is read and changed under the lock its writers take; the other
    projects' bindings are written back as they were, and one written before v7 is dated with the file's previous time, so
    this write does not lengthen its life. A session hint names one project's run and goes whole, under that run's
    lock when ``run_lock``. A ``.part`` goes whole and, as a sidecar, is not counted."""
    project = record.project
    base = path.with_name(path.name.removesuffix(policy.PART))
    part = base != path
    with _locked(base) if kind == "receipt" else nullcontext():
        read = _read_locator(path, project, part=part)
        if read is None:
            return 0
        bindings, info = read
        if project not in bindings or not drop(bindings[project], info):
            return 0
        if dry:
            return 1
        if run_lock and kind == "session" and not part:
            run = _hint_run(record, bindings[project])
            if run is not None:
                with _locked(run):
                    return _change_locator(record, path, kind, drop)
        if kind == "receipt" and not part and len(bindings) > 1:
            stamp = format_time(datetime.fromtimestamp(math.ceil(info.st_mtime), UTC))
            _replace(base, canonical({"projects": {
                key: binding if "at" in binding else {**binding, "at": stamp}
                for key, binding in bindings.items() if key != project}}))
            return 1
        try:
            path.unlink()
        except FileNotFoundError:
            return 0
        if part:
            return 0
        _drop_part(path)
        return 1


def _change_locators(record: ProjectRecord, drop: Callable[[dict | None, os.stat_result], bool], *,
                     dry: bool = False, run_lock: bool = False) -> int:
    """Apply ``drop`` to this project's binding in every locator: how many bindings or locators went. Every file is
    tried; if any could not be read or changed, the first failure is raised after the rest, carrying the count."""
    removed = 0
    failure: Exception | None = None
    for path, kind in _locators():
        try:
            removed += _change_locator(record, path, kind, drop, dry=dry, run_lock=run_lock)
        except (OSError, RecordUnreadable) as bad:
            failure = failure or bad
        except (ValueError, TypeError):
            failure = failure or _LocatorUnreadable("a locator could not be changed")
    if failure is not None:
        failure.removed = max(removed, getattr(failure, "removed", 0))
        raise failure
    return removed


def _locator_expired(moment: datetime) -> Callable[[dict | None, os.stat_result], bool]:
    """A binding is past the locators period 180 days after its own last write: its date, or for a binding without
    one (a session hint, a binding written before v7, a part) the file's modification time."""
    def drop(binding: dict | None, info: os.stat_result) -> bool:
        written = None
        if isinstance(binding, dict) and isinstance(binding.get("at"), str):
            try:
                written = datetime.strptime(binding["at"], TIME_FORMAT).replace(tzinfo=UTC)
            except ValueError:
                written = None      # an unreadable date falls back to the file's time, never to none
        if written is None:
            written = datetime.fromtimestamp(info.st_mtime, UTC)
        return (moment - written).total_seconds() > policy.RETENTION_DAYS["locators"] * 86400
    return drop


def _locator_names(scope: str, ident: str) -> Callable[[dict | None, os.stat_result], bool]:
    """Whether this project's binding names the deleted scope; an unknown binding of a part goes with any scope."""
    def drop(binding: dict | None, info: os.stat_result) -> bool:
        if scope == "project" or binding is None:
            return True
        value = binding.get(scope)
        if not isinstance(value, str):
            raise _LocatorUnreadable("a locator binding of this project cannot be read")
        return value.casefold() == ident.casefold()
    return drop


def _expire_locators(record: ProjectRecord, moment: datetime) -> int:
    return _change_locators(record, _locator_expired(moment), run_lock=True)


def _locators_hold(record: ProjectRecord, scope: str, ident: str) -> bool:
    return bool(_change_locators(record, _locator_names(scope, ident), dry=True))


def _delete_locators(record: ProjectRecord, scope: str, ident: str) -> int:
    """Remove this project's bindings naming the scope; another project's binding is never removed or changed."""
    try:
        return _change_locators(record, _locator_names(scope, ident))
    except RecordUnreadable:
        raise
    except OSError as bad:
        raise _RemovalFailed(getattr(bad, "removed", 0)) from None


def delete(project: str, *, scope: str, ident: str = "", by: str, now: datetime | None = None,
           _locked_record: ProjectRecord | None = None) -> dict:
    """Keep unreadable deletion results complete enough for both Python and MCP callers."""
    from g6.core.guidance_builders import envelope_fields, warning_card

    try:
        result = _delete(project, scope=scope, ident=ident, by=by, now=now, _locked_record=_locked_record)
    except (RecordUnreadable, OSError) as bad:
        result = {"status": "incomplete", "removed": 0,
                  "why": "The record could not be read; deletion is incomplete. Ask again to finish the deletion.",
                  **({"code": bad.code} if isinstance(bad, RecordUnreadable) else {})}
    if result["status"] == "incomplete" and result.get("code") == RecordUnreadable.code:
        code = RecordUnreadable.code
        return {**result, "code": code, **envelope_fields(
            reliability_label="qualified-draft", warning_card=warning_card(
                code, result["why"], "Ask again to finish the deletion."), evidence=[])}
    return result


def _delete(project: str, *, scope: str, ident: str = "", by: str, now: datetime | None = None,
            _locked_record: ProjectRecord | None = None) -> dict:
    """Apply the storage policy to both repository identities; a failed removal never reports deletion."""
    if not isinstance(by, str) or not by.strip():
        return {"status": "refused", "removed": 0, "why": "a deletion names who asked for it"}
    if not (scope == "project" and ident in ("", project)
            or scope == "task" and isinstance(ident, str) and _HEX64.fullmatch(os.path.normcase(ident))
            or scope == "run" and isinstance(ident, str) and _HEX32.fullmatch(os.path.normcase(ident))):
        return {"status": "refused", "removed": 0,
                "why": "a deletion names a run, a task of this project, or the project"}
    results = []

    def incomplete(why: str, code: str = "") -> dict:
        removed = sum(r['removed'] for r in results)
        diagnostic = {"code": code} if code else {}
        if not removed:
            return {'status': 'incomplete', 'removed': 0, 'why': why, **diagnostic}
        receipt = None
        for one in cleanup_ids(project):
            try:
                kept = receipts(one)
            except (OSError, RecordUnreadable):
                continue
            receipt = next((r['receipt'] for r in results if r.get('receipt') in kept), None)
            if receipt is not None:
                break
        return {'status': 'incomplete', 'removed': removed,
                'why': 'The pre-upgrade record was removed or partly removed; the deletion is not complete. '
                       + ('The deletion receipt is still kept. ' if receipt is not None else
                          'No receipt for this deletion is available. ')
                       + 'The removed count covers only this run.',
                **({'receipt': receipt} if receipt is not None else {}), **diagnostic}

    try:
        for one in reversed(cleanup_ids(project)):
            root = ProjectRecord(one).root
            if one != project and not _fs_probe.exists(root):
                continue
            one_ident = one if scope == 'project' and ident in ('', project) else ident
            result = (_delete_locked(_locked_record, scope=scope, ident=one_ident, moment=_now(now))
                      if one == project and _locked_record is not None else
                      _delete_one(one, scope=scope, ident=one_ident, by=by, now=now))
            results.insert(0, result)  # keep the current id's reply and receipt first
            if result['status'] == 'incomplete':
                if one == project and len(results) == 1:
                    return result  # keep the per-record progress and remaining-work explanation intact
                return incomplete(result['why'], result.get('code', ''))
            if one != project and scope == 'project' and result['status'] == 'deleted':
                shutil.rmtree(root)  # only the current id keeps the policy's minimal receipt
    except (OSError, RecordUnreadable) as bad:
        return incomplete('a record folder could not be removed; nothing is reported as deleted',
                          bad.code if isinstance(bad, RecordUnreadable) else '')
    done = [r for r in results if r['status'] == 'deleted']
    if not done:
        return results[0]
    return {**done[0], 'removed': sum(r['removed'] for r in done),
            'why': 'The removed count covers only files and entries removed in this run.',
            **({'unreadable_removed': sorted({name for r in done for name in r.get('unreadable_removed', [])})}
               if any(r.get('unreadable_removed') for r in done) else {})}


def _delete_one(project: str, *, scope: str, ident: str = "", by: str, now: datetime | None = None) -> dict:
    """Remove a scope and its session references. Unfinished requests retain one updatable receipt for retry."""
    def refused(why: str) -> dict:
        return {"status": "refused", "removed": 0, "why": why}

    if not isinstance(by, str) or not by.strip():
        return refused("a deletion names who asked for it")
    if scope == "project" and ident in ("", project):
        ident = project
    elif not (scope == "task" and isinstance(ident, str) and _HEX64.fullmatch(os.path.normcase(ident))
              or scope == "run" and isinstance(ident, str) and _HEX32.fullmatch(os.path.normcase(ident))):
        return refused("a deletion names a run, a task of this project, or the project")
    record, moment = ProjectRecord(project), _now(now)
    if not _fs_probe.is_dir(record.root) and scope != "project":
        return refused("no such " + scope + " in this project's record")
    try:
        if _receipt_lock_unopenable(record):
            raise OSError
        with _locked(_receipt_path(record)):
            return _delete_locked(record, scope=scope, ident=ident, moment=moment)
    except (OSError, RecordUnreadable) as bad:
        return {"status": "incomplete", "removed": 0,
                "why": ("The record could not be read. " if isinstance(bad, RecordUnreadable) else
                        "A file of the record is in use. ") +
                       "Nothing was removed. Ask again to finish the deletion.",
                **({"code": bad.code} if isinstance(bad, RecordUnreadable) else {})}


def _delete_locked(record: ProjectRecord, *, scope: str, ident: str, moment: datetime) -> dict:
    """The caller holds this project's receipt lock, including for a corrections deletion row."""
    def refused(why: str) -> dict:
        return {"status": "refused", "removed": 0, "why": why}
    removed = 0
    remaining = "inspection files, scope files, bound entries, session files, approval locators and the receipt"
    unreadable = []
    warnings = []

    def delete_sessions() -> int:
        unknown = {warning["part"]["task"].casefold() for warning in warnings}
        return (_delete_sessions(record, scope, ident, unreadable_runs=unknown) if unknown else
                _delete_sessions(record, scope, ident))

    def incomplete(failure: Exception) -> dict:
        return {"status": "incomplete", "removed": removed,
                "why": f"Removed {removed} record files or bound entries; {remaining} remain unfinished. "
                       + ("Part of the record cannot be read. " if isinstance(failure, RecordUnreadable) else
                          "A file may be open elsewhere. ") + "Ask again to finish the deletion.",
                **({"code": failure.code} if isinstance(failure, RecordUnreadable) else {}),
                **({"warnings": [*warnings, {"code": RecordUnreadable.code,
                                  "message": "The receipts file was refused; its bytes were kept.",
                                  "next_step": "Check access to the workflow record and retry deletion.",
                                  "part": {"name": "receipts file", "root": "workflow record",
                                           "path": policy.RECEIPTS}}]}
                   if isinstance(failure, _ReceiptRefused) else
                   {"warnings": [*warnings, {"code": RecordUnreadable.code,
                                            "message": "The sessions inventory cannot be read; deletion is unfinished.",
                                            "next_step": "Check access to the workflow record and retry deletion.",
                                            "part": {"name": "sessions inventory", "root": "workflow record"}}]}
                   if isinstance(failure, _SessionInventoryUnreadable) else
                   {"warnings": warnings} if warnings else {})}

    def completed(receipt: dict) -> dict:
        return {"status": "deleted", "removed": removed, "receipt": receipt, "kept": _kept(scope),
                **({"warnings": warnings} if warnings else {}),
                **({"unreadable_removed": unreadable} if unreadable else {})}

    try:
        # Admission and every step, including failure accounting, share this single hold.
        try:
            _check_session_names(record)
        except RecordUnreadable as bad:
            remaining = "session files because a session part cannot be checked, and the receipt"
            return incomplete(bad)
        if scope == "task":
            try:
                ident = _fs_probe.on_disk(record.root / "tasks" / ident).name
            except OSError:
                raise RecordUnreadable("the task directory cannot be read") from None
            for task in _safe_tasks(record):
                if task.casefold() == ident.casefold():
                    continue
                folder = record.root / "tasks" / task / "runs"
                if _through_link(folder, record.root):
                    continue
                try:
                    tuple(folder.iterdir())
                except (FileNotFoundError, NotADirectoryError):
                    pass
                except OSError:
                    warnings.append({"code": RecordUnreadable.code,
                                     "message": "Another task's runs inventory cannot be read; it was skipped.",
                                     "next_step": "Check access to that task's workflow record and retry inspection.",
                                     "part": {"name": "task runs inventory", "root": "workflow record", "task": task}})
        elif scope == "run":
            tasks = []
            for task in _safe_tasks(record):
                folder = record.root / "tasks" / task / "runs"
                if _through_link(folder, record.root):
                    continue
                # An absent name needs no spelling lookup. Unknown metadata still blocks;
                # an unrelated unreadable inventory is only a warning for this deletion.
                if not _fs_probe.exists(folder / (ident + policy.RUN_SUFFIX)):
                    try:
                        tuple(folder.iterdir())
                    except (FileNotFoundError, NotADirectoryError):
                        pass
                    except OSError:
                        warnings.append({"code": RecordUnreadable.code,
                                         "message": "Another task's runs inventory cannot be read; it was skipped.",
                                         "next_step": "Check access to that task's workflow record and retry inspection.",
                                         "part": {"name": "task runs inventory", "root": "workflow record", "task": task}})
                    continue
                path = record.run_chain(task, ident).path
                if not tasks:
                    ident = path.name[:-len(policy.RUN_SUFFIX)]
                tasks.append(task)
        if scope == "project":
            targets = [p for p in record.root.iterdir() if p.name not in (policy.RECEIPTS, policy.SESSIONS)
                       and not (_fs_probe.is_file(p) and p.name.endswith(policy.LOCK))]
            chains = []
        elif scope == "task":
            targets = [record.root / "tasks" / ident] if not _through_link(
                record.root / "tasks", record.root) and _fs_probe.exists(record.root / "tasks" / ident) else []
            chains = _bound_chains(record, scope, targets)
        else:
            targets = [path for task in tasks for path in _run_files(record, task, ident)]
            chains = _bound_chains(record, scope, targets)
        line_only = False
        unfinished_at = None
        if scope != "project" and not targets:
            busy = False
            try:
                held = _holds(chains, scope, ident)
            except RecordLockFailed:
                held, busy = False, True
            if busy and not (_session_holds(record, scope, ident) or _unfinished(record, scope, ident)):
                return {"status": "incomplete", "removed": 0, "why":
                        "A file of the record is in use. Nothing was removed. Ask again to finish the deletion."}
            line_only = not (held or busy or _session_holds(record, scope, ident)
                             or _locators_hold(record, scope, ident))
            if line_only:
                unfinished_at = next((row["at"] for row in _receipt_lines(record)[0]
                                      if (row["scope"], row["scope_id_sha256"], row["reason"]) ==
                                      (scope, _receipt_id(scope, ident), "deletion_unfinished")), None)
            if line_only and unfinished_at is None:
                return refused("no such " + scope + " in this project's record")
        started = False
        try:
            _receipt(record, scope, ident, 0, moment, "deletion_unfinished")
            started = True
            if line_only:
                removed += delete_sessions()
                removed += _delete_locators(record, scope, ident)
                removed += _drop_export(record, written_before=datetime.strptime(
                    unfinished_at, TIME_FORMAT).replace(tzinfo=UTC), scope=scope, ident=ident)
                remaining = "the receipt update"
                return completed(_receipt(record, scope, ident, removed, moment, "deletion_requested"))
            removed += _drop_export(record)
            remaining = "scope files, bound entries, session files, approval locators and the receipt"
            entries, files, unreadable = _strip(scope, ident, chains)
            removed += entries + files
            removed += _remove(targets)
            remaining = "session files, approval locators and the receipt"
            removed += delete_sessions()
            remaining = "approval locators and the receipt"
            removed += _delete_locators(record, scope, ident)
            if scope != "project":
                removed += _drop_export(record)
            if scope == "project":
                removed += _remove([record.root / policy.SESSIONS])
            try:
                _prune(record)
            except Exception:  # housekeeping never changes a deletion's result
                pass
            remaining = "the receipt update"
            receipt = _receipt(record, scope, ident, removed, moment, "deletion_requested")
            return completed(receipt)
        except (OSError, RecordUnreadable) as bad:
            removed += getattr(bad, "removed", 0)
            if getattr(bad, "unreadable_scan", False):
                remaining = "session files because another part of the record cannot be read, and the receipt"
            if started:
                try:
                    receipt = _receipt(record, scope, ident, removed, moment,
                                       "deletion_requested" if remaining == "the receipt update"
                                       else "deletion_unfinished")
                    if remaining == "the receipt update":
                        return completed(receipt)
                except (OSError, RecordUnreadable) as receipt_failure:
                    if isinstance(receipt_failure, RecordUnreadable):
                        return incomplete(receipt_failure)
            return incomplete(bad)
    except (OSError, RecordUnreadable) as bad:
        return incomplete(bad)


def expire(project: str, *, now: datetime | None = None) -> dict:
    """Expire both repository identities without exposing older records to new reads."""
    results = [_expire_one(one, now=now) for one in cleanup_ids(project)]
    removed = sum(r['removed'] for r in results)
    result = next((r for r in results if r['removed']), results[0])
    warnings = [warning for result in results for warning in result.get("warnings", [])]
    return {**result, 'removed': removed,
            **({"unknown": len(warnings), "warnings": warnings} if warnings else {})}


def _expiry_warning(warnings: list[dict], part: str, path: str) -> None:
    if any(warning["part"] == {"name": part, "root": "workflow record", "path": path} for warning in warnings):
        return
    warnings.append({"code": RecordUnreadable.code,
                     "message": "Part of expiry is unknown; the unreadable part was skipped.",
                     "next_step": "Check access to the workflow record and retry expiry.",
                     "part": {"name": part, "root": "workflow record", "path": path}})


def _expire_one(project: str, *, now: datetime | None = None) -> dict:
    """Remove what is past its period under the storage policy: a chained file goes whole once its newest entry is
    past the period for its kind; the export and old receipts likewise. One receipt when anything was removed."""
    removed = 0
    warnings: list[dict] = []

    def result() -> dict:
        return {"status": "expired" if removed else "nothing", "removed": removed,
                **({"unknown": len(warnings), "warnings": warnings} if warnings else {})}

    try:
        record, moment = ProjectRecord(project), _now(now)
        if not _fs_probe.is_dir(record.root):
            return {"status": "nothing", "removed": 0}
    except Exception:  # Housekeeping reports the failed part without replacing the main answer.
        _expiry_warning(warnings, "record root", ".")
        return result()

    def attempt(part, path, operation, *args, **kwargs):
        nonlocal removed
        try:
            removed += operation(*args, **kwargs)
        except Exception as bad:  # A failed housekeeping part cannot erase earlier removal counts.
            removed += getattr(bad, "removed", 0)
            _expiry_warning(warnings, part, path)

    def old(entries_at: list[str], kind: str) -> bool:
        return bool(entries_at) and _age_days(max(entries_at), moment) > policy.RETENTION_DAYS[kind]

    try:
        # Unreadable lock metadata must stop expiry before any guarded work.
        _fs_probe.named(record.root / (policy.RECEIPTS + policy.LOCK))
        if _receipt_lock_unopenable(record):
            raise OSError
        with _locked(_receipt_path(record)):
            try:
                _check_session_names(record)
            except (OSError, RecordUnreadable):
                _expiry_warning(warnings, "sessions dir", policy.SESSIONS)
                return result()
            snapshot_at = _now(None)
            try:
                session_times = _session_times(record)
            except Exception:
                session_times = None
                _expiry_warning(warnings, "session bindings", "tasks")
            retained = {session: list(times) for session, times in (session_times or {}).items()}
            try:
                tasks = _safe_tasks(record)
            except Exception:
                tasks = ()
                _expiry_warning(warnings, "tasks dir", "tasks")
            for task in tasks:
                folder = record.root / "tasks" / task
                try:
                    runs = sorted(p for p in (folder / "runs").iterdir()
                                  if os.path.normcase(p.name).endswith(policy.RUN_SUFFIX)) if not _through_link(
                        folder / "runs", record.root) and _fs_probe.is_dir(folder / "runs") else ()
                except Exception:
                    runs = ()
                    _expiry_warning(warnings, "runs dir", f"tasks/{task}/runs")
                for run_file in runs:
                    run = run_file.name[:-len(policy.RUN_SUFFIX)]
                    try:
                        chain = record.run_chain(task, run)
                        with _locked(chain.path):
                            events = [Event.from_body(e["body"]) for e in chain._ledger()[0].entries()]
                            if old([e.at for e in events], "events"):
                                paths = _run_files(record, task, run)
                                attempt("run file", f"tasks/{task}/runs/{run_file.name}",
                                        _remove, [p for p in paths if os.path.normcase(p.name)
                                                  != os.path.normcase(chain.path.name + policy.LOCK)])
                                # A sidecar failure must not keep references to a run whose body is gone.
                                if not _fs_probe.exists(paths[0]):
                                    for event in events:
                                        session = os.path.normcase(_typed_session(event))
                                        if session in retained and event.at in retained[session]:
                                            retained[session].remove(event.at)
                                            if not retained[session]:
                                                del retained[session]
                    except Exception:
                        _expiry_warning(warnings, "run file", f"tasks/{task}/runs/{run_file.name}")
                        continue
                try:
                    chain = record.annotation_chain(task)
                    if not chain.exists():
                        continue
                    with _locked(chain.path):
                        notes = [Event.from_body(e["body"]) for e in chain._ledger()[0].entries()]
                        if old([e.at for e in notes], "annotations"):
                            attempt("annotations file", f"tasks/{task}/{policy.ANNOTATIONS}",
                                    _remove, [p for p in chain.files() if os.path.normcase(p.name)
                                              != os.path.normcase(chain.path.name + policy.LOCK)])
                except Exception:
                    _expiry_warning(warnings, "annotations file", f"tasks/{task}/{policy.ANNOTATIONS}")
            for name, kind in ((policy.DECISIONS, "decisions"), (policy.FEEDBACK, "feedback")):
                attempt(f"{kind} file", name, _expire_chain_files, record, name, kind, moment,
                        warnings=warnings, tasks=tasks)
            attempt("inspection files", policy.INSPECTION, _drop_export, record, moment)
            try:
                _prune(record)
            except Exception:  # housekeeping changes neither count nor result
                pass
            attempt("sessions dir", policy.SESSIONS, _expire_sessions, record, moment, session_times,
                    (retained if session_times is not None else None, snapshot_at))
            attempt("approval locators", "/".join(policy.LOCATOR_FOLDER), _expire_locators, record, moment)
            reply = result()
            try:
                rows, dropped = _receipt_lines(record, observe_only=True)
                kept = [row for row in rows if _age_days(row["at"], moment) <= policy.RETENTION_DAYS["receipts"]]
                if dropped or len(kept) != len(rows):
                    _write_receipts(record, kept)
            except _RemovalFailed:
                # Unread bytes cannot establish that no receipt is due.
                _expiry_warning(warnings, "receipts file", policy.RECEIPTS)
            except Exception:
                _expiry_warning(warnings, "receipts file", policy.RECEIPTS)
            if removed:
                try:
                    reply["receipt"] = _receipt(record, "project", project, removed, moment, "expired")
                except Exception:
                    _expiry_warning(warnings, "receipts file", policy.RECEIPTS)
            return {**reply, **({"unknown": len(warnings), "warnings": warnings} if warnings else {})}
    except Exception:
        _expiry_warning(warnings, "receipts file", policy.RECEIPTS)
        return result()


def _expire_chain_files(record: ProjectRecord, name: str, kind: str, moment: datetime, *,
                        warnings: list[dict] | None = None, tasks: tuple[str, ...] | None = None) -> int:
    """Chained stores later slices keep (decisions, feedback): each goes whole once its newest entry is past its
    period. Their entries carry ``at`` in the body."""
    removed = 0
    warnings = warnings if warnings is not None else []
    if tasks is None:
        try:
            tasks = _safe_tasks(record)
        except (OSError, RecordUnreadable):
            tasks = ()
            _expiry_warning(warnings, "tasks dir", "tasks")
    for path in [record.root / name, *(record.root / "tasks" / task / name for task in tasks)]:
        try:
            if not _fs_probe.exists(path):
                continue
            chain = Chain(path, head=True)
            with chain.open(write=False) as held:
                times = [entry["body"].get("at", "") for entry in held.entries()]
                if times and all(times) and _age_days(max(times), moment) > policy.RETENTION_DAYS[kind]:
                    try:
                        removed += _remove([p for p in chain.files() if p.name != chain.path.name + policy.LOCK])
                    except OSError as bad:
                        removed += getattr(bad, "removed", 0)
                        _expiry_warning(warnings, f"{kind} file", path.relative_to(record.root).as_posix())
        except OSError as bad:
            removed += getattr(bad, "removed", 0)
            _expiry_warning(warnings, f"{kind} file", path.relative_to(record.root).as_posix())
        except Exception:
            _expiry_warning(warnings, f"{kind} file", path.relative_to(record.root).as_posix())
            continue
    return removed


# -- inspection -------------------------------------------------------------------------------------------------
def _shown(event: Event) -> dict:
    from g6.core.ledger import digest

    body = event.to_body()
    return {**body, "sha256": digest(body)}


def export(project: str, *, now: datetime | None = None, self_lines: list[str] | None = None,
           summary: dict | None = None) -> Path:
    """Write ``inspection.json`` in the project's folder (readable by its owner only, written whole and moved into
    place) and return where it is. It lists each task's runs in order, each run's recorded entries with their
    provenance (host observations apart from corrections and derived entries), and repeated rounds as rework.
    ``summary``, when supplied, receives counts from this snapshot only after both writes succeed."""
    record, moment = ProjectRecord(project), _now(now)
    admit(record.root / policy.INSPECTION)
    with nullcontext() if _receipt_lock_unopenable(record) else _locked(_receipt_path(record)):
        receipt_count = len(receipts(project))
        try:
            _drop_export(record)  # a failed rewrite must not leave an older readable summary beside a new inspection
        except (OSError, RecordUnreadable):
            pass  # Cleanup is housekeeping; the export can still replace the inspection files.
        tasks, labels, retained, missing = [], [], [], []
        for task in _safe_tasks(record):
            try:
                notes, unread = record.annotations(task, now=moment), []
            except RecordUnreadable:
                notes, unread = (), ["annotations"]
                missing.append("annotations")
            labels.extend(notes)
            runs = []
            for run in record.runs(task, now=moment, notes=notes):
                observed, rounds = [], 0
                for event in record.events(task=task, run=run, now=moment):
                    retained.append(event)
                    row = _shown(event)
                    if event.kind == "loop_round":
                        rounds += 1
                        if rounds > 1:
                            row["repeat"] = True
                    later = [n.event_id for n in notes if n.kind == "supersession" and n.data.get("target") == event.event_id]
                    if later:
                        row["superseded_by"] = later[-1]
                    observed.append(row)
                runs.append({"run": run, "rounds": rounds, "rework_rounds": max(0, rounds - 1), "observed": observed,
                             "derived": [_shown(n) for n in notes
                                         if os.path.normcase(n.run) == os.path.normcase(run)]})
            tasks.append({"task": task, "runs": runs, **({"missing": unread} if unread else {})})
        body = {"schema": INSPECTION_SCHEMA, "policy_version": policy.POLICY_VERSION, "project": project,
                "written_at": _stamp(moment),
                "expires_at": _stamp(moment + timedelta(days=policy.RETENTION_DAYS["exports"])),
                "what_this_is": "What G6 recorded about its own review activity in this repository: codes, counts, "
                                "times and digests. It holds no task text, code or answers. Work outside G6 is not here.",
                "how_to_correct": HOW_TO_CORRECT, "tasks": tasks, "receipts": receipt_count}
        path = record.root / policy.INSPECTION
        write_whole(path, json.dumps(body, indent=1) + "\n")
        from g6.harness.workflow import record_md

        on, why = policy.enabled()
        text = record_md.render([*retained, *labels], recording=on, self_lines=self_lines)
        if missing:
            text += "\nAnnotations could not be read; recorded measurements above remain available.\n"
        write_whole(record.root / policy.RECORD_MD, text)
        if summary is not None:
            summary.update(tasks=len(tasks), runs=sum(len(task["runs"]) for task in tasks), events=len(retained),
                           counts=record_md.counts(retained) if on else {}, recording=on,
                           **({"recording_note": why} if why else {}))
        return path


# -- corrections ------------------------------------------------------------------------------------------------
def _annotation(record: ProjectRecord, row: dict, events: dict[str, Event], moment: datetime) -> Callable[[], bool]:
    """Check one annotate or supersede row; return the write to make once every row has passed."""
    if set(row) != {"target", "action", "note", "by"}:
        raise ValueError("it has fields other than target, action, note and by")
    target = events.get(row["target"]) if isinstance(row["target"], str) else None
    if target is None:
        raise ValueError("its target is not the event_id of a recorded entry")
    note, by = row["note"], row["by"]
    if not isinstance(note, str) or not isinstance(by, str) or not by.strip() or len(by) > MAX_NAME:
        raise ValueError(f"it needs a note and the name of who made it (at most {MAX_NAME} characters)")
    kind = "annotation" if row["action"] == "annotate" else "supersession"
    try:
        event = Event(project=record.project, task=target.task, run=target.run, kind=kind,
                      event_id=event_id(target.run, kind, digest([target.event_id, note, by])), at=_stamp(moment),
                      provenance="attributed_label", sources=(workflow_source(record.project),),
                      baseline_sha256=target.baseline_sha256, artifact_sha256=target.artifact_sha256,
                      data={"target": target.event_id, "note": note, "by": by.strip()})
    except EventRefused:
        raise ValueError("its note is longer than 200 characters") from None
    admit(record.annotation_chain(target.task).path)        # before any row is applied: all of the file or none
    return lambda: record.annotate(event)


def _deletion(record: ProjectRecord, row: dict, events: dict[str, Event], moment: datetime) -> Callable[[], bool]:
    """Check one delete row (for a client with no dialog: the person writes the request themselves)."""
    if not set(row) <= {"action", "scope", "id", "by"} or not {"scope", "by"} <= set(row):
        raise ValueError("a deletion has scope and by, and id for a run or a task, and no other field")
    scope, ident, by = row["scope"], row.get("id", ""), row["by"]
    if not isinstance(by, str) or not by.strip() or len(by) > MAX_NAME:
        raise ValueError(f"it needs the name of who asked (at most {MAX_NAME} characters)")
    def held(scope: str) -> bool:     # a run's or task's files, or an entry bound to it in another file
        pattern = _HEX32 if scope == "run" else _HEX64
        if not isinstance(ident, str) or not ident.isascii() or not pattern.fullmatch(ident.casefold()):
            return False
        if ((any(e.run.casefold() == ident.casefold() for e in events.values()) if scope == "run" else
             ident.casefold() in {t.casefold() for t in _safe_tasks(record)})
                or _session_holds(record, scope, ident) or _unfinished(record, scope, ident)
                or _locators_hold(record, scope, ident)):
            return True
        try:
            return _holds(_bound_chains(record, scope, []), scope, ident)
        except RecordLockFailed:
            raise ValueError("A file of the record is in use. Nothing was removed. Ask again to finish the deletion.") from None
    known = ident in ("", record.project) if scope == "project" else held(scope) if scope in ("task", "run") else False
    if not known:
        raise ValueError("its scope is run, task or project, and its id is that run's or task's id, as the inspection "
                         "file gives it")
    def write() -> bool:
        result = delete(record.project, scope=scope, ident=record.project if scope == "project" else ident,
                        by=by, now=moment, _locked_record=record)
        if result["status"] == "incomplete":
            if result.get("code") == RecordUnreadable.code:
                raise RecordUnreadable(result["why"])
            raise ValueError(result["why"])
        return result["status"] == "deleted"
    return write


def _decision(record: ProjectRecord, row: dict, events: dict[str, Event], moment: datetime) -> Callable[[], bool]:
    """Check one decision row: the person adopts, dismisses or reopens a suggestion without a dialog."""
    from g6.harness.workflow import decisions

    if not set(row) <= {"action", "intervention", "decision", "scope", "task", "expires_days", "by"} \
            or not {"intervention", "decision", "task", "by"} <= set(row):
        raise ValueError("a decision has intervention, decision, task and by, and may have scope and expires_days")
    days, scope = row.get("expires_days"), row.get("scope", "task")
    shown = isinstance(row["intervention"], str) and any(
        e.kind == "suggestion_displayed" and e.data.get("intervention") == row["intervention"] and e.task == row["task"]
        for e in events.values())
    if not shown or row["decision"] not in decisions.DECISIONS or scope not in decisions.SCOPES \
            or not isinstance(row["by"], str) or not row["by"].strip() or len(row["by"]) > MAX_NAME \
            or not (days is None or type(days) is int and 0 < days <= policy.RETENTION_DAYS["decisions"]):
        raise ValueError("it names a suggestion G6 showed for that task, adopted, dismissed or reopened, and who decided")
    expires = _stamp(moment + timedelta(days=days)) if days else None
    admit(record.root / policy.DECISIONS)

    def write() -> bool:
        store = decisions.Decisions(record.project)
        mine = [body for body in store._held(task=row["task"]) if body["intervention"] == row["intervention"]]
        if mine and (mine[-1]["decision"], mine[-1]["scope"]) == (row["decision"], scope):
            return False               # the same file applied again adds nothing
        store.record(row["intervention"], row["decision"], task=row["task"], scope=scope, by=row["by"],
                     at=_stamp(moment), expires_at=expires)
        return True
    return write


def _feedback_choice(record: ProjectRecord, row: dict, events: dict[str, Event], moment: datetime) -> Callable[[], bool]:
    """Check one feedback row: the person opts in to, or out of, the feedback question."""
    from g6.harness.workflow.feedback import FeedbackStore

    if set(row) != {"action", "choice", "by"} or row["choice"] not in ("in", "out") \
            or not isinstance(row["by"], str) or not row["by"].strip() or len(row["by"]) > MAX_NAME:
        raise ValueError("a feedback entry has choice (in or out) and by, and no other field")
    admit(record.root / policy.FEEDBACK)

    def write() -> bool:
        store = FeedbackStore(record.project)
        latest = next((e["body"]["choice"] for e in reversed(store._entries()) if e["kind"] == "opt"), "")
        if latest == row["choice"]:
            return False               # the same file applied again adds nothing
        store.opt(row["choice"], by=row["by"], at=_stamp(moment), via="corrections")
        return True
    return write


#: Each action a corrections file may ask for: a checker that returns the write to make.
ACTIONS: dict[str, Callable] = {"annotate": _annotation, "supersede": _annotation, "delete": _deletion,
                                "decision": _decision, "feedback": _feedback_choice}
assert set(ANNOTATION_KINDS) == {"annotation", "supersession"}


def _read_corrections(path: Path) -> tuple[list, list[str]]:
    try:
        if path.stat().st_size > MAX_CORRECTIONS_BYTES:
            return [], [f"corrections.json is too large (more than {MAX_CORRECTIONS_BYTES} bytes); nothing was applied"]
        text = path.read_bytes().decode("utf-8-sig")       # a byte-order mark, as some editors write, is accepted
    except UnicodeError:
        return [], ["corrections.json is not UTF-8 text; nothing was applied"]
    except OSError:
        return [], ["corrections.json could not be read; nothing was applied"]
    try:
        body = _decode_json(text)
    except json.JSONDecodeError as bad:
        return [], [f"corrections.json is not valid JSON at line {bad.lineno}; nothing was applied"]
    except (ValueError, RecursionError, MemoryError):
        return [], ["corrections.json is not valid JSON; nothing was applied"]
    if not isinstance(body, dict) or body.get("schema") != CORRECTIONS_SCHEMA or set(body) != {"schema", "corrections"}:
        return [], [f'corrections.json needs "schema": "{CORRECTIONS_SCHEMA}" and "corrections"; nothing was applied']
    if not isinstance(body["corrections"], list):
        return [], ['"corrections" must be a list; nothing was applied']
    return body["corrections"], []


def _correction_checkpoint(record: ProjectRecord) -> tuple[Path, dict]:
    """Digest-only replay history belongs to the person's corrections file, not to expiring effect stores.
    An unfinished stage or invalid history cannot authorise another decision or feedback write."""
    path = record.root / (policy.CORRECTIONS + policy.HEAD)
    if plain(path.with_name(path.name + policy.PART)):
        raise RecordUnreadable("a corrections replay checkpoint write is unfinished")
    if not plain(path):
        return path, {"schema": "workflow.corrections.applied.v1", "project": record.project, "files": {}}
    try:
        if path.stat().st_size > MAX_CORRECTIONS_BYTES:
            raise ValueError
        body = _decode_json(path.read_text(encoding="utf-8"))
        valid = (isinstance(body, dict) and set(body) == {"schema", "project", "files"}
                 and body["schema"] == "workflow.corrections.applied.v1" and body["project"] == record.project
                 and isinstance(body["files"], dict) and all(
                     isinstance(key, str) and _HEX64.fullmatch(key) and isinstance(rows, dict)
                     and all(isinstance(number, str) and re.fullmatch(r"[1-9][0-9]*", number)
                             and state in ("pending", "done") for number, state in rows.items())
                     for key, rows in body["files"].items()))
        if not valid:
            raise ValueError
    except (OSError, ValueError, RecursionError, MemoryError):
        raise RecordUnreadable("its corrections replay checkpoint cannot be read") from None
    return path, body


def _save_correction_checkpoint(path: Path, body: dict) -> None:
    text = json.dumps(body)
    if len(text.encode("utf-8")) + 1 > MAX_CORRECTIONS_BYTES:
        raise RecordUnreadable("its corrections replay checkpoint is full")
    write_whole(path, text + "\n")


def apply_corrections(project: str, *, now: datetime | None = None) -> dict:
    """Read the person's ``corrections.json`` and apply it, all of it or none of it. Applying the same file again
    adds nothing. The result counts and names problems by line or entry number, and never repeats the file."""
    record, moment = ProjectRecord(project), _now(now)
    path = record.root / policy.CORRECTIONS
    receipt_lock = not _receipt_lock_unopenable(record)
    cleanup_problems = []
    def drop_old_export(now=None):
        try:
            _drop_export(record, now)
        except (OSError, RecordUnreadable):
            if not cleanup_problems:
                cleanup_problems.append("The old inspection files could not be removed now; "
                                        "expiry or the next export will remove them.")
    if not _fs_probe.exists(path):
        if _fs_probe.is_dir(record.root):
            with _locked(_receipt_path(record)) if receipt_lock else nullcontext():
                drop_old_export(moment)
        return {"status": "absent", "applied": 0, "already": 0, "problems": cleanup_problems}
    def blocked_deletion():
        raise ValueError("A file of the record is in use. Nothing was removed. Ask again to finish the deletion.")

    with _locked(record.root / "corrections"), (_locked(_receipt_path(record)) if receipt_lock else nullcontext()):
        drop_old_export(moment)
        try:
            plain(path)
        except RecordUnreadable:
            return {"status": "refused", "applied": 0, "already": 0,
                    "problems": ["corrections.json is not a plain file; nothing was applied", *cleanup_problems]}
        rows, problems = _read_corrections(path)
        writes: list[Callable[[], bool]] = []
        tracked = {str(number) for number, row in enumerate(rows, 1)
                   if isinstance(row, dict) and row.get("action") in ("decision", "feedback")}
        checkpoint, history, progress = None, None, {}
        if not problems and tracked:
            checkpoint, history = _correction_checkpoint(record)
            if any(state == "pending" for entries in history["files"].values() for state in entries.values()):
                return {"status": "refused", "applied": 0, "already": 0, "problems": [
                    "A prior corrections write is unfinished; nothing was replayed. Inspect the record before "
                    "applying another choice.", *cleanup_problems]}
            progress = history["files"].setdefault(digest(rows), {})
        unreadable = False
        if not problems:
            events = {e.event_id: e for e in record.events()}
            for number, row in enumerate(rows, 1):
                try:
                    if str(number) in tracked and progress.get(str(number)) == "done":
                        writes.append(lambda: False)
                        continue
                    check = ACTIONS.get(row.get("action")) if isinstance(row, dict) and isinstance(
                        row.get("action"), str) else None
                    if check is None:
                        raise ValueError("its action is not one of " + ", ".join(sorted(ACTIONS)))
                    write = check(record, row, events, moment)
                    writes.append(blocked_deletion if row["action"] == "delete" and not receipt_lock else write)
                except ValueError as bad:                    # the checkers' own fixed words, never the row
                    problems.append(f"entry {number}: {bad}")
                except RecordOff as off:                     # it would add to the record, which is off
                    problems.append(f"entry {number}: {off.why}; G6 adds nothing to it (a deletion still applies)")
                except RecordUnreadable as bad:
                    unreadable = True
                    problems.append(f"entry {number}: {bad.why}")
        if problems and not unreadable:
            return {"status": "refused", "applied": 0, "already": 0, "problems": [*problems, *cleanup_problems][:20]}
        done = []
        for number, write in enumerate(writes if not problems else (), 1):
            try:
                key = str(number)
                track = key in tracked and progress.get(key) != "done"
                if track:
                    # Persist intent before the effect. A crash on either side of the effect refuses replay;
                    # acknowledging completion only after the effect prevents renewing an expired dismissal.
                    progress[key] = "pending"
                    _save_correction_checkpoint(checkpoint, history)
                done.append(write())
                if track:
                    progress[key] = "done"
                    _save_correction_checkpoint(checkpoint, history)
            except RecordUnreadable as bad:
                unreadable = True
                problems.append(f"entry {number}: {bad.why}")
                if track:
                    break  # Keep uncertain choice progress pending and fence later writes.
            except ValueError as bad:
                problems.append(f"entry {number}: {bad}")
                if track:
                    break  # An uncertain choice stays pending; no later row may write past it.
        if any(done):
            drop_old_export()                                # what an earlier export showed has changed
    result = {"status": "incomplete" if problems else "applied" if any(done) else "nothing",
              "applied": sum(done), "already": len(done) - sum(done), "problems": [*problems, *cleanup_problems][:20]}
    if unreadable:
        from g6.core.guidance_builders import envelope_fields, warning_card

        return {**result, "code": RecordUnreadable.code, **envelope_fields(
            reliability_label="qualified-draft", warning_card=warning_card(
                RecordUnreadable.code, "Part of the record cannot be read; a deletion is incomplete.",
                "Check access to the workflow record and retry the corrections."), evidence=[])}
    return result


__all__ = ["ACTIONS", "BINDINGS", "CORRECTIONS_SCHEMA", "HOW_TO_CORRECT", "INSPECTION_SCHEMA", "MAX_CORRECTIONS_BYTES", "SCOPES",
           "apply_corrections", "delete", "expire", "export", "receipts"]
