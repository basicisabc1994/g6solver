# SPDX-License-Identifier: Apache-2.0
"""The abstraction library and the robust (BLP) objective.

Status lattice (remediation: silent failure modes become named states):

  rejected     gate failed, or any regret event on any bootstrap ordering
               — unsound mechanisms cannot score positively, ever
  degenerate   sound but structurally trivial (single cell): gaming MDL
               with a vacuous quotient earns this label, not a win
  provisional  robustly sound, but the selection-adjusted lower confidence
               bound of the benefit is not positive — usable for advice
               with a caveat, not yet promotable
  checked      robustly sound AND valuable at the Bonferroni-adjusted level
               (the more candidates tried on this domain, the stricter);
               the module's own top status, never a G6 ``verified``

Entries stamp the trace length at evaluation time; staleness (trace growth
since) is a first-class, queryable property. The library persists to JSON;
a state file written when the top status was called ``verified`` loads as
``checked``.
"""
from __future__ import annotations

from g6.core.decoder_limits import json_value as _decode_json

import hashlib
import json
import math
import os
import threading
import time
import uuid
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field, replace
from typing import Any

from .abstractions import Abstraction, SpecError, from_spec
from .domain import ConcreteDomain, ParamSpec, Record
from .gate import GateReport, ReplayReport, replay, run_gate
from .mdl import MDLReport, score as mdl_score
from .robustness import RobustReport, bootstrap_replay

STALE_WARN = 0.25    # trace grew >25% since evaluation: warn
STALE_REFUSE = 1.00  # trace grew >100%: refuse pruning advice until revalidated
TOP_STATUS = "checked"  # the module's own top status; state files from before the rename say "verified"


class SupersededEvidenceError(ValueError):
    """The successor read by an operation changed before publication."""


class SavedLibraryCorruptError(ValueError):
    """A saved generation is invalid or its confirmed content has changed."""


class StatePathDirectoryError(ValueError):
    """The named state path is a directory, never a saved state record."""


@contextmanager
def _state_lock(path: str):
    """One stable sibling lock serializes the disk CAS across server instances.

    Keep the regular lock file: unlinking it would let another writer lock a
    different inode. Contention fails closed rather than waiting indefinitely.
    """
    with open(path + ".lock", "a+b") as handle:
        if os.name == "nt":
            import msvcrt
            handle.seek(0, os.SEEK_END)
            if not handle.tell():
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise SupersededEvidenceError("Saved library is busy; reload before retrying.") from exc
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise SupersededEvidenceError("Saved library is busy; reload before retrying.") from exc
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


@dataclass
class LibraryEntry:
    entry_id: str
    spec: dict[str, Any]
    domain_name: str
    gate: dict[str, Any]
    replay: dict[str, Any]
    robust: dict[str, Any]
    mdl: dict[str, Any]
    blp_score: float
    status: str
    trace_len: int
    created: float = field(default_factory=time.time)
    parent: str | None = None
    notes: str = ""
    superseded_by: str | None = None
    spec_hash: str = ""
    evidence_key: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in
                ("entry_id", "spec", "domain_name", "gate", "replay",
                 "robust", "mdl", "blp_score", "status", "trace_len",
                 "created", "parent", "notes", "superseded_by",
                 "spec_hash", "evidence_key")}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "LibraryEntry":
        return cls(**d)

    def staleness(self, domain: ConcreteDomain) -> float:
        if self.trace_len <= 0:
            return float("inf")
        return (len(domain.records) - self.trace_len) / self.trace_len


@dataclass
class PreparedEvaluation:
    """Private evaluation state, with the exact domain and revision it read."""

    entry: LibraryEntry
    library: Library
    domain: ConcreteDomain
    generation: int
    source: ConcreteDomain


@dataclass(frozen=True)
class Publication:
    """One publication value. MCP only edits private forks of its contents.

    The Library facade (and its instrumentation/lock) survives publication;
    every piece of live evidence, including domains and durable tokens, moves
    together in one reference swap. Direct Python library use remains mutable.
    """

    entries: dict[str, LibraryEntry] = field(default_factory=dict)
    _counter: int = 0
    _evals_per_domain: dict[str, int] = field(default_factory=dict)
    invalid_specs: list[str] = field(default_factory=list)
    loaded_unverified: set[str] = field(default_factory=set)
    _generation: int = 0
    _structure_generation: int = 0
    _saved_generations: dict[str, int] = field(default_factory=dict)
    _saved_digests: dict[str, str] = field(default_factory=dict)
    _observed_state_paths: set[str] = field(default_factory=set)
    # Receipt revisions are independent of evaluated evidence revisions: a
    # refused read must survive publication without invalidating sound work.
    _evidence_generation: int = 0
    _receipt_versions: dict[str, int] = field(default_factory=dict)
    _receipt_entries: dict[str, tuple[int, int] | None] = field(default_factory=dict)
    _loaded_from_disk: bool = False
    domains: dict[str, ConcreteDomain] = field(default_factory=dict)
    _disk_error: str | None = None


class Library:
    @property
    def _disk_error(self):
        # A refused active-file load quarantines the facade without replacing
        # its publication. Other recovery faults retain their published flag.
        return self._retained_disk_error or self._publication._disk_error

    # Preserve the Python Library API while keeping MCP publication atomic.
    # Assignments here are used only in private staging or direct Python use.
    def __getattr__(self, name):
        if name in Publication.__dataclass_fields__:
            return getattr(self._publication, name)
        raise AttributeError(name)

    def __setattr__(self, name, value):
        if name in Publication.__dataclass_fields__:
            self._publication = replace(self._publication, **{name: value})
            if name == "_disk_error":
                self._retained_disk_error = None
        else:
            object.__setattr__(self, name, value)

    def __init__(self, mu: float = 0.5, kappa: float = 0.5,
                 k_permutations: int = 12) -> None:
        self._publication = Publication()
        self._retained_disk_error = None
        self.entries: dict[str, LibraryEntry] = {}
        self.mu = mu
        self.kappa = kappa
        self.k_permutations = k_permutations
        self._counter = 0
        self._evals_per_domain: dict[str, int] = {}
        self.invalid_specs: list[str] = []  # populated on load()
        # Evaluation publication and MCP reaffirmation share this lock. Work
        # between evaluation and reply (notably autosave) may revalidate an entry.
        self._lock = threading.RLock()
        # Spelling aliases survive publication swaps, like the facade's lock.
        # A deleted short name can no longer be expanded by the filesystem.
        self._state_path_names: dict[str, str] = {}
        # Positive record observations survive even refused private candidates.
        # Unlike a requested spelling, they establish that a file existed.
        self._recorded_state_paths: set[str] = set()
        # Monotonic spelling metadata is independent of publication identity.
        self._receipt_floors: dict[str, tuple[int, str]] = {}
        self._generation = 0
        # Trace-only commits may precede evaluation's first read. Lineage and
        # domain replacement must still match the operation's initial snapshot.
        self._structure_generation = 0
        self._saved_generations: dict[str, int] = {}
        # Entries restored from a state file. Their status and evidence were read, not
        # re-established, so they never authorise pruning (audit 001, F-03); `revalidate`
        # re-evaluates the spec and produces a fresh, trusted entry.
        self.loaded_unverified: set[str] = set()

    def _next_id(self, kind: str) -> str:
        self._counter += 1
        return f"{kind}-{self._counter:03d}"

    def fork(self) -> Library:
        """Copy mutable publication state, never locks or instance callbacks."""
        with self._lock:
            staged = Library(self.mu, self.kappa, self.k_permutations)
            staged._state_path_names = dict(self._state_path_names)
            staged._recorded_state_paths = self._recorded_state_paths
            for name in ("entries", "_counter", "_evals_per_domain", "invalid_specs",
                         "loaded_unverified", "_generation", "_structure_generation",
                         "_saved_generations", "_saved_digests", "_observed_state_paths",
                         "_evidence_generation", "_receipt_versions", "_receipt_entries",
                         "_receipt_floors",
                         "_loaded_from_disk", "domains", "_disk_error"):
                setattr(staged, name, deepcopy(getattr(self, name)))
            return staged

    def snapshot(self) -> Library:
        """Retain one publication for a reader; MCP never mutates its contents."""
        view = Library(self.mu, self.kappa, self.k_permutations)
        view._state_path_names = dict(self._state_path_names)
        view._recorded_state_paths = self._recorded_state_paths
        view._receipt_floors = deepcopy(self._receipt_floors)
        view._publication = self._publication
        view._retained_disk_error = self._retained_disk_error
        return view

    def _state_key(self, path: str) -> str:
        """Canonical named spelling, expanding 8.3 names without resolving links.

        Remember expansions while a file exists; after deletion Windows cannot
        recover a final short component. Expand the longest existing prefix for
        a new path, preserving every junction and the final link's spelling.
        """
        name = os.path.normcase(os.path.abspath(path))
        if os.name != "nt":
            return name
        # Win32 strips trailing dots/spaces and interprets colons as streams.
        # Refuse ambiguous spellings before filesystem expansion or floor lookup;
        # a named stream must never acquire a separate state-file lineage.
        drive, tail = os.path.splitdrive(name)
        parts = tail.replace("/", "\\").split("\\")
        devices = {"con", "prn", "aux", "nul", "conin$", "conout$"}
        devices.update(prefix + digit for prefix in ("com", "lpt") for digit in "123456789¹²³")
        if (drive.startswith(("\\\\?\\", "\\\\.\\"))
                or any(":" in part or part.endswith((".", " "))
                       or part.split(".", 1)[0] in devices for part in parts if part)):
            raise ValueError("Ambiguous state file spelling; use an ordinary file name.")
        with self._lock:
            if not os.path.lexists(name) and name in self._state_path_names:
                return self._state_path_names[name]
            import ctypes
            expand = ctypes.windll.kernel32.GetLongPathNameW
            expand.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
            expand.restype = ctypes.c_uint32
            prefix = name
            suffix = []
            while True:
                buffer = ctypes.create_unicode_buffer(32768)
                length = expand(prefix, buffer, len(buffer))
                if 0 < length < len(buffer):
                    key = os.path.normcase(os.path.join(buffer.value, *reversed(suffix)))
                    self._state_path_names[name] = key
                    return key
                parent, tail = os.path.split(prefix)
                if parent == prefix:
                    return self._state_path_names.get(name, name)
                suffix.append(tail)
                prefix = parent

    @staticmethod
    def _state_digest(state: dict[str, Any]) -> str:
        try:
            encoded = json.dumps(state, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except ValueError as exc:
            if str(exc).startswith("Out of range float values are not JSON compliant"):
                raise SavedLibraryCorruptError("Saved library holds a non-finite number") from exc
            raise
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    def _initial_absence(self, path: str) -> bool:
        """Evidence about the joined entry distinguishes first run from file loss.

        Unsaved entries and unrelated entries' receipts say nothing about this file.
        Remember even an unreadable record, so deleting it cannot turn a known
        damaged authority into a first run when there is no durable token yet.
        """
        path = self._state_key(path)
        aliases = self._entry_aliases(path)
        if os.path.isdir(path):
            raise StatePathDirectoryError("The state path is a directory; choose a state file path.")
        if os.path.exists(path):
            self._recorded_state_paths.add(path)
            self._observe_path(path)
            return False
        evidence = (set(self._saved_generations) | set(self._saved_digests)
                    | self._observed_state_paths | set(self._receipt_floors))
        recorded = (set(self._saved_generations) | set(self._saved_digests)
                    | self._recorded_state_paths | set(self._receipt_floors))
        # Only an actual record or receipt extends refusal to related spellings.
        # Merely requesting an absent path retains its existing alias treatment.
        if (evidence & aliases
                or any(self._entry_relation(path, named) is True for named in recorded)):
            raise SavedLibraryCorruptError("Saved library missing")
        return True

    def _check_saved_state(self, state: dict[str, Any], path: str) -> None:
        """A joined entry's generation identifies one immutable durable record."""
        # Direct callers can hold a floor under the unnormalised spelling.
        aliases = self._entry_aliases(path) | {path}
        path = self._state_key(path)
        self._recorded_state_paths.add(path)
        self._observe_path(path)
        generation = state.get("generation", 0)
        if type(generation) is not int or generation < 0:
            raise SavedLibraryCorruptError("invalid saved library generation")
        # A state record is itself evidence that a library existed, even when
        # this facade has no durable token or in-session write yet.
        if "library" not in state:
            raise SavedLibraryCorruptError("Saved library missing")
        floors = [self._receipt_floors[named] for named in aliases if named in self._receipt_floors]
        if any(generation == known and self._state_digest(state) != digest for known, digest in floors):
            raise SavedLibraryCorruptError(
                "Saved library content changed without a new generation; restore the current state file.")
        known = max((floor[0] for floor in floors), default=None)
        if known is not None and generation < known:
            raise SupersededEvidenceError(
                f"Saved library generation went backwards; the saved/export receipt for {os.path.basename(path)!r} "
                f"requires generation {known} or newer. Restart the server to retire that in-session receipt "
                "before intentionally loading an older copy.")

    def _raise_floors(self, incoming: dict[str, tuple[int, str]]) -> None:
        """Max-merge independently of receipt revisions, including retired spellings."""
        floors = dict(self._receipt_floors)
        for path, record in incoming.items():
            known = floors.get(path)
            if known is not None and known[0] == record[0] and known[1] != record[1]:
                raise SavedLibraryCorruptError(
                    "Saved library content changed without a new generation; restore the current state file.")
            if known is None or record[0] > known[0]:
                floors[path] = record
        if floors != self._receipt_floors:
            self._receipt_floors = floors

    def _issue_receipts(self, paths: set[str], generation: int, digest: str) -> None:
        """Issue evidence for a durable record and raise process-only spelling floors."""
        with self._lock:
            if any(generation < self._receipt_floors[named][0] for named in paths if named in self._receipt_floors):
                raise SupersededEvidenceError("Saved library generation went backwards; restore a current copy.")
            self._raise_floors(dict.fromkeys(paths, (generation, digest)))
            self._advance_receipts(paths)
            for named in paths:
                self._saved_digests[named] = digest
                self._saved_generations[named] = generation

    @staticmethod
    def _parent_identity(path: str) -> tuple[int, int] | None:
        try:
            parent = os.stat(os.path.dirname(path))
        except OSError:
            return None
        return (parent.st_dev, parent.st_ino) if parent.st_ino else None

    def _entry_relation(self, path: str, other: str) -> bool | None:
        """Compare entries at use; an uninspectable parent leaves an unknown join."""
        path, other = self._state_key(path), self._state_key(other)
        parent, tail = os.path.split(path)
        folder, final = os.path.split(other)
        if os.path.normcase(tail) != os.path.normcase(final):
            return False
        if parent == folder:
            return True
        first, second = self._parent_identity(path), self._parent_identity(other)
        return None if first is None or second is None else first == second

    def _observe_path(self, path: str) -> None:
        if path not in self._observed_state_paths:
            self._publication = replace(
                self._publication, _observed_state_paths=self._observed_state_paths | {path},
                _evidence_generation=self._evidence_generation + 1)

    def _advance_receipts(self, paths: set[str]) -> None:
        """Version one receipt batch and bind its evidence to the inspected parent.

        This is receipt provenance, never a stored join or a file-identity key.
        The join is recomputed, including after an atomic replacement.
        """
        revision = self._evidence_generation + 1
        entries = dict(self._receipt_entries)
        for path in paths:
            current = self._parent_identity(path)
            # Unknown provenance belongs to this issue, never a previous entry.
            entries[path] = current
        self._publication = replace(
            self._publication, _evidence_generation=revision,
            _saved_generations=deepcopy(self._saved_generations), _saved_digests=deepcopy(self._saved_digests),
            _receipt_versions={**self._receipt_versions, **dict.fromkeys(paths, revision)},
            _receipt_entries=entries)

    def _discard_retargeted_receipts(self, path: str) -> None:
        retired = set()
        final = os.path.normcase(os.path.basename(path))
        for named, original in self._receipt_entries.items():
            if os.path.normcase(os.path.basename(named)) != final:
                continue
            current = self._parent_identity(named)
            if current is not None and current != original:
                retired.add(named)
        if retired:
            revision = self._evidence_generation + 1
            self._publication = replace(
                self._publication, _evidence_generation=revision,
                _receipt_versions={**self._receipt_versions, **dict.fromkeys(retired, revision)},
                _receipt_entries={k: v for k, v in self._receipt_entries.items() if k not in retired},
                _saved_generations={k: v for k, v in self._saved_generations.items() if k not in retired},
                _saved_digests={k: v for k, v in self._saved_digests.items() if k not in retired})

    def _merge_evidence(self, other: Library) -> None:
        """Union live evidence before a swap, including versioned receipt deletions."""
        self._recorded_state_paths.update(other._recorded_state_paths)
        self._raise_floors(other._receipt_floors)
        tokens, digests = dict(self._saved_generations), dict(self._saved_digests)
        versions, entries = dict(self._receipt_versions), dict(self._receipt_entries)
        for path, revision in other._receipt_versions.items():
            if revision <= versions.get(path, -1):
                continue
            versions[path] = revision
            for target, source in ((tokens, other._saved_generations), (digests, other._saved_digests),
                                   (entries, other._receipt_entries)):
                if path in source:
                    target[path] = source[path]
                else:
                    target.pop(path, None)
        # A newer floor cannot leave an older receipt authoritative, even when
        # the floor survived a refused candidate without live provenance.
        retired = {path for path, generation in tokens.items()
                   if self._receipt_floors.get(path) != (generation, digests.get(path))}
        revision = max(self._evidence_generation, other._evidence_generation) + bool(retired)
        for path in retired:
            tokens.pop(path, None)
            digests.pop(path, None)
            entries.pop(path, None)
            versions[path] = revision
        self._publication = replace(
            self._publication, _saved_generations=tokens, _saved_digests=digests,
            _receipt_versions=versions, _receipt_entries=entries,
            _evidence_generation=revision,
            _observed_state_paths=self._observed_state_paths | other._observed_state_paths)

    def _entry_aliases(self, path: str, *names: str) -> set[str]:
        """Select held spellings of one directory entry, without storing the join.

        Only parents are followed: atomic replacement targets the final name,
        so hard links are separate entries, even before their bytes diverge.
        An inaccessible parent makes that spelling unknown, not an alias.
        """
        path = self._state_key(path)
        self._discard_retargeted_receipts(path)
        requested = {self._state_key(name) for name in names}
        # Only live, known provenance joins implicitly. Explicit names can bind
        # retired spellings; observation and a floor alone cannot import them.
        held = {named for named, entry in self._receipt_entries.items() if entry is not None} | requested
        aliases = {path}
        target = self._parent_identity(path)
        if target is None:
            return aliases
        for named in held - aliases:
            if os.path.normcase(os.path.basename(named)) != os.path.normcase(os.path.basename(path)):
                continue
            current = self._parent_identity(named)
            if current is not None and current == target:
                if named not in requested and self._receipt_entries.get(named) != current:
                    continue
                aliases.add(named)
        return aliases

    def _refreshed_receipts(self, state: dict[str, Any], path: str) -> tuple[dict[str, int], dict[str, str]]:
        """Refresh joined spellings, retaining independent and unknown receipts."""
        with self._lock:
            for named in self._entry_aliases(path):
                self._check_saved_state(state, named)
            # Checking can retire evidence. Never restore it from pre-copied maps.
            aliases = self._entry_aliases(path)
            self._issue_receipts(aliases, state.get("generation", 0), self._state_digest(state))
            return dict(self._saved_generations), dict(self._saved_digests)

    def refresh_from_disk(self, path: str | None) -> bool:
        try:
            return self._refresh_from_disk(path)
        except BaseException:
            # Decode, restore and publication faults withdraw the old view's
            # authority, while retaining its entries for blocked inspection.
            # Recovery itself can fault; it has its own bounded disk rereads.
            if path is not None:
                try:
                    self.reconcile_from_disk(path)
                finally:
                    # Also cover a fault entering recovery, before its loop.
                    self.reconcile_from_disk(path)
            raise

    def _refresh_from_disk(self, path: str | None) -> bool:
        """Heal a lagging facade before a read or publication uses it.

        Durable tokens are path-specific; the in-memory revision also covers
        operations with autosave disabled and must invalidate outstanding work.
        Backwards or malformed durable generations quarantine the retained view.
        """
        if path is None:
            return False
        path = self._state_key(path)
        with self._lock:
            if self._initial_absence(path):
                if self._disk_error is not None:
                    self._disk_error = None
                return False
            known = self._saved_generations.get(path)
            with open(path, encoding="utf-8") as fh:
                state = _decode_json(fh.read())
            self._check_saved_state(state, path)
            generation = state.get("generation", 0)
            # Validate the whole record even at a known generation. Damaged
            # evidence must not hide behind an otherwise unchanged token.
            restored, _ = type(self)._from_state(state, path)
            if generation == known and self._disk_error is None:
                return False
            same = (self._disk_error is None
                    and self.to_state(self.domains) == restored.to_state(restored.domains)
                    and self.mu == restored.mu and self.kappa == restored.kappa
                    and self.k_permutations == restored.k_permutations
                    and self._receipt_floors.get(path) == (generation, self._state_digest(state)))
            # Reuse this exact atomic-file read. Public load instrumentation
            # belongs outside server locks and must not be re-entered by healing.
            tokens, digests = self._refreshed_receipts(state, path)
            publication = replace(
                self._publication if same else restored._publication,
                _saved_generations=tokens,
                _saved_digests=digests,
                _evidence_generation=self._evidence_generation,
                _receipt_versions=self._receipt_versions,
                _receipt_entries=self._receipt_entries,
                _observed_state_paths=self._observed_state_paths | {path},
                _generation=self._generation if same else max(self._generation + 1, restored._saved_generations[path]),
                _structure_generation=self._structure_generation if same else self._structure_generation + 1)
            self.mu, self.kappa = restored.mu, restored.kappa
            self.k_permutations = restored.k_permutations
            self._publication = publication
            self._retained_disk_error = None
            return not same

    def reconcile_from_disk(self, path: str) -> bool:
        """Reread the authority after a fault, including faults inside recovery.

        Three attempts cover a first failure and a second finite recovery fault.
        Unreadable state is quarantined, never replaced by the unsaved candidate.
        Other saved paths retain their independent lineage tokens.
        """
        path = self._state_key(path)
        shutdown = None
        with self._lock:
            for _ in range(3):
                try:
                    if self._initial_absence(path):
                        if self._disk_error is not None:
                            self._disk_error = None
                        break
                    # Keep public load callbacks outside the server's locks,
                    # just as refresh does. Restore this exact atomic-file read.
                    with open(path, encoding="utf-8") as fh:
                        state = _decode_json(fh.read())
                    restored, domains = type(self)._from_state(state, path)
                    self._check_saved_state(state, path)
                    # A failed rename can leave the exact previous publication.
                    # Preserve its identity and trust only after a full disk read.
                    same = (self._disk_error is None
                            and self.to_state(self.domains) == restored.to_state(domains)
                            and self.mu == restored.mu and self.kappa == restored.kappa
                            and self.k_permutations == restored.k_permutations)
                    if same and self._saved_generations.get(path) == restored._saved_generations[path]:
                        break
                    tokens, digests = self._refreshed_receipts(state, path)
                    publication = replace(
                        self._publication if same else restored._publication,
                        _saved_generations=tokens,
                        _saved_digests=digests,
                        _evidence_generation=self._evidence_generation,
                        _receipt_versions=self._receipt_versions,
                        _receipt_entries=self._receipt_entries,
                        _observed_state_paths=self._observed_state_paths | {path},
                        _generation=self._generation if same else max(self._generation + 1, restored._generation),
                        _structure_generation=(self._structure_generation if same
                                               else self._structure_generation + 1))
                    self.mu, self.kappa = restored.mu, restored.kappa
                    self.k_permutations = restored.k_permutations
                    self._publication = publication
                    self._retained_disk_error = None
                    break
                except BaseException as exc:
                    if not isinstance(exc, Exception):
                        shutdown = exc
            else:
                # Retain the last confirmed entries, counters, domains and path
                # tokens. Dropping a token would let the next call accept a
                # rollback. These entries remain visible, but the server's
                # _disk_error guards refuse every touching read and write.
                # A plain reference store also survives a faulty host setter.
                object.__setattr__(self, "_publication", replace(
                    self._publication,
                    loaded_unverified=self.loaded_unverified | set(self.entries),
                    _structure_generation=self._structure_generation + (self._disk_error is None),
                    _disk_error="Saved evidence cannot be confirmed; repair or restore the current state file before retrying."))
                if shutdown is not None:
                    raise shutdown
                return False
        if shutdown is not None:
            raise shutdown
        return True

    # ------------------------------------------------------------------ #
    @staticmethod
    def spec_hash(spec: dict[str, Any]) -> str:
        return hashlib.sha1(
            json.dumps(spec, sort_keys=True).encode()).hexdigest()[:12]

    @staticmethod
    def evidence_key(spec: dict[str, Any], domain: ConcreteDomain, *,
                     budget: int | None = None, mu: float = 0.5, kappa: float = 0.5,
                     k_permutations: int = 12, n_candidates_tried: int = 1) -> str:
        """SHA-256 identity of every evaluator input, domain spec and full trace.

        Old persisted entries have no key and must be evaluated again. Names,
        lengths and the short provenance hash never establish cache identity.
        """
        domain_spec = {
            "params": {name: vars(param) for name, param in domain.params.items()},
            "objective_name": domain.objective_name, "maximise": domain.maximise,
            "budget": domain.budget,
        }
        trace = [{"config": r.config, "objective": r.objective, "index": r.index}
                 for r in domain.records]
        evaluator = {"spec": spec, "budget": budget, "mu": mu, "kappa": kappa,
                     "k_permutations": k_permutations, "n_candidates_tried": n_candidates_tried}
        return ":".join(hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                                allow_nan=False).encode("utf-8")).hexdigest()
                        for value in (evaluator, domain_spec, trace))

    def evaluate(self, abstraction: Abstraction, domain: ConcreteDomain,
                 budget: int | None = None, parent: str | None = None,
                 notes: str = "", force: bool = False,
                 supersedes: str | None = None,
                 expected_successor: str | None = None,
                 publish: bool = True, read_current: bool = False) -> LibraryEntry | PreparedEvaluation:
        with self._lock:
            if not publish:
                staged = self.fork()
                # A supported trace append may finish before this first read.
                # Read its new domain object without mutating the old snapshot.
                if read_current:
                    domain = self.domains.get(domain.name, domain)
                snapshot = deepcopy(domain)
                entry = staged._evaluate(abstraction, snapshot, budget, parent, notes,
                                         force, supersedes, expected_successor)
                return PreparedEvaluation(entry, staged, snapshot, self._generation, domain)
            return self._evaluate(abstraction, domain, budget, parent, notes, force,
                                  supersedes, expected_successor)

    def _evaluate(self, abstraction: Abstraction, domain: ConcreteDomain,
                  budget: int | None, parent: str | None, notes: str,
                  force: bool, supersedes: str | None,
                  expected_successor: str | None) -> LibraryEntry:
        # Compare-and-set: the caller snapshots this value before its work.
        # Keep the lock through evaluation and publication, and refuse before
        # changing counters or entries if another operation already published.
        if supersedes is not None and self.get(supersedes).superseded_by != expected_successor:
            raise SupersededEvidenceError("The parent's successor changed before publication.")
        # Dedup guard (remediation: duplicate-evaluation inflation).
        # Re-evaluating an identical spec on an unchanged trace wastes
        # budget AND inflates the Bonferroni k for every other candidate,
        # making honest mechanisms harder to verify. Return the existing
        # entry instead — the harness's own Tabu principle, applied to the
        # harness itself.
        h = self.spec_hash(abstraction.spec())
        inputs = {"budget": budget, "mu": self.mu, "kappa": self.kappa,
                  "k_permutations": self.k_permutations}
        tried = self._evals_per_domain.get(domain.name, 0)
        evidence_key = self.evidence_key(abstraction.spec(), domain,
                                         n_candidates_tried=max(1, tried), **inputs)
        if not force:
            for e in self.entries.values():
                # Name only scopes the returned entry's provenance. All three
                # full content hashes must match before any evidence is reused.
                if (e.entry_id not in self.loaded_unverified
                        and e.evidence_key == evidence_key and e.domain_name == domain.name
                        and e.superseded_by is None):
                    return e

        # Selection pressure counter: feeds the Bonferroni adjustment.
        self._evals_per_domain[domain.name] = (
            self._evals_per_domain.get(domain.name, 0) + 1)
        k_tried = self._evals_per_domain[domain.name]
        evidence_key = self.evidence_key(abstraction.spec(), domain,
                                         n_candidates_tried=k_tried, **inputs)

        g: GateReport = run_gate(abstraction, domain)
        r: ReplayReport = replay(abstraction, domain, budget=budget)
        rob: RobustReport = bootstrap_replay(
            abstraction, domain, budget=budget,
            k_permutations=self.k_permutations, mu=self.mu,
            n_candidates_tried=k_tried)
        m: MDLReport = mdl_score(abstraction, domain)

        mdl_term = m.net_bits_saved / max(1.0, m.raw_bits)
        blp = rob.mean_benefit + self.kappa * mdl_term

        fitted = from_spec(abstraction.spec()).fit(domain)
        degenerate = fitted.n_cells() <= 1

        sound = g.passed and rob.sound_robust
        if not sound:
            status = "rejected"
            blp = min(blp, 0.0)
        elif degenerate:
            status = "degenerate"
            blp = min(blp, 0.0)  # trivial structure cannot win on MDL alone
        elif rob.valuable:
            status = TOP_STATUS
        else:
            status = "provisional"

        entry = LibraryEntry(
            entry_id=self._next_id(abstraction.KIND),
            spec=abstraction.spec(), domain_name=domain.name,
            gate=g.to_dict(), replay=r.to_dict(), robust=rob.to_dict(),
            mdl=m.to_dict(), blp_score=round(blp, 6), status=status,
            trace_len=len(domain.records), parent=parent, notes=notes,
            spec_hash=h, evidence_key=evidence_key)
        self.entries[entry.entry_id] = entry
        if supersedes and supersedes in self.entries:
            # Lineage (remediation: zombie findings). A refined/tightened/
            # revalidated child supersedes its parent so diagnostics audit
            # the frontier, not the graveyard. Provenance is kept.
            self.entries[supersedes].superseded_by = entry.entry_id
        self._generation += 1
        self._structure_generation += 1
        return entry

    # ------------------------------------------------------------------ #
    def get(self, entry_id: str) -> LibraryEntry:
        if entry_id not in self.entries:
            raise KeyError(f"no library entry {entry_id!r}; "
                           f"known: {sorted(self.entries)}")
        return self.entries[entry_id]

    def instantiate(self, entry_id: str, *, _snapshot: Library | None = None) -> Abstraction:
        """Use a captured view without bypassing the live facade's call boundary."""
        view = self if _snapshot is None else _snapshot
        if entry_id in view.invalid_specs:
            raise SpecError(f"entry {entry_id} has a spec that fails current validation; it cannot be used")
        return from_spec(view.get(entry_id).spec)

    def leaderboard(self, domain_name: str | None = None,
                    include_superseded: bool = True, *,
                    _publication: Publication | None = None) -> list[dict[str, Any]]:
        publication = self._publication if _publication is None else _publication
        rows = [e for e in publication.entries.values()
                if (domain_name is None or e.domain_name == domain_name)
                and (include_superseded or e.superseded_by is None)]
        order = {TOP_STATUS: 0, "provisional": 1, "degenerate": 2, "rejected": 3}
        rows.sort(key=lambda e: (order.get(e.status, 9), -e.blp_score))
        return [{"entry_id": e.entry_id, "kind": e.spec.get("kind"),
                 "domain": e.domain_name, "status": e.status,
                 "blp_score": e.blp_score,
                 "benefit_lcb": e.robust.get("lcb"),
                 "regrets_bootstrap": e.robust.get("total_regret_events"),
                 "compression": e.mdl.get("compression"),
                 "trace_len": e.trace_len, "parent": e.parent,
                 "superseded_by": e.superseded_by}
                for e in rows]

    def promotable(self) -> list[str]:
        """Combinator kinds at the top status (``checked``) on >= 2 distinct domains."""
        if self._disk_error is not None:
            return []
        seen: dict[str, set[str]] = {}
        eligible = [e for e in self.entries.values() if e.entry_id not in self.loaded_unverified]
        assert self.loaded_unverified.isdisjoint(e.entry_id for e in eligible)
        for e in eligible:
            if e.status == TOP_STATUS:
                seen.setdefault(str(e.spec.get("kind")), set()).add(e.domain_name)
        return [k for k, doms in seen.items() if len(doms) >= 2]

    def selection_pressure(self) -> dict[str, int]:
        return dict(self._evals_per_domain)

    # ------------------------------------------------------------------ #
    # Persistence (remediation: state loss)
    # ------------------------------------------------------------------ #
    def to_state(self, domains: dict[str, ConcreteDomain]) -> dict[str, Any]:
        return {
            "version": 1,
            "generation": 0,  # save() assigns the path's next durable generation
            "library": {
                "mu": self.mu, "kappa": self.kappa,
                "k_permutations": self.k_permutations,
                "counter": self._counter,
                "evals_per_domain": self._evals_per_domain,
                "entries": [e.to_dict() for e in self.entries.values()],
            },
            "domains": {
                name: {
                    "objective_name": d.objective_name,
                    "maximise": d.maximise,
                    "budget": d.budget,
                    "params": {p: {"kind": s.kind, "low": s.low,
                                   "high": s.high,
                                   "choices": list(s.choices) if s.choices else None}
                               for p, s in d.params.items()},
                    "records": [{"config": r.config, "objective": r.objective}
                                for r in d.records],
                } for name, d in domains.items()
            },
        }

    def save(self, path: str, domains: dict[str, ConcreteDomain], *, restore: bool = False,
             export: bool = False, active_path: str | None = None,
             named_paths: tuple[str, ...] = ()) -> None:
        """CAS the durable file; an export validates but never adopts its target."""
        try:
            path = self._state_key(path)
            # Observe before decoding, and refuse directories before any lock
            # or temporary file is written. Explicit restore may repair loss.
            if not restore or os.path.exists(path):
                self._initial_absence(path)
            with self._lock, _state_lock(path):
                aliases = self._entry_aliases(path, *named_paths)
                if any(self._state_key(named) not in aliases for named in named_paths):
                    raise SupersededEvidenceError("The requested spelling changed entries; retry on the current entry.")
                if export and active_path and self._entry_relation(path, active_path) is not False:
                    raise SupersededEvidenceError(
                        "The export target may be the active entry; retry after its folder can be confirmed.")
                current = None
                if os.path.exists(path):
                    self._initial_absence(path)
                    try:
                        with open(path, encoding="utf-8") as fh:
                            disk = _decode_json(fh.read())
                        current = disk.get("generation", 0)
                        if type(current) is not int or current < 0:
                            raise SavedLibraryCorruptError("invalid saved library generation")
                        if not restore:
                            self._check_saved_state(disk, path)
                            for named in named_paths:
                                self._check_saved_state(disk, self._state_key(named))
                            type(self)._from_state(disk, path)
                    except (ValueError, TypeError, KeyError, AttributeError):
                        if not restore:
                            raise
                        current = None
                # An export reads and validates the target under its CAS lock,
                # then supersedes that exact record without importing its data.
                if not restore and not export and current != self._saved_generations.get(path):
                    raise SupersededEvidenceError("Saved library changed; reload before retrying.")
                # Join while holding the entry's disk lock. A held alias may
                # have a higher receipt; our next write must exceed all of them.
                aliases = self._entry_aliases(path, *named_paths)
                floors = self._receipt_floors
                generation = max(current or 0, *(max(self._saved_generations.get(named, 0),
                                                     floors.get(named, (0, ""))[0])
                                                for named in aliases)) + 1
                state = self.to_state(domains)
                state["generation"] = generation
                tmp = f"{path}.tmp.{uuid.uuid4().hex}"
                try:
                    with open(tmp, "x", encoding="utf-8", newline="\n") as fh:
                        json.dump(state, fh)
                        fh.flush()
                        os.fsync(fh.fileno())
                    try:
                        os.replace(tmp, path)
                    finally:
                        # Positive durable evidence, including a rename wrapper
                        # which completed and then raised. Temp-file absence alone
                        # proves nothing. Keep the per-key receipt boundary.
                        with open(path, encoding="utf-8") as fh:
                            committed = _decode_json(fh.read()) == state
                        try:
                            if not os.path.exists(tmp):
                                if committed:
                                    # Recompute after replacement: a retargeted
                                    # junction must not receive this entry's receipt.
                                    aliases = self._entry_aliases(path, *named_paths)
                                    for named in aliases:
                                        self._check_saved_state(state, named)
                                    self._issue_receipts(aliases, generation, self._state_digest(state))
                                    # Keep the established post-CAS fault points.
                                    self._saved_generations[path] = generation
                                    self._observed_state_paths = self._observed_state_paths | aliases
                        finally:
                            # Receipt faults still escape through save's disk reread.
                            if not os.path.exists(tmp):
                                if committed:
                                    # Rejoin even when a finite receipt fault
                                    # interrupted the first bookkeeping attempt.
                                    aliases = self._entry_aliases(path, *named_paths)
                                    for named in aliases:
                                        self._check_saved_state(state, named)
                                    self._issue_receipts(aliases, generation, self._state_digest(state))
                                    self._saved_generations.update(dict.fromkeys(aliases, generation))
                                    self._observed_state_paths = self._observed_state_paths | aliases
                finally:
                    if os.path.exists(tmp):
                        os.unlink(tmp)
        except BaseException:
            if not export:
                try:
                    self.reconcile_from_disk(path)
                finally:
                    self.reconcile_from_disk(path)
            raise

    @contextmanager
    def saved_current(self, path: str | None):
        """Reaffirm a saved generation and hold its lock through publication/reply."""
        if path is None:
            yield
            return
        path = self._state_key(path)
        self._initial_absence(path)
        with _state_lock(path):
            def check():
                if self._initial_absence(path):
                    return
                with open(path, encoding="utf-8") as fh:
                    state = _decode_json(fh.read())
                self._check_saved_state(state, path)
                type(self)._from_state(state, path)
                generation = state.get("generation", 0)
                if (type(generation) is not int or generation < 0
                        or generation != self._saved_generations.get(path)):
                    raise SupersededEvidenceError("Saved evidence changed; reload before relying on it.")

            check()
            yield
            # A reply builder/serializer may re-enter host code. Re-read even
            # while holding the lock before reaffirming its captured generation.
            check()

    @classmethod
    def load(cls, path: str) -> tuple["Library", dict[str, ConcreteDomain]]:
        with open(path, encoding="utf-8") as fh:
            try:
                state = _decode_json(fh.read())
            except (RecursionError, MemoryError):
                raise json.JSONDecodeError("a JSON record exceeds decoder limits", "", 0) from None
        return cls._from_state(state, path)

    @classmethod
    def _from_state(cls, state: dict[str, Any], path: str) -> tuple["Library", dict[str, ConcreteDomain]]:
        """Decode one already-read state for explicit loads and disk self-heal."""
        if not isinstance(state, dict):
            raise ValueError("invalid saved library state")
        if "library" not in state:
            raise SavedLibraryCorruptError("Saved library missing")
        generation = state.get("generation", 0)
        if type(generation) is not int or generation < 0:
            raise SavedLibraryCorruptError("invalid saved library generation")
        if type(state.get("version")) is not int or state.get("version") != 1:
            raise ValueError(f"unsupported state version "
                             f"{state.get('version')!r}; expected 1")
        lib_s = state["library"]
        if not isinstance(lib_s, dict):
            raise ValueError("invalid saved library fields")
        for name in ("mu", "kappa"):
            if type(lib_s.get(name)) not in (int, float) or not math.isfinite(lib_s[name]):
                raise ValueError("invalid saved evaluator settings")
        if type(lib_s.get("k_permutations", 12)) is not int or lib_s.get("k_permutations", 12) < 1:
            raise ValueError("invalid saved permutation count")
        if type(lib_s.get("counter")) is not int or lib_s["counter"] < 0:
            raise ValueError("invalid saved library counter")
        counts = lib_s.get("evals_per_domain", {})
        if not isinstance(counts, dict) or any(
                not isinstance(name, str) or type(count) is not int or count < 0
                for name, count in counts.items()):
            raise ValueError("invalid saved evaluation counters")
        if not isinstance(lib_s.get("entries"), list):
            raise ValueError("invalid saved entries")
        lib = cls(mu=lib_s["mu"], kappa=lib_s["kappa"],
                  k_permutations=lib_s.get("k_permutations", 12))
        key = lib._state_key(path)
        lib._check_saved_state(state, key)
        lib._observed_state_paths = {key}
        lib._issue_receipts({key}, generation, cls._state_digest(state))
        lib._loaded_from_disk = True
        lib._generation = generation
        lib._structure_generation = generation
        lib._counter = lib_s["counter"]
        lib._evals_per_domain = dict(lib_s.get("evals_per_domain", {}))
        for ed in lib_s["entries"]:
            e = LibraryEntry.from_dict(ed)
            if (not isinstance(e.entry_id, str) or not e.entry_id
                    or e.entry_id in lib.entries or not isinstance(e.spec, dict)
                    or not isinstance(e.domain_name, str)
                    or not isinstance(e.status, str)
                    or e.status not in {"verified", TOP_STATUS, "provisional", "degenerate", "rejected"}
                    or type(e.trace_len) is not int or e.trace_len < 0
                    or any(not isinstance(value, dict) for value in (e.gate, e.replay, e.robust, e.mdl))
                    or any(type(value) not in (int, float) or not math.isfinite(value)
                           for value in (e.blp_score, e.created))
                    or any(not isinstance(value, str) for value in (e.notes, e.spec_hash, e.evidence_key))
                    or any(value is not None and not isinstance(value, str) for value in (e.parent, e.superseded_by))
                    or e.parent == e.entry_id or e.superseded_by == e.entry_id):
                raise ValueError("invalid saved entry fields or lineage")
            suffix = e.entry_id.rsplit("-", 1)[-1]
            if suffix.isdecimal() and int(suffix) > lib._counter:
                raise ValueError("saved counter precedes an existing entry")
            if e.status == "verified":  # the top status's name before the rename
                e.status = TOP_STATUS  # and, like every loaded entry, untrusted below
            lib.entries[e.entry_id] = e
            lib.loaded_unverified.add(e.entry_id)
            # Spec drift guard: state files written under older limits must
            # not smuggle specs past current validation. Invalid entries are
            # kept for provenance but flagged; diagnose surfaces them.
            try:
                from_spec(e.spec)
            except SpecError:
                lib.invalid_specs.append(e.entry_id)
        domains: dict[str, ConcreteDomain] = {}
        if not isinstance(state.get("domains", {}), dict):
            raise ValueError("invalid saved domains")
        for name, ds in state.get("domains", {}).items():
            if (not isinstance(ds, dict) or not isinstance(ds.get("params"), dict)
                    or not isinstance(ds.get("records"), list)
                    or not isinstance(ds.get("objective_name"), str)
                    or type(ds.get("maximise")) is not bool
                    or (ds.get("budget") is not None
                        and (type(ds["budget"]) is not int or ds["budget"] < 0))):
                raise ValueError("invalid saved domain fields")
            for param in ds["params"].values():
                if (not isinstance(param, dict) or not isinstance(param.get("kind"), str)
                        or param["kind"] not in {"float", "int", "categorical"}
                        or any(value is not None and (type(value) not in (int, float) or not math.isfinite(value))
                               for value in (param.get("low"), param.get("high")))
                        or (param.get("choices") is not None and not isinstance(param["choices"], list))):
                    raise ValueError("invalid saved parameter fields")
            for record in ds["records"]:
                if (not isinstance(record, dict) or not isinstance(record.get("config"), dict)
                        or type(record.get("objective")) not in (int, float)):
                    raise ValueError("invalid saved trace fields")
            params = {p: ParamSpec(name=p, kind=v["kind"], low=v["low"],
                                   high=v["high"],
                                   choices=tuple(v["choices"]) if v["choices"] else None)
                      for p, v in ds["params"].items()}
            recs = [Record(config=r["config"], objective=r["objective"], index=i)
                    for i, r in enumerate(ds["records"])]
            domains[name] = ConcreteDomain(
                params=params, records=recs,
                objective_name=ds["objective_name"],
                maximise=ds["maximise"], budget=ds.get("budget"), name=name)
        lib.domains = domains
        return lib, domains
