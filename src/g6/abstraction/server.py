# SPDX-License-Identifier: Apache-2.0
"""MCP server: the reflective abstraction harness, production surface.

Tools for the outer-loop agent:

  load_dataset / describe_domain / list_combinators
  propose_abstraction     [[spec]] with validated denotation + soundness gate
  evaluate_abstraction    gate + replay + bootstrap permutations + MDL ->
                          robust (BLP) score, status in
                          {checked, provisional, degenerate, rejected}
  find_counterexamples / refine_abstraction (CEGAR)
  leaderboard             ranked, status-first
  advise_pruning          GUARDED: status, staleness, and support-distance
                          guards can force prune=False with stated reasons
  record_evaluation       active-mode trace append (axiom A0)
  revalidate              re-evaluate an entry's spec on the current trace
  lift_abstraction        Lift functor to the meta-domain
  diagnose                self-debugging audit: the harness examines its own
                          verification decisions and returns findings with
                          machine-actionable remediations
  save_state / load_state persistence (also autosaves when
                          ABSTRACTION_MCP_STATE is set)

The file tools (load_dataset, save_state, load_state) read or write a file on
this machine, so they are refused unless the person who runs the server lists
them (``abstraction.load_dataset``, ...) or ``abstraction`` in
``G6_MCP_SENSITIVE``, as g6-mcp's sensitive ops are, and every path they take,
and ``ABSTRACTION_MCP_STATE``, must resolve inside the directory that person
names in ``ABSTRACTION_MCP_DIR``. The agent can set neither: the server reads
both from its own environment.

Run: python -P -m g6.abstraction.server  (stdio transport; -P keeps the folder it starts in, a project's, off the
import path, so the project's own packages never replace G6's)
"""
from __future__ import annotations

from g6.core.decoder_limits import json_value as _decode_json

import inspect
import json
import logging
import math
import os
import threading
import uuid
from collections.abc import MutableMapping
from contextvars import ContextVar
from copy import deepcopy
from functools import wraps
from pathlib import Path
from typing import Any, Callable

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp import server as _sdk

from .abstractions import COMBINATORS, SpecError, from_spec
from .cegar import (find_counterexamples as _find_cexs, refine_until,
                    tighten_until)
from .diagnostics import diagnose as _diagnose
from .domain import ConcreteDomain
from .g6_adapter import attach_abstraction_envelope
from .gate import run_gate
from .library import Library, STALE_WARN, SavedLibraryCorruptError, StatePathDirectoryError, SupersededEvidenceError
from .pruning import advise_pruning as _advise

# The mcp SDK's FastMCP builds its settings with env_file=".env", read from the folder the server starts in, which is
# the project's, whatever FASTMCP_ENV_FILE says (the security review of W1-W5, F3): this server reads no such file.
# FASTMCP_* variables in the person's own environment are read as before.
_sdk.Settings.model_config["env_file"] = None

mcp = FastMCP(
    "abstraction-harness",
    instructions=(
        "A reflective abstraction-engineering harness with self-debugging. "
        "Workflow: load_dataset -> describe_domain -> list_combinators -> "
        "propose_abstraction (iterate on gate feedback) -> "
        "evaluate_abstraction -> refine_abstraction (CEGAR) -> leaderboard. "
        "Run diagnose regularly: it audits the harness's own verification "
        "decisions (inert mechanisms, staleness, winner's curse, "
        "miscalibration) and returns remediations as concrete next tool "
        "calls. Use advise_pruning (guarded) on fresh candidates, "
        "record_evaluation to feed results back, revalidate when entries go "
        "stale, and lift_abstraction to reuse trace-generic mechanisms on "
        "the search over abstractions itself."),
)


def _tool():
    """``mcp.tool()``, described by the function's cleaned docstring: from Python 3.13 the compiler strips a
    docstring's shared indentation, so the raw docstring would show an agent other text on 3.13 than on 3.12."""
    def register(fn):
        @wraps(fn)
        def guarded(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except Exception as exc:
                return _failure_reply(fn.__name__, exc)

        return mcp.tool(description=inspect.cleandoc(fn.__doc__ or ""))(guarded)
    return register

_library = Library()


class _DomainView:
    """A Python host's retained domain handle follows atomic trace appends.

    The publication itself contains concrete, unmodified domain snapshots.
    Replacement/restore ends a handle's lineage; MCP reads the snapshots.
    """

    def __init__(self, library, domain):
        self.library = library
        self.domain = domain
        self.origin = getattr(domain, "_trace_origin", domain)

    def _current(self):
        current = self.library.domains.get(self.domain.name)
        if current is not None and getattr(current, "_trace_origin", current) is self.origin:
            return current
        return self.domain

    def __getattr__(self, name):
        return getattr(self._current(), name)

    def __deepcopy__(self, memo):
        return deepcopy(self._current(), memo)


class _LiveDomains(MutableMapping):
    """Compatibility view; domains live in the library's single publication."""

    def __init__(self):
        self.views = {}
        self.owner = _library

    def __getitem__(self, name):
        if self.owner is not _library:
            self.views.clear()
            self.owner = _library
        domain = _library.domains[name]
        view = self.views.get(name)
        if view is None or view.origin is not getattr(domain, "_trace_origin", domain):
            view = self.views[name] = _DomainView(_library, domain)
        return view

    def __setitem__(self, name, value):
        _library.domains = {**_library.domains, name: value}

    def __delitem__(self, name):
        domains = dict(_library.domains)
        del domains[name]
        _library.domains = domains
        self.views.pop(name, None)

    def __iter__(self):
        return iter(_library.domains)

    def __len__(self):
        return len(_library.domains)


_domains = _LiveDomains()


def _adopt_domains():
    """Accept a Python host's explicit replacement before taking an operation.

    MCP never replaces this compatibility view: all its writes are staged.
    """
    global _domains
    if not isinstance(_domains, _LiveDomains):
        _library.domains = dict(_domains)
        _domains = _LiveDomains()


_commit_lock = threading.RLock()
_autosave_committed = ContextVar("abstraction_autosave_committed", default=False)

#: The directory the person who runs the server declares; every file path is read inside it.
DIR_ENV = "ABSTRACTION_MCP_DIR"
#: The state file loaded at start and saved as tools change the state, inside ``DIR_ENV``.
STATE_ENV = "ABSTRACTION_MCP_STATE"
FILE_TOOLS = ("load_dataset", "save_state", "load_state")
DENIED = "G6_E_SENSITIVE_COMPONENT_DENIED"
PATH_REFUSED = "G6_E_ABSTRACTION_PATH_REFUSED"
NOT_TIGHTENED = "G6_E_ABSTRACTION_NOT_TIGHTENED"
LIBRARY_CORRUPT = "G6_E_LIBRARY_CORRUPT"
#: The setting g6-mcp reads (``g6.mcp.SENSITIVE_ENV``). A component may not import g6.mcp, the surface above the
#: components, so it is parsed here by the same rule; a test keeps the two in step.
SENSITIVE_ENV = "G6_MCP_SENSITIVE"


def _allowed_sensitive() -> frozenset[str]:
    """The names listed in ``G6_MCP_SENSITIVE``, as ``g6.mcp.allowed_sensitive`` reads them: comma-separated
    components or ``component.op``, no wildcard, read from the server's own environment."""
    raw = os.environ.get(SENSITIVE_ENV, "")
    return frozenset(name.strip() for name in raw.split(",") if name.strip())


class FileRefused(ValueError):
    """A file tool or path the person running the server has not allowed, with its ``G6_E_*`` code."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(f"[{code}] {reason}")
        self.code = code


def _inside_dir(path: str) -> str:
    """``path`` resolved inside the declared directory (a relative path is read from it), or ``FileRefused``."""
    root = os.environ.get(DIR_ENV, "").strip()
    if not root:
        raise FileRefused(PATH_REFUSED, f"no state directory is declared: the person who runs this server names "
                                        f"one in {DIR_ENV}, and every file path must lie inside it")
    base = Path(root).resolve()
    named = os.path.abspath(os.path.join(root, path))
    target = Path(named).resolve()  # Follow links for containment, not evidence identity.
    if not target.is_relative_to(base):
        raise FileRefused(PATH_REFUSED, f"{path!r} is outside the state directory {DIR_ENV} declares; give a path "
                                        "inside it")
    try:
        return _library._state_key(named)
    except ValueError:
        raise FileRefused(PATH_REFUSED, "Ambiguous state file spelling; use an ordinary file name.") from None


def _file_path(tool: str, path: str) -> str:
    """The path a file tool may use: the tool allowed by the person who runs the server, the path inside the dir."""
    allow = _allowed_sensitive()
    if "abstraction" not in allow and f"abstraction.{tool}" not in allow:
        raise FileRefused(DENIED, f"{tool} reads or writes a file on this machine. Only the person who runs this "
                                  f"server can allow it, by adding abstraction.{tool} (or abstraction) to "
                                  f"{SENSITIVE_ENV} where the server is registered.")
    return _inside_dir(path)


def _state_path() -> str | None:
    """``ABSTRACTION_MCP_STATE`` inside the declared directory, ``None`` when it is unset, or ``FileRefused``."""
    name = os.environ.get(STATE_ENV, "").strip()
    return _inside_dir(name) if name else None


def _refused(exc: FileRefused, operation: str) -> str:
    return _guarded_reply(operation, lambda: {
        "error": str(exc), "code": exc.code, "completion_state": "blocked-escalated"})


def _autoload() -> None:
    """Load the state file at start. A state file outside the declared directory stops the server starting."""
    path = _state_path()
    if path:
        try:
            key = _library._state_key(path)
            if not _library._initial_absence(key):
                _commit(_Operation(), target=path, restore=Library.load(path))
            else:
                _library.refresh_from_disk(path)
        except SupersededEvidenceError:
            # _Operation already healed the facade. Keep that successor and
            # its loaded/unverified status; startup must still reach transport.
            logging.getLogger(__name__).warning(
                "[%s] Saved evidence was superseded; serving the healed successor. "
                "Revalidate before relying on it.", NOT_TIGHTENED)
        except (Exception, KeyboardInterrupt):
            # Malformed saved evidence must not remove the MCP recovery surface.
            # Reread even after an interrupted restore; unreadable entries are
            # quarantined and every affected tool returns the full refusal.
            try:
                _library.reconcile_from_disk(path)
            except (Exception, KeyboardInterrupt):
                _library.reconcile_from_disk(path)
            logging.getLogger(__name__).warning(
                "[%s] Saved evidence is unavailable; serving blocked replies.", NOT_TIGHTENED)


def _autosave() -> str | None:
    """Direct calls commit; a commit's notification has already saved its state.

    Retain the post-publication instrumentation boundary with no library lock
    held. A writer started there is a new operation, checked again at reply time.
    """
    if _autosave_committed.get():
        return None
    _commit()
    return None


def _read_library() -> tuple[Library, Library]:
    """Heal first, then retain exactly one publication for an entire reply."""
    with _commit_lock:
        _adopt_domains()
        library = _library
        library.refresh_from_disk(_state_path())
        if library._disk_error is not None:
            raise ValueError(library._disk_error)
        return library, library.snapshot()


def _read_reply(name: str, build: Callable[[Library], dict[str, Any]], *,
                snapshot: tuple[Library, Library] | None = None,
                rebuild: bool = True, path: str | None = None, export: bool = False,
                pending_load: _Operation | None = None) -> str:
    """Build on one snapshot; retry once, then explicitly withdraw stale evidence."""
    library, view = snapshot if snapshot is not None else _read_library()
    for attempt in range(2):
        def guarded_build():
            try:
                payload = {**build(view), "generation_used": view._generation}
                if view._disk_error is not None:
                    return _evidence_blocked(
                        name, payload, "Saved evidence is unavailable; repair the state file before retrying.")
                if (view.loaded_unverified or view._loaded_from_disk) and "completion_state" not in payload:
                    # Readable restored evidence is served with a caveat. This
                    # labels the read, without reaffirming any entry's verdict
                    # or upgrading an existing refusal (e.g. superseded work).
                    ids = uuid.uuid4().hex[:12]
                    payload = {
                        **payload, "request_id": ids, "run_id": ids,
                        "completion_state": "qualified-draft", "reliability_status": "amber",
                        "warning_card": {"code": NOT_TIGHTENED, "module_status": "",
                                         "message": "Saved evidence was reloaded; revalidate before relying on it."},
                        "evidence": {"source": "g6.abstraction.library", "entry_id": None,
                                     "module_status": "", "oracle_strength": ""},
                        "verification_report": {"component": "abstraction", "operation": name,
                                                "module_status": ""},
                        "human_review_required": True, "claims_ledger": {}, "grounding_quality": {},
                    }
                return payload
            except Exception as exc:
                return _evidence_blocked(name, {"error": _exception_text(exc)},
                                         "Evidence unavailable; revalidate before relying on it.")

        result = _guarded_reply(name, guarded_build)
        with _commit_lock:
            reply_path = _state_path() if export else (path if path is not None else _state_path())
            if pending_load is None:
                library.refresh_from_disk(reply_path)
            current = False
            try:
                # Re-read the captured generation AFTER building/serializing.
                # Hold the durable lock through the final return decision so
                # another process cannot publish between check and decision.
                # The export receipt must still be current, but only the active
                # file may refresh or reconcile live evidence, including faults.
                with view.saved_current(reply_path):
                    export_path = path if export and os.path.normcase(path) != os.path.normcase(reply_path or "") else None
                    if (export_path and reply_path
                            and view._state_key(export_path) in view._entry_aliases(reply_path, export_path)):
                        # Joined spellings share the sibling lock already held.
                        # Locking it again through a junction conflicts with our
                        # own handle on Windows, including on a true first run.
                        export_path = None
                    with view.saved_current(export_path):
                        expected = view._publication if pending_load is None else pending_load.pending_load
                        if library is _library and library._publication is expected:
                            current = True
            except SupersededEvidenceError:
                pass
            finally:
                # Also covers a failure acquiring or releasing the final lock.
                # Reconciliation retains trust only for the identical record.
                if reply_path and pending_load is None:
                    try:
                        library.reconcile_from_disk(reply_path)
                    finally:
                        library.reconcile_from_disk(reply_path)
            expected = view._publication if pending_load is None else pending_load.pending_load
            if current and library._publication is expected:
                if pending_load is not None:
                    # A read-only restore has no durable commit to recover.
                    # Publish only after serialization AND both lock exits pass.
                    # A guarded serializer fallback is a refusal, not a load.
                    if "loaded" not in _decode_json(result):
                        return result
                    view._merge_evidence(library)
                    library.mu, library.kappa = view.mu, view.kappa
                    library.k_permutations = view.k_permutations
                    library._publication = view._publication
                    library._retained_disk_error = None
                    return result
                if library._disk_error is None:
                    return result
        if not rebuild:
            return _superseded_reply(name, view._generation)
        if not attempt:
            library, view = _read_library()
    return _superseded_reply(name, view._generation)


def _superseded_reply(name: str, generation: int, entry_id: str | None = None) -> str:
    message = "The reply's publication was superseded; revalidate before use."
    if entry_id is None:
        return _blocked_reply(name, {"generation_used": generation, "superseded": True}, message)

    def build(view):
        entry = view.entries.get(entry_id)
        # Rebuild from this publication alone. The operation's old work payload
        # cannot accompany a newer entry, but its id remains useful for recovery.
        return _evidence_blocked(name, {
            "generation_used": view._generation, "superseded": True,
            "superseded_generation": generation,
            "new_entry": entry.to_dict() if entry is not None else None}, message)

    return _read_reply(name, build)


class _Operation:
    """An operation's read snapshot and private publication candidate."""

    def __init__(self, *, load_path: str | None = None) -> None:
        with _commit_lock:
            _adopt_domains()
            self.library = _library
            with self.library._lock:
                if load_path is not None:
                    self.library._initial_absence(self.library._state_key(load_path))
                # Explicit restore reads its requested source before consulting
                # autosave. A damaged active file must leave this door usable.
                if load_path is None and self.library.refresh_from_disk(_state_path()):
                    raise SupersededEvidenceError("Saved evidence was reloaded; retry on the current publication.")
                if self.library._disk_error is not None and load_path is None:
                    raise ValueError(self.library._disk_error)
                self.generation = self.library._generation
                self.structure_generation = self.library._structure_generation
                self.sources = dict(self.library.domains)
                self.observed = deepcopy(self.library.domains)
                self.domains = dict(self.library.domains)
                self.staged = self.library.fork()
        self.trace_update: tuple[ConcreteDomain, ConcreteDomain] | None = None
        self.path: str | None = None
        self.pending_load = None
        self.defer_load = False

    def evaluate(self, abstraction, domain, **kwargs):
        # Call the real instance boundary (including host instrumentation), but
        # ask it to evaluate privately. No entry, counter or successor is live yet.
        live_source = self.sources.get(domain.name) is domain
        prepared = self.library.evaluate(abstraction, domain, publish=False,
                                         read_current=live_source, **kwargs)
        self.staged = prepared.library
        self.generation = prepared.generation
        if live_source:
            # Trace appends completed before the first evaluation read are part
            # of its evidence. Later appends are caught by the revision CAS and
            # the domain-content check. Domain/lineage changes never rebase.
            self.observed[domain.name] = prepared.domain
            self.sources[domain.name] = prepared.source
            self.domains[domain.name] = prepared.source
        return prepared.entry


def _commit(operation: _Operation | None = None, *, target: str | None = None,
            restore: tuple[Library, dict[str, ConcreteDomain]] | None = None,
            prepare: Callable[[_Operation], None] | None = None, export: bool = False) -> _Operation:
    """The sole server publication point, after all preparation/evaluation.

    Validate the read revision, domain identities and evaluated trace before
    any saved or live state changes. Persistence CAS precedes live publication,
    so a stale independent server cannot publish even locally on a failed save.
    """
    path = target if target is not None else _state_path()
    authority = _state_path() if export or restore is not None else path
    with _commit_lock:
        # Short writers (trace append and explicit autosave) take their snapshot
        # here so evaluation cannot interleave between their read and CAS.
        if operation is None:
            operation = _Operation()
        try:
            _commit_locked(operation, path, restore, prepare, export=export)
        finally:
            # A refused candidate's reads still establish evidence about its
            # target, including a record which could not be decoded at all.
            with operation.library._lock:
                # Refused candidates contribute observations, never uncommitted
                # receipts. Every receipt batch was already versioned at issue.
                for observed in operation.staged._observed_state_paths:
                    operation.library._observe_path(observed)
                # A floor raised by an issued receipt survives a refused
                # candidate and cannot be lost with its versioned evidence.
                operation.library._raise_floors(operation.staged._receipt_floors)
            if authority and operation.pending_load is None:
                # The receipt and the inner recovery are both interruptible.
                # Before releasing the facade, reread every field from disk,
                # even if an inner recovery swallowed its own finite fault.
                # An identical durable publication retains identity and trust.
                try:
                    operation.library.reconcile_from_disk(authority)
                finally:
                    operation.library.reconcile_from_disk(authority)
    if target is None and restore is None:
        token = _autosave_committed.set(True)
        try:
            _autosave()
        finally:
            _autosave_committed.reset(token)
    return operation


def _commit_locked(operation, path, restore, prepare, *, export=False):
    """Commit with the server lock held; notify only after releasing both locks."""
    library = operation.library
    authority = _state_path() if export or restore is not None else path
    try:
        with library._lock:
            if path and os.path.isdir(path):
                raise StatePathDirectoryError("The state path is a directory; choose a state file path.")
            if export and path and authority and library._entry_relation(path, authority) is None:
                raise SupersededEvidenceError(
                    "The export target may be the active entry; its folder cannot be confirmed.")
            if restore is None and library.refresh_from_disk(authority):
                raise SupersededEvidenceError("Saved evidence was reloaded before publication; retry the operation.")
            if (library is not _library or operation.generation != library._generation
                    or operation.structure_generation != library._structure_generation
                    or operation.sources.keys() != library.domains.keys()
                    or any(library.domains[name] is not source or source != operation.observed[name]
                           for name, source in operation.sources.items())):
                raise SupersededEvidenceError("Evidence changed before publication; revalidate the current entry.")
            if restore is not None:
                # A new publication invalidates outstanding work even when the
                # loaded revision has the same ids. Keep the facade's path tokens.
                restored, domains = restore
                restored.domains = domains
                source = next(iter(restored._saved_generations))
                # Validate the exact requested record against this facade's
                # path-specific high-water marks before any restore write.
                with open(source, encoding="utf-8") as fh:
                    state = _decode_json(fh.read())
                library._check_saved_state(state, source)
                if restored._saved_digests[source] != Library._state_digest(state):
                    if state.get("generation", 0) <= restored._saved_generations[source]:
                        # The decoded source is already an observed path receipt,
                        # even on a fresh facade. Recovery must not reinterpret
                        # an equal-generation replacement as an unseen import.
                        library._issue_receipts(
                            {source}, restored._saved_generations[source], restored._saved_digests[source])
                        library._check_saved_state(state, source)
                    # A public load callback may have raced a newer disk save.
                    library.refresh_from_disk(source)
                    raise SupersededEvidenceError("Restore source changed after decoding; retry the load.")
                # A load follows the source's current record under every held
                # spelling of that file, retaining independent paths' evidence.
                fresh_legacy = not library._saved_generations and state.get("generation", 0) == 0
                tokens, digests = library._refreshed_receipts(state, source)
                restored._saved_generations = tokens
                restored._saved_digests = digests
                restored._merge_evidence(library)
                operation.staged = restored
                operation.domains = domains
                target_key = library._state_key(path) if path else None
                reading_current = target_key is None or target_key == source
                if not reading_current and os.path.exists(path):
                    try:
                        with open(path, encoding="utf-8") as fh:
                            active_state = _decode_json(fh.read())
                        active, active_domains = Library._from_state(active_state, path)
                        library._check_saved_state(active_state, target_key)
                    except (ValueError, TypeError, KeyError, AttributeError):
                        # Only the explicit backup-content write below can repair
                        # corrupt active bytes, at a strictly newer generation.
                        pass
                    else:
                        if active.to_state(active_domains) == restored.to_state(domains):
                            # An identical-content import performs no disk write.
                            # Bind both paths without manufacturing a generation.
                            restored._issue_receipts(
                                {target_key}, active._saved_generations[target_key], active._saved_digests[target_key])
                            if (target_key in library._entry_aliases(source)
                                    and active._saved_generations[target_key] == library._saved_generations.get(target_key)
                                    and library._disk_error is None
                                    and library.to_state(library.domains) == restored.to_state(domains)):
                                # Another spelling of our exact current record
                                # does not import new evidence. Retain only the
                                # trust already held in this live publication;
                                # followed or restored evidence stays unverified.
                                restored.loaded_unverified = set(library.loaded_unverified)
                                restored._loaded_from_disk = library._loaded_from_disk
                            reading_current = True
                if reading_current:
                    # Loading the current file (including a fresh legacy import)
                    # is a read, not a rollback or a backup-content restore.
                    restored._generation = max(library._generation + 1, restored._generation)
                    if fresh_legacy:
                        restored._generation = 0
                    restored._structure_generation = library._structure_generation + 1
                    restored._merge_evidence(library)
                    if operation.defer_load:
                        operation.pending_load = library._publication
                    else:
                        library.mu, library.kappa = restored.mu, restored.kappa
                        library.k_permutations = restored.k_permutations
                        library._publication = restored._publication
                        library._retained_disk_error = None
                    operation.path = path
                    return operation
            if prepare is not None:
                prepare(operation)
            staged = operation.staged
            staged._generation = library._generation + 1
            staged._structure_generation = library._structure_generation + (operation.trace_update is None)
            staged.domains = operation.domains
            # Build the complete candidate BEFORE the disk CAS. save() only fills
            # its private durable-token dictionary; it never changes the snapshot.
            candidate = staged
            # Refused doors advance the independent evidence revision. Union
            # their receipts and observations before any candidate disk CAS.
            candidate._merge_evidence(library)
            write_path = path
            named_paths = ()
            if export and path and authority:
                named_key = library._state_key(path)
                aliases_active = named_key in candidate._entry_aliases(authority, path)
                if aliases_active:
                    # Named spellings have separate evidence, but an export to
                    # the active file must obey its existing CAS receipt. Never
                    # let a junction spelling bypass a concurrent active write.
                    candidate._initial_absence(named_key)
                    if named_key != library._state_key(authority):
                        # Hold the requested spelling even on first run, so
                        # save's locked joins can issue its own entry receipt.
                        candidate._observe_path(named_key)
                    write_path = authority
                    named_paths = (path,)
            key = library._state_key(write_path) if write_path else None
            known = library._saved_generations.get(key)
            staged = library
            try:
                try:
                    if path:
                        if restore is not None:
                            candidate.save(path, operation.domains, restore=True)
                        elif export and os.path.normcase(write_path) != os.path.normcase(authority or ""):
                            candidate.save(path, operation.domains, export=True, active_path=authority)
                        else:
                            candidate.save(write_path, operation.domains, named_paths=named_paths)
                    else:
                        staged = candidate
                    operation.path = path
                finally:
                    if path:
                        # A save wrapper can interrupt after the real CAS returned.
                        # A losing CAS leaves its token unchanged and publishes nothing.
                        if candidate._saved_generations.get(key) != known:
                            staged = candidate
            finally:
                try:
                    # Disk is the commit point. Finish the swap on ANY exception,
                    # including a fault while selecting the committed candidate.
                    if staged is candidate:
                        candidate._merge_evidence(library)
                    library._publication = staged._publication
                    if staged is candidate:
                        library._retained_disk_error = None
                    if restore is not None and staged is candidate:
                        library.mu, library.kappa = candidate.mu, candidate.kappa
                        library.k_permutations = candidate.k_permutations
                finally:
                    # A finite fault can hit token bookkeeping or the swap itself.
                    # save() finalizes its durable receipt on ANY exception. Use
                    # that receipt to finish publication without I/O or healing
                    # on a losing CAS (whose token is unchanged).
                    if (path and candidate._saved_generations.get(key) != known
                            and library._publication is not candidate._publication):
                        candidate._merge_evidence(library)
                        library._publication = candidate._publication
                        library._retained_disk_error = None
        return operation
    except BaseException:
        # The swap's finally can itself fail, including a second finite fault.
        # Never infer publication from a receipt: reread the durable authority.
        if authority:
            try:
                library.reconcile_from_disk(authority)
            finally:
                library.reconcile_from_disk(authority)
        raise


def _committed_reply(operation: _Operation, name: str, entry: Any, payload: dict[str, Any]) -> str:
    """Reaffirm only the revision that actually committed, including at reply time."""
    library = operation.library
    try:
        result = None
        try:
            with _commit_lock, library._lock:
                library.refresh_from_disk(operation.path)
                view = library.snapshot()
                if (library is _library and view._publication is operation.staged._publication
                        and entry.superseded_by is None and view._disk_error is None):
                    with library.saved_current(operation.path):
                        if entry.entry_id in view.loaded_unverified:
                            result = _blocked_reply(
                                name, {**payload, "generation_used": view._generation},
                                "Saved evidence was reloaded; revalidate before relying on it.")
                        else:
                            result = _guarded_reply(name, lambda: _verdict(
                                name, entry, {**payload, "generation_used": view._generation}))
        finally:
            # The finally covers lock acquisition as well as its body/exit.
            if operation.path:
                try:
                    library.reconcile_from_disk(operation.path)
                finally:
                    library.reconcile_from_disk(operation.path)
        if (result is not None and library is _library and library._publication is view._publication
                and library._disk_error is None):
            return result
        return _superseded_reply(name, operation.staged._generation, entry.entry_id)
    except (Exception, KeyboardInterrupt) as exc:
        return _failure_reply(name, exc)


def _dom(name: str, library: Library | None = None) -> ConcreteDomain:
    if library is None:
        _, library = _read_library()
    if name not in library.domains:
        raise ValueError(f"unknown domain {name!r}; loaded: {list(library.domains)}")
    return library.domains[name]


def _j(obj: Any) -> str:
    return json.dumps(obj, indent=2, default=str)


def _err(exc: Exception, operation: str) -> str:
    return _failure_reply(operation, exc)


def _verdict(operation: str, entry: Any, reply: dict[str, Any]) -> dict[str, Any]:
    """``reply`` with the G6 envelope of ``entry``'s verdict added (``g6_adapter``: ``checked`` and ``provisional``
    are ``qualified-draft``, anything else ``blocked-escalated``, never ``verified``). Every field of ``reply`` is kept
    as it was: the envelope's field names are not among them."""
    ids = uuid.uuid4().hex[:12]
    return attach_abstraction_envelope(operation, entry, reply, request_id=ids, run_id=ids)


def _evidence_blocked(operation: str, payload: dict[str, Any], message: str) -> dict[str, Any]:
    """A failed attempt has no entry evidence to reaffirm."""
    try:
        reply = _verdict(operation, None, payload)
        reply["warning_card"] = {**reply["warning_card"], "code": NOT_TIGHTENED, "message": message}
        reply.setdefault("new_entry", None)
        return reply
    except (Exception, KeyboardInterrupt):
        return _MINIMAL_BLOCKED.get(operation, _MINIMAL_BLOCKED["tighten_abstraction"])


def _tightening_blocked(payload: dict[str, Any], message: str) -> dict[str, Any]:
    return _evidence_blocked("tighten_abstraction", payload, message)


# Construct at module load, independently of the full verdict builder. The
# exception path only selects a serialization-safe literal. Shutdown exceptions
# deliberately propagate: neither boundary catches BaseException.
_MINIMAL_BLOCKED = {
    name: {
        "request_id": "abstraction-fallback", "run_id": "abstraction-fallback",
        "completion_state": "blocked-escalated", "reliability_status": "red",
        "warning_card": {"code": NOT_TIGHTENED, "message": "Evidence unavailable; revalidate before use.",
                         "module_status": ""},
        "evidence": {"source": "g6.abstraction.library", "entry_id": None, "module_status": ""},
        "verification_report": {"component": "abstraction", "operation": name, "module_status": ""},
        "human_review_required": True, "claims_ledger": {}, "grounding_quality": {}, "new_entry": None,
    }
    for name in ("evaluate_abstraction", "refine_abstraction", "revalidate", "lift_abstraction",
                 "tighten_abstraction", "load_dataset", "record_evaluation", "save_state", "load_state",
                 "describe_domain", "propose_abstraction", "find_counterexamples", "advise_pruning",
                 "self_debug", "diagnose", "leaderboard", "list_combinators")
}
_MINIMAL_BLOCKED_JSON = {name: json.dumps(reply) for name, reply in _MINIMAL_BLOCKED.items()}


def _exception_text(exc: Exception | KeyboardInterrupt) -> str:
    """OS diagnostics name only basenames, including two-path failures."""
    if isinstance(exc, OSError):
        names = [os.path.basename(os.fsdecode(name)) for name in (exc.filename, exc.filename2) if name]
        detail = "State file operation failed"
        if exc.errno is not None:
            detail += f" (errno {exc.errno})"
        if names:
            detail += ": " + ", ".join(repr(name) for name in names)
        return f"{type(exc).__name__}: {detail}"
    return f"{type(exc).__name__}: {exc}"


def _failure_reply(operation: str, exc: Exception | KeyboardInterrupt) -> str:
    """Formatting the exception and serializing the refusal can fail too."""
    if isinstance(exc, (SavedLibraryCorruptError, StatePathDirectoryError)):
        # Keep the historical diagnostic text, while making the refusal's cause
        # machine-readable. Never mutate the shared ordinary-refusal fallback.
        message = "Saved library state cannot be trusted; repair or restore the current state file before retrying."
        code = LIBRARY_CORRUPT
        if isinstance(exc, StatePathDirectoryError):
            code = PATH_REFUSED
            message = "The state path is a directory; choose a state file path."
        payload = {"error": f"ValueError: {exc}", "new_entry": None}
        base = _MINIMAL_BLOCKED[operation]
        warning = {**base["warning_card"], "code": code, "message": message}
        fallback = {**base, **payload, "warning_card": warning}
        try:
            reply = _evidence_blocked(operation, payload, message)
            return _j({**reply, **payload, "warning_card": {**reply["warning_card"], **warning}})
        except (Exception, KeyboardInterrupt):
            # The cause-specific code and diagnostic survive verdict and
            # serialization faults as part of the same complete envelope.
            return json.dumps(fallback)
    return _guarded_reply(operation, lambda: _evidence_blocked(
        operation, {"error": _exception_text(exc), "new_entry": None},
        "Fresh evidence is unavailable for this reply. Revalidate before relying on it."))


def _blocked_reply(operation: str, payload: dict[str, Any], message: str) -> str:
    return _guarded_reply(operation, lambda: _evidence_blocked(operation, payload, message))


def _guarded_reply(operation: str, build: Callable[[], dict[str, Any]]) -> str:
    """One guard covers reply construction AND serialization, including aborts."""
    fallback = None
    try:
        fallback = _MINIMAL_BLOCKED_JSON[operation]
        try:
            return _j(build())
        except (Exception, KeyboardInterrupt):
            return _MINIMAL_BLOCKED_JSON[operation]
    except (Exception, KeyboardInterrupt):
        # The preselected local also survives an interrupt selecting the normal
        # fallback. Shutdown exceptions deliberately cross both guards.
        return fallback if fallback is not None else json.dumps(_MINIMAL_BLOCKED[operation])


# ---------------------------------------------------------------------- #
@_tool()
def load_dataset(path: str, objective: str, maximise: bool = True,
                 name: str = "domain", fmt: str = "auto") -> str:
    """Register a concrete domain from a dataset file.

    Refused unless the person who runs the server allows it (abstraction or
    abstraction.load_dataset in G6_MCP_SENSITIVE); the path is read inside
    the directory they name in ABSTRACTION_MCP_DIR.

    Args:
        path: CSV or JSON, inside ABSTRACTION_MCP_DIR (a relative path is read
            from it). CSV: one row per evaluated configuration, columns
            = parameters plus the objective column. JSON: a list of row
            objects or {"rows": [...]}. Row order = evaluation trace order.
        objective: name of the objective column (axiom A0: the only source
            of objective values, ever).
        maximise: True if higher objective is better.
        name: handle for later calls.
        fmt: "csv" | "json" | "auto" (by extension).

    The loader validates the dataset (finite objectives, non-constant
    objective, duplicate share) and reports diagnostics with the summary.
    """
    try:
        path = _file_path("load_dataset", path)
    except FileRefused as exc:
        return _refused(exc, "load_dataset")
    try:
        operation = _Operation()
        kind = fmt if fmt != "auto" else ("json" if path.endswith(".json") else "csv")
        dom = (ConcreteDomain.from_json if kind == "json"
               else ConcreteDomain.from_csv)(path, objective,
                                             maximise=maximise, name=name)
        issues: list[str] = []
        scores = [dom.score(r.objective) for r in dom.records]
        if any(math.isnan(s) or math.isinf(s) for s in scores):
            return _guarded_reply("load_dataset", lambda: {
                "error": "dataset contains NaN/inf objective values; "
                         "clean them before loading (axiom A0 demands trustworthy measurements)"})
        if max(scores) - min(scores) < 1e-12:
            issues.append("objective is constant: no abstraction can add "
                          "value; check the objective column")
        keys = [tuple(sorted(r.config.items())) for r in dom.records]
        dup = 1 - len(set(keys)) / max(1, len(keys))
        if dup > 0.5:
            issues.append(f"{dup:.0%} duplicate configurations: replay "
                          f"value estimates will be optimistic")
        operation.domains[name] = dom
        _commit(operation)
        return _read_reply("load_dataset", lambda view: {
            "loaded": name, "issues": issues, **_dom(name, view).describe()},
            snapshot=(operation.library, operation.staged.snapshot()), rebuild=False, path=operation.path)
    except SupersededEvidenceError as exc:
        return _failure_reply("load_dataset", exc)
    except Exception as exc:
        return _err(exc, "load_dataset")


@_tool()
def describe_domain(name: str = "domain") -> str:
    """Describe a loaded domain: parameters, trace length, score range."""
    try:
        return _read_reply("describe_domain", lambda view: _dom(name, view).describe())
    except Exception as exc:
        return _err(exc, "describe_domain")


@_tool()
def list_combinators() -> str:
    """List the abstraction DSL combinators, their validated parameter
    ranges, and example specs. Compose via 'product' nesting (depth <= 4);
    stacks are sound by construction when components are, and every
    candidate is still empirically gated."""
    return _j({"combinators": COMBINATORS,
               "spec_examples": [
                   {"kind": "quotient", "radius": 0.15, "lipschitz": 2.0},
                   {"kind": "project", "dims": ["lr", "batch"], "bins": 4,
                    "lipschitz": 1.0},
                   {"kind": "sufficient", "dim": "lr", "arms": 4},
                   {"kind": "product",
                    "left": {"kind": "quotient", "radius": 0.2},
                    "right": {"kind": "sufficient", "dim": "lr"}}]})


@_tool()
def propose_abstraction(spec_json: str, domain: str = "domain") -> str:
    """Denote a candidate abstraction (validated: resource limits on radius,
    bins, arms, nesting depth) and run the verification gate (extensivity,
    monotonicity, prospective bound soundness, calibration).

    A failed gate is feedback, not a dead end: counterexamples say WHERE the
    spec over-claims (lipschitz too small -> bound violations; radius too
    large -> regret risk). Iterate, or evaluate and CEGAR-refine."""
    try:
        snapshot = _read_library()
        abstraction = from_spec(_decode_json(spec_json))
        return _read_reply("propose_abstraction", lambda view: {
            "spec": abstraction.spec(), "gate": run_gate(abstraction, _dom(domain, view)).to_dict()},
            snapshot=snapshot)
    except (SpecError, ValueError, KeyError, RecursionError, MemoryError) as exc:
        if isinstance(exc, (RecursionError, MemoryError)):
            exc = ValueError("a JSON record exceeds decoder limits")
        return _err(exc, "propose_abstraction")


@_tool()
def evaluate_abstraction(spec_json: str, domain: str = "domain",
                         budget: int | None = None, notes: str = "") -> str:
    """Full robust evaluation, recorded in the library.

    Pipeline: gate -> recorded-order replay -> bootstrap replay over
    permuted trace orderings (soundness must hold on EVERY ordering; the
    'valuable' claim uses a selection-adjusted lower confidence bound that
    tightens with each candidate tried on this domain) -> MDL -> status:

      checked      robustly sound AND valuable at the adjusted level (the
                   module's own status, never a G6 verified)
      provisional  robustly sound, value not yet demonstrated
      degenerate   sound but structurally trivial (single cell)
      rejected     gate failure or any regret on any ordering

    Unsound or degenerate entries have blp_score clamped to <= 0."""
    try:
        operation = _Operation()
        abstraction = from_spec(_decode_json(spec_json))
        entry = operation.evaluate(abstraction, operation.domains[domain], budget=budget, notes=notes)
        _commit(operation)
        return _committed_reply(operation, "evaluate_abstraction", entry, entry.to_dict())
    except SupersededEvidenceError as exc:
        return _failure_reply("evaluate_abstraction", exc)
    except (SpecError, ValueError, KeyError, RecursionError, MemoryError) as exc:
        if isinstance(exc, (RecursionError, MemoryError)):
            exc = ValueError("a JSON record exceeds decoder limits")
        return _err(exc, "evaluate_abstraction")


@_tool()
def find_counterexamples(entry_id: str, budget: int | None = None) -> str:
    """CEGAR input for a library entry: soundness counterexamples (bound
    violations, replay regrets) and precision counterexamples (sound but
    uselessly coarse cells)."""
    try:
        def build(view):
            entry = view.get(entry_id)
            rep = _find_cexs(view.instantiate(entry_id), _dom(entry.domain_name, view), budget=budget)
            return {"entry_id": entry_id, **rep.to_dict()}

        return _read_reply("find_counterexamples", build)
    except Exception as exc:
        return _err(exc, "find_counterexamples")


@_tool()
def refine_abstraction(entry_id: str, max_iterations: int = 5,
                       budget: int | None = None) -> str:
    """CEGAR: apply the adaptive split operator on the worst soundness
    counterexample until none remain or the cap hits. The refined mechanism
    is re-evaluated as a new entry with parent=entry_id, so refinement's MDL
    trade-off is visible on the leaderboard."""
    try:
        operation = _Operation()
        entry = operation.staged.get(entry_id)
        dom = operation.domains[entry.domain_name]
        result = refine_until(operation.staged.instantiate(entry_id), dom,
                              max_iterations=max_iterations, budget=budget)
        new_entry = operation.evaluate(from_spec(result.spec_after), dom,
                                      budget=budget, parent=entry_id,
                                      notes="CEGAR-refined",
                                      supersedes=entry_id, expected_successor=entry.superseded_by)
        _commit(operation)
        return _committed_reply(operation, "refine_abstraction", new_entry,
                                {"refinement": result.to_dict(), "new_entry": new_entry.to_dict()})
    except SupersededEvidenceError as exc:
        return _failure_reply("refine_abstraction", exc)
    except Exception as exc:
        return _err(exc, "refine_abstraction")


@_tool()
def leaderboard(domain: str | None = None,
                include_superseded: bool = False) -> str:
    """Library ranked status-first (checked > provisional > degenerate >
    rejected), then by robust (BLP) score. By default shows only the
    FRONTIER (entries not superseded by a refinement/tightening/
    revalidation); pass include_superseded=True for full provenance. Also
    lists combinator kinds checked on >= 2 domains (promotion rule) and
    per-domain selection pressure (the Bonferroni k)."""
    try:
        library, view = _read_library()

        def build(snapshot):
            return {"leaderboard": library.leaderboard(
                        domain, include_superseded=include_superseded, _publication=snapshot._publication),
                    "promotable_kinds": snapshot.promotable(),
                    "selection_pressure": snapshot.selection_pressure()}

        return _read_reply("leaderboard", build, snapshot=(library, view))
    except Exception as exc:
        return _err(exc, "leaderboard")


@_tool()
def advise_pruning(entry_id: str, candidates_json: str,
                   incumbent: float | None = None) -> str:
    """Apply a library mechanism to fresh candidate configs — GUARDED.

    Guards (each forces prune=False with a stated reason rather than
    silently advising):
      status guard     only checked entries evaluated in this session may
                       prune; provisional entries advise with a caveat;
                       rejected/degenerate never prune
      staleness guard  trace growth since evaluation > 100% refuses pruning
                       (revalidate first); > 25% adds a caveat
      support guard    candidates farther than 0.25 (normalised L-inf) from
                       ALL data never get pruned — bounds are only
                       empirically calibrated on the visited region, so
                       extrapolated pruning is where the bounds are untested

    Args:
        entry_id: a library entry.
        candidates_json: JSON list of config objects (all domain params).
        incumbent: current best score (higher-better); defaults to trace best.
    """
    try:
        snapshot = _read_library()
        candidates = _decode_json(candidates_json)

        def build(view):
            entry = view.get(entry_id)
            result = _advise(view, entry_id, _dom(entry.domain_name, view), candidates, incumbent)
            result.pop("may_prune", None)
            return result

        return _read_reply("advise_pruning", build, snapshot=snapshot)
    except Exception as exc:
        return _err(exc, "advise_pruning")


@_tool()
def record_evaluation(domain: str, config_json: str, objective: float) -> str:
    """Append a newly evaluated point to the domain trace (active mode).
    Axiom A0 in code: objectives enter only as caller-supplied data; no tool
    computes or adjusts them, so no abstraction can influence its own
    measurement. Staleness of existing entries is reported so the agent
    knows when revalidation is due."""
    try:
        config = _decode_json(config_json)

        def prepare(operation):
            source = operation.domains[domain]
            dom = deepcopy(source)
            dom._trace_origin = getattr(source, "_trace_origin", source)
            dom.append(config, objective)
            operation.domains[domain] = dom
            operation.trace_update = source, dom

        operation = _commit(prepare=prepare)

        def build(view):
            dom = view.domains[domain]
            rec = dom.records[-1]
            stale = [e.entry_id for e in view.entries.values()
                     if e.domain_name == domain and e.staleness(dom) > STALE_WARN]
            return {"recorded_index": rec.index, "n_records": len(dom.records), "entries_now_stale": stale}

        return _read_reply("record_evaluation", build,
                           snapshot=(operation.library, operation.staged.snapshot()), rebuild=False, path=operation.path)
    except SupersededEvidenceError as exc:
        return _failure_reply("record_evaluation", exc)
    except Exception as exc:
        return _err(exc, "record_evaluation")


@_tool()
def revalidate(entry_id: str, budget: int | None = None) -> str:
    """Re-evaluate an entry's spec on the CURRENT trace (remediation for
    staleness and for self-consistency findings). Produces a fresh entry
    with parent=entry_id; the old entry remains for provenance."""
    try:
        operation = _Operation()
        entry = operation.staged.get(entry_id)
        dom = operation.domains[entry.domain_name]
        fresh = operation.evaluate(from_spec(entry.spec), dom, budget=budget,
                                 parent=entry_id, notes="revalidation",
                                 force=True, supersedes=entry_id,
                                 expected_successor=entry.superseded_by)
        _commit(operation)
        return _committed_reply(operation, "revalidate", fresh,
                                {"revalidated": entry_id, "new_entry": fresh.to_dict()})
    except SupersededEvidenceError as exc:
        return _failure_reply("revalidate", exc)
    except Exception as exc:
        return _err(exc, "revalidate")


@_tool()
def lift_abstraction(entry_id: str, domain: str | None = None) -> str:
    """Lift functor: reuse a trace-generic mechanism on the meta-domain
    (configs = featurised abstraction specs, objective = recorded robust
    BLP scores). E.g. a lifted quotient is meta-Tabu: don't propose an
    abstraction similar to one already evaluated. Fails, by design, for
    domain-specific mechanisms. The tower stays grounded: meta objectives
    are recorded level-0 scores (Proposition 4)."""
    try:
        operation = _Operation()
        from .lift import lift as _lift, liftable
        base = operation.staged.instantiate(entry_id)
        if not liftable(base):
            return _guarded_reply("lift_abstraction", lambda: {
                "error": "mechanism is domain-specific; Lift undefined"})
        lifted, meta = _lift(base, operation.staged, domain)
        entry = operation.evaluate(from_spec(lifted.spec()), meta,
                                  parent=entry_id,
                                  notes="lifted to meta-domain")
        operation.domains[meta.name] = meta
        _commit(operation)
        return _committed_reply(operation, "lift_abstraction", entry,
                                {"meta_domain": meta.describe(), "lifted_entry": entry.to_dict()})
    except SupersededEvidenceError as exc:
        return _failure_reply("lift_abstraction", exc)
    except Exception as exc:
        return _err(exc, "lift_abstraction")


@_tool()
def tighten_abstraction(entry_id: str, budget: int | None = None,
                        iterations: int = 6) -> str:
    """The dual of refine (remediation for INERT mechanisms). CEGAR's
    refine loosens toward soundness; tighten binary-searches the smallest
    uniform scale on the mechanism's lipschitz fields that STILL passes the
    gate with zero regret on every bootstrap ordering — turning
    unused slack into pruning power under the same soundness standard as
    evaluation. The tightened mechanism is evaluated as a new entry that
    supersedes entry_id. No-op (with explanation) for guidance-only
    mechanisms and a redirect to refine for unsound ones."""
    try:
        operation = _Operation()
        entry = operation.staged.get(entry_id)
        dom = operation.domains[entry.domain_name]
        # Keep host exceptions at the facade boundary, while all reads use the
        # operation's captured view. Failures share the refusal handler below.
        result = tighten_until(operation.library.instantiate(entry_id, _snapshot=operation.staged), dom,
                               budget=budget, iterations=iterations,
                               k_permutations=operation.staged.k_permutations)
        if not result.tightened:
            return _blocked_reply("tighten_abstraction", {"tightening": result.to_dict(), "new_entry": None},
                                  "No tighter abstraction was established. Revalidate or refine "
                                  "the entry before relying on it.")
        new_entry = operation.evaluate(from_spec(result.spec_after), dom,
                                         budget=budget, parent=entry_id,
                                         notes="tightened", force=True,
                                         supersedes=entry_id,
                                         expected_successor=entry.superseded_by)
        _commit(operation)
        return _committed_reply(operation, "tighten_abstraction", new_entry,
                                {"tightening": result.to_dict(), "new_entry": new_entry.to_dict()})
    except (Exception, KeyboardInterrupt) as exc:
        # Translate once, at this MCP tool boundary. No historical entry may
        # stand as evidence that the failed attempt established a tightening.
        return _failure_reply("tighten_abstraction", exc)


_SELF_DEBUG_SAFE = ("refine_abstraction", "tighten_abstraction", "revalidate")


@_tool()
def self_debug(max_rounds: int = 3, budget: int | None = None) -> str:
    """Closed-loop self-debugging: diagnose -> execute remediations ->
    re-diagnose, bounded and convergence-checked.

    Each round runs the diagnostic audit, then executes every
    machine-actionable remediation whose tool is one of
    refine_abstraction / tighten_abstraction / revalidate — the
    re-analysis operators. Tools that create data (record_evaluation,
    load_dataset) are NEVER auto-executed: axiom A0 extends to the debugger
    itself — the harness may re-examine its reasoning, not manufacture
    evidence for it.

    Loop discipline (remediation for open-loop debugging):
      remediation-tabu   each (tool, entry) pair is executed at most once
                         across the whole run — the harness's own quotient
                         idea applied to its debugging actions
      convergence check  stops early when the finding fingerprint is
                         unchanged and no executable remediation remains;
                         outcome is 'healthy', 'converged' (stable findings,
                         nothing left to execute) or 'budget_exhausted'

    Returns the round-by-round transcript: findings before, actions taken
    with their outcomes, and the final diagnosis summary."""
    try:
        executed: set[tuple[str, str]] = set()
        rounds: list[dict[str, Any]] = []
        prev_fp: tuple | None = None
        outcome = "budget_exhausted"
        for rnd in range(max_rounds):
            _, view = _read_library()
            diag = _diagnose(view, view.domains).to_dict()
            fp = tuple(sorted((f["code"], f["subject"])
                              for f in diag["findings"]))
            actions: list[dict[str, Any]] = []
            for f in diag["findings"]:
                rem = f.get("remediation") or {}
                tool, args = rem.get("tool"), rem.get("args") or {}
                eid = args.get("entry_id")
                if tool not in _SELF_DEBUG_SAFE or not eid:
                    continue
                if eid in view.entries and view.entries[eid].superseded_by:
                    continue  # already remediated via lineage
                key = (tool, eid)
                if key in executed:
                    continue
                executed.add(key)
                fn = {"refine_abstraction": refine_abstraction,
                      "tighten_abstraction": tighten_abstraction,
                      "revalidate": revalidate}[tool]
                res = _decode_json(getattr(fn, "fn", fn)(
                    entry_id=eid, budget=budget))
                new = res.get("new_entry") or {}
                actions.append({
                    "finding": f["code"], "tool": tool, "entry_id": eid,
                    "outcome": ({"new_entry": new.get("entry_id"),
                                 "status": new.get("status"),
                                 "blp_score": new.get("blp_score")}
                                if new else
                                {"note": (res.get("tightening", {})
                                          .get("note") or
                                          res.get("error") or "no-op")})})
            rounds.append({"round": rnd,
                           "healthy_before": diag["summary"]["healthy"],
                           "n_findings": diag["n_findings"],
                           "findings": [(f["severity"], f["code"],
                                         f["subject"])
                                        for f in diag["findings"]],
                           "actions": actions})
            if diag["summary"]["healthy"] and not actions:
                outcome = "healthy"
                break
            if not actions and fp == prev_fp:
                outcome = "converged"
                break
            if not actions:
                outcome = "converged"
                break
            prev_fp = fp
        def build(view):
            final = _diagnose(view, view.domains).to_dict()
            return {"outcome": outcome, "rounds": rounds,
                    "n_actions": sum(len(r["actions"]) for r in rounds),
                    "final": {"summary": final["summary"],
                              "findings": [(f["severity"], f["code"], f["subject"])
                                           for f in final["findings"]]}}

        return _read_reply("self_debug", build)
    except Exception as exc:
        return _err(exc, "self_debug")


@_tool()
def diagnose() -> str:
    """Self-debugging audit: the harness examines its own verification
    decisions and returns findings ordered by severity, each with a
    machine-actionable remediation (the exact next tool call to issue).

    Detects: inert mechanisms (checked vacuously — bounds never bind),
    bound miscalibration (the checker disagreeing with itself),
    stale entries, winner's-curse risk under selection pressure, degenerate
    proposals, domains with no checked mechanism (with the CEGAR target to
    try), underpowered meta-domains, and low-data domains. summary.healthy
    is False whenever any 'act'-severity finding exists."""
    try:
        return _read_reply("diagnose", lambda view: _diagnose(view, view.domains).to_dict())
    except Exception as exc:
        return _err(exc, "diagnose")


@_tool()
def save_state(path: str) -> str:
    """Export the current library and all domains at a new target generation inside
    ABSTRACTION_MCP_DIR. Refused unless the person who runs the server
    allows it (abstraction or abstraction.save_state in G6_MCP_SENSITIVE)."""
    try:
        target = _file_path("save_state", path)
    except FileRefused as exc:
        return _refused(exc, "save_state")
    try:
        authority = _state_path()
        if authority and _library._entry_relation(target, authority) is None:
            raise SupersededEvidenceError(
                "The export target may be the active entry; its folder cannot be confirmed.")
        operation = _Operation()
        _commit(operation, target=target, export=True)
        return _read_reply("save_state", lambda view: {
            "saved": path, "n_entries": len(view.entries), "n_domains": len(view.domains)},
            snapshot=(operation.library, operation.staged.snapshot()), rebuild=False, path=target, export=True)
    except SupersededEvidenceError as exc:
        return _failure_reply("save_state", exc)
    except Exception as exc:
        return _err(exc, "save_state")


@_tool()
def load_state(path: str) -> str:
    """Restore the library and domains from a state file inside
    ABSTRACTION_MCP_DIR (replaces current in-memory state; loaded entries
    never authorise pruning until revalidated). Refused unless the person who
    runs the server allows it (abstraction or abstraction.load_state in
    G6_MCP_SENSITIVE)."""
    try:
        source = _file_path("load_state", path)
    except FileRefused as exc:
        return _refused(exc, "load_state")
    try:
        operation = _Operation(load_path=source)
        operation.defer_load = True
        # Check corruption and the live spelling floor before ordinary field
        # validation in Library.load. The commit rechecks the exact decoded
        # receipt, including a source changed by a public load callback.
        with open(source, encoding="utf-8") as fh:
            state = _decode_json(fh.read())
        with operation.library._lock:
            try:
                operation.library._check_saved_state(state, source)
            except SupersededEvidenceError as exc:
                active = _state_path()
                if (state.get("generation", 0) == 0 and operation.library._generation > 0
                        and active and operation.library._entry_relation(source, active) is True):
                    # Quarantine the retained live evidence, never reconcile a
                    # refused import into it or alter its saved tokens.
                    operation.library._retained_disk_error = str(exc)
                raise
        restored = Library.load(source)
        target = _state_path() or source
        _commit(operation, target=target, restore=restored)
        return _read_reply("load_state", lambda view: {
            "loaded": path, "n_entries": len(view.entries), "domains": list(view.domains)},
            snapshot=(operation.library, operation.staged), rebuild=False, path=target,
            pending_load=operation if operation.pending_load is not None else None)
    except SupersededEvidenceError as exc:
        return _failure_reply("load_state", exc)
    except Exception as exc:
        return _err(exc, "load_state")


def main() -> None:
    _autoload()  # raises FileRefused, so the server does not start, when the state file is outside the directory
    mcp.run()


if __name__ == "__main__":
    main()
