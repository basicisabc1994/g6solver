# SPDX-License-Identifier: Apache-2.0
"""ResearchBlock: the registry and MCP door (``g6_invoke``) to ``g6.research``, one component named ``research``.

Each op is a thin adapter over one research function, which it calls unchanged:

* ECHA (``g6.research.echa``): the worked example, the hash-chained ledger's check (``Ledger.audit``), the claim rule
  (``evaluate_claim``) and the audit view of an issuer certificate (``certificate_view``);
* the mission bridge (``g6.research.mission_bridge``): the pre-run graph screen (``MissionIR.from_dict``, then
  ``validate``) and the replay over recorded values (``replay``), which runs no operation;
* AHI (``g6.research.ahi``): ``validate_locally`` only. Its promotion gate is no op here: promotion stays behind
  ``g6.core.adaptation_gate``.

Calling the component is the explicit opt-in for that call: the op runs inside the mission bridge's and AHI's
``component_call()``, so neither ``G6_MISSION_BRIDGE`` nor ``G6_ECHA_RESEARCH`` is needed here, while a direct import
keeps its flag. Every answer is labelled ``research`` and is ``qualified-draft`` at most: research output is never a
product decision, and the issuer (``g6.evidence``) alone decides a requirement's status. A problem the research code
finds (a broken ledger, a mission finding, a guard that fails its controls) or input it will not read is a
``blocked-escalated`` answer with its code, never a raised error.

No op reaches the network, calls a model or runs a program. Ledger text is checked through ECHA's own file reader in
a scratch file under ``G6_HOME``. Cleanup preserves an active exception and reports secondary failures with a
path-free note and warning; without an active exception, failed cleanup is a storage refusal. Exhausted cleanup
is journalled under the same home for the next call or doctor. No op reads a path the caller names.
"""
from __future__ import annotations

import json
import errno
import logging
import os
import re
import stat
import sys
import tempfile
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import asdict
from pathlib import Path
from threading import Lock, RLock
from typing import Any, Literal
from urllib.parse import unquote

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from g6.core.ai_block import AIBlock
from g6.core.block_contract import BlockContract
from g6.core.maturity import component_maturity
from g6.core.reliability_envelope import warning_card
from g6.core.result import Result
from g6.core.storage import PathRefused

RESEARCH_ONLY = "G6_E_RESEARCH_ONLY"
INPUT_INVALID = "G6_E_RESEARCH_INPUT_INVALID"
CLEANUP_FAILED = "G6_E_RESEARCH_CLEANUP_FAILED"
LEDGER_BROKEN = "G6_E_RESEARCH_LEDGER_BROKEN"
MISSION_FINDINGS = "G6_E_RESEARCH_MISSION_FINDINGS"
NOT_VALIDATED = "G6_E_RESEARCH_NOT_VALIDATED"
#: The most ledger text an op reads, in characters.
MAX_LEDGER_CHARS = 2_000_000
#: Refuse before the underlying proposal converts to float (including oversized integers).
MAX_COST_CAP = sys.float_info.max
FIXTURES = ("medico_legal", "engineering", "coding")

_OPS: dict[str, str] = {
    "echa_example": "echa_example(): ECHA's synthetic worked example, built in memory: one supported claim, one "
                    "inconclusive claim, the claim rule's reasons and the ledger as JSON lines (ledger_jsonl)",
    "echa_verify_ledger": "echa_verify_ledger(ledger_jsonl, expect_head): ECHA's ledger check (Ledger.audit): the "
                          "hash chain recomputed and every reference re-checked; problems lists each one. expect_head "
                          "is a head you kept elsewhere, the only way a cut tail shows",
    "echa_evaluate_claims": "echa_evaluate_claims(ledger_jsonl, claim_ids, expect_head): ECHA's claim rule "
                            "(evaluate_claim) on each claim in the ledger (all of them when claim_ids is empty)",
    "echa_certificate_view": "echa_certificate_view(certificate, artifact_sha256, ledger_jsonl): the audit view "
                             "(certificate_view) of an issuer certificate: each status as the issuer gave it, and "
                             "where each record is in the issuer's ledger when ledger_jsonl is given",
    "mission_validate": "mission_validate(mission or fixture=medico_legal|engineering|coding, catalogue): the mission "
                        "bridge's pre-run screen (validate) of a MissionIR against a catalogue {\"component.op\": "
                        "{effect, authority}}; a fixture brings its own catalogue",
    "mission_replay": "mission_replay(mission or fixture, inputs, decisions, recorded): the replay over recorded "
                      "values (replay); no operation runs. A fixture brings its own recording",
    "ahi_validate_locally": "ahi_validate_locally(proposal, controls, guard): AHI's local validation "
                            "(validate_locally) of a candidate guard on independently authored controls. guard is a "
                            "list of conditions {field: dotted path, op: equals|in|contains, value}; the guard flags a "
                            "case when any holds. No promotion: that stays behind core's adaptation gate",
}
_HOW = ("Research output, qualified-draft at most and never a product decision; calling this component is the opt-in "
        "for that call, so no research flag is needed")


class Condition(BaseModel):
    """One condition of a candidate guard: the value at ``field`` (a dotted path into the case) compared as JSON."""

    model_config = ConfigDict(extra="forbid")

    field: str = Field(min_length=1, max_length=200)
    op: Literal["equals", "in", "contains"]
    value: Any = None


class ResearchInput(BaseModel):
    """One op's parameters. Fields an op does not use are ignored by it; fields no op has are refused."""

    model_config = ConfigDict(extra="forbid")

    op: Literal["echa_example", "echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view",
                "mission_validate", "mission_replay", "ahi_validate_locally", "ops", "help"] = "help"
    ledger_jsonl: str = Field("", max_length=MAX_LEDGER_CHARS)
    expect_head: str | None = Field(None, max_length=64)
    claim_ids: list[str] = Field(default_factory=list, max_length=500)
    certificate: dict[str, Any] | None = None
    artifact_sha256: str = Field("", max_length=64)
    mission: dict[str, Any] | None = None
    fixture: Literal["", "medico_legal", "engineering", "coding"] = ""
    catalogue: dict[str, dict[str, str]] | None = None
    inputs: dict[str, Any] | None = None
    decisions: list[str] | None = None
    recorded: dict[str, dict[str, Any]] | None = None
    proposal: dict[str, Any] | None = None
    controls: list[dict[str, Any]] = Field(default_factory=list, max_length=500)
    guard: list[Condition] = Field(default_factory=list, max_length=100)
    request_id: str = Field("", max_length=100)
    run_id: str = Field("", max_length=100)


class _Refused(ValueError):
    """Input the research code will not read, or a problem it found: a blocked answer with ``code``."""

    def __init__(self, code: str, reason: str, **fields: Any) -> None:
        super().__init__(reason)
        self.code, self.reason, self.fields = code, reason, fields


def _validate_echa_records(text: str) -> None:
    """Screen hash-bearing bodies and episode event shapes before ECHA reads them."""
    from g6.research.echa.records import StandardRef, hex64_of

    for line in text.split("\n"):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
            if not isinstance(entry, dict) or not isinstance(entry.get("body"), dict):
                raise ValueError("a ledger entry and its body must be objects")
            if entry.get("kind") == "standard":
                StandardRef.from_dict(entry["body"])
            elif entry.get("kind") == "vault":
                hex64_of("digest", entry["body"].get("digest"))
            elif entry.get("kind") == "episode":
                events = entry["body"].get("events")
                if not isinstance(events, list):
                    raise ValueError("episode events must be a list")
                for i, event in enumerate(events):
                    if not isinstance(event, Mapping):
                        raise ValueError(f"episode event {i}: must be a mapping")
                    for name, expected in (("seq", int), ("kind", str), ("detail", Mapping),
                                           ("prev", str), ("sha256", str)):
                        if name not in event:
                            raise ValueError(f"episode event {i}: {name} is required")
                        value = event[name]
                        if not isinstance(value, expected) or (name == "seq" and isinstance(value, bool)):
                            raise ValueError(f"episode event {i}: {name} must be {expected.__name__}")
        except (TypeError, ValueError, RecursionError) as exc:
            reason = f"the ledger does not read: {exc}"
            raise _Refused(LEDGER_BROKEN, reason, problems=[reason]) from None


def _validate_params(d: ResearchInput) -> None:
    """Check nested adapter inputs before calling research code."""
    if d.op == "ahi_validate_locally":
        if d.proposal is None:
            raise _Refused(INPUT_INVALID, "proposal is required")
        cost = d.proposal.get("cost_cap")
        if type(cost) not in (int, float) or not 0 < cost <= MAX_COST_CAP:
            raise _Refused(INPUT_INVALID, "proposal.cost_cap must be a finite positive number no greater than "
                           f"{MAX_COST_CAP}")
        for name in ("source_case_ids", "falsifiers", "touched_paths"):
            if name in d.proposal and not isinstance(d.proposal[name], (list, tuple)):
                raise _Refused(INPUT_INVALID, f"proposal.{name} must be a list of non-empty texts")
        for condition in d.guard:
            if condition.op == "in" and not isinstance(condition.value, list):
                raise _Refused(INPUT_INVALID, "an 'in' guard condition's value must be a list")


_STORAGE_PREFIX = "research scratch storage refused: "
_STORAGE_FALLBACK = _STORAGE_PREFIX + "the file system refused a scratch operation"
_WITHHELD = "[withheld: possible private path]"
# Conservatively include relative paths and drive-relative names. A separator
# may be ordinary prose; withholding that field is safer than exposing a tail.
_PATH_TEXT = re.compile(r"[\\/]|(?<!\w)[A-Za-z]:")
_OUTBOUND_DEPTH = 64
_OUTBOUND_ITEMS = 100_000
_OUTBOUND_FIELD_CHARS = 100_000
_OUTBOUND_CHARS = 2_000_000
_DECODE_ROUNDS = 8


def _outbound_text(value: str) -> str:
    """Scan decoded candidates only; retain original evidence or withhold it.

    Withholding a path-bearing field avoids guessing original byte positions
    across mixed encoding depths, and never changes serialized JSON syntax.
    No home or temporary-folder lookup is needed to serialize an answer.
    """
    fallback = _STORAGE_FALLBACK if value.startswith(_STORAGE_PREFIX) else _WITHHELD
    if len(value) > _OUTBOUND_FIELD_CHARS:
        return fallback
    decoded = value
    for _ in range(_DECODE_ROUNDS):
        if _PATH_TEXT.search(decoded):
            return fallback
        plain = unquote(decoded)
        if plain == decoded:
            return value
        decoded = plain
    return fallback  # Unfinished decoding remains private, including at the cap.


def _outbound(value: Any) -> Any:
    """Iterative envelope privacy pass, bounded in depth, visits and text size.

    Over-budget subtrees are withheld without traversing them. Tuple values
    become JSON arrays. Changed keys receive stable, collision-free indices so
    masking cannot overwrite evidence. Home/temp lookup is never required.
    """
    root: list[Any] = [None]
    pending = [(value, 0, root, 0)]
    remaining, chars = _OUTBOUND_ITEMS, _OUTBOUND_CHARS

    def text(item: str) -> str:
        nonlocal chars
        if len(item) > min(chars, _OUTBOUND_FIELD_CHARS):
            return _STORAGE_FALLBACK if item.startswith(_STORAGE_PREFIX) else _WITHHELD
        chars -= len(item)
        return _outbound_text(item)

    while pending:
        item, depth, parent, slot = pending.pop()
        remaining -= 1
        if depth > _OUTBOUND_DEPTH or remaining < 0:
            parent[slot] = _WITHHELD
        elif isinstance(item, str):
            parent[slot] = text(item)
        elif isinstance(item, Mapping):
            if 2 * len(item) > remaining - len(pending):
                parent[slot] = _WITHHELD
                continue
            entries = [(key, text(key) if isinstance(key, str) else _WITHHELD, child)
                       for key, child in item.items()]
            remaining -= len(entries)  # Keys consume visits too.
            reserved = {masked for _, masked, _ in entries}
            result: dict[str, Any] = {}
            parent[slot] = result
            children = []
            for index, (key, masked, child) in enumerate(entries):
                if key != masked or masked in result:
                    stem = f"{masked}#{index}"
                    masked = stem
                    collision = 0
                    while masked in reserved or masked in result:
                        collision += 1
                        masked = f"{stem}:{collision}"
                result[masked] = None
                children.append((child, depth + 1, result, masked))
            # Visit envelope metadata before caller-controlled result fields.
            pending.extend(reversed(children))
        elif isinstance(item, (list, tuple)):
            if len(item) > remaining - len(pending):
                parent[slot] = _WITHHELD
                continue
            result_list: list[Any] = [None] * len(item)
            parent[slot] = result_list
            pending.extend((item[index], depth + 1, result_list, index) for index in range(len(item) - 1, -1, -1))
        elif item is None or type(item) in (bool, int, float):
            parent[slot] = item
        else:
            parent[slot] = _WITHHELD
    return root[0]


def _answer(op: str, d: ResearchInput, *, code: str = "", reason: str = "", cleanup_failed: bool = False,
            **fields: Any) -> dict[str, Any]:
    """An op's labelled answer: ``qualified-draft`` with the research card, or ``blocked-escalated`` with ``code``."""
    blocked = bool(code)
    card = warning_card(code, reason) if blocked else warning_card(
        RESEARCH_ONLY, f"research.{op}: research output, not a product decision; the issuer alone decides a "
                       "requirement's status")
    if cleanup_failed:
        card["cleanup_warning"] = warning_card(CLEANUP_FAILED, "research scratch cleanup failed")
    return _outbound({"component": "research", "op": op, "label": "research",
                      "completion_state": "blocked-escalated" if blocked else "qualified-draft", "warning_card": card,
                      "evidence": [{"kind": "research_op", "op": op, "research": True, "code": card["code"]}],
                      "request_id": d.request_id, "run_id": d.run_id, **fields})


@contextmanager
def _opted_in() -> Iterator[None]:
    """The research flags' component opt-in, for this call only."""
    from g6.research.ahi.flag import component_call as ahi_call
    from g6.research.mission_bridge.flag import component_call as bridge_call

    with ExitStack() as stack:
        stack.enter_context(ahi_call())
        stack.enter_context(bridge_call())
        yield


@contextmanager
def _scratch_io() -> Iterator[None]:
    """Translate OS failures only at scratch I/O boundaries and reader calls, never around dispatch."""
    try:
        yield
    except OSError:
        raise PathRefused("the file system refused a scratch operation") from None


def _scratch_folder(*, pending_only: bool = False) -> Path | None:
    """Guard home resolution once for every ledger-consuming research operation."""
    from g6.core.storage import contained, g6_home

    def local_spelling(text: str) -> str:
        """One lexical gate, before even expanduser can inspect a configured root."""
        text = text.replace("/", "\\")
        if text.startswith("\\\\?\\"):
            text = text[4:]
        if not re.fullmatch(r"[A-Za-z]:\\[^\x00-\x1f\x7f:]*", text):
            raise PathRefused("home unavailable: a local drive-letter absolute state home is required")
        # GetFullPathNameW is lexical: it performs no filesystem lookup. In
        # particular, DOS device names may become \\.\ names here. Compare the
        # components too, so a spelling Windows rewrites never reaches resolve.
        parts = text.split("\\")
        for end in range(2, len(parts) + 1):
            prefix = "\\".join(parts[:end])
            normal = os.path.abspath(prefix)
            if (not re.fullmatch(r"[A-Za-z]:\\[^\x00-\x1f\x7f:]*", normal)
                    or normal.split("\\") != parts[:end]):
                raise PathRefused("home unavailable: the state home's spelling must remain a local path")
        # Some Windows versions leave device names unchanged. Refuse every
        # documented reserved stem regardless of extension, before any I/O.
        if any(re.fullmatch(r"CON|CONIN\$|CONOUT\$|PRN|AUX|NUL|(?:COM|LPT)[0-9\u00b9\u00b2\u00b3]",
                            part.split(".", 1)[0].rstrip(" ").upper()) for part in parts[1:]):
            raise PathRefused("home unavailable: a name in the state home is reserved for a Windows device")
        return text

    def local_links(text: str, seen: frozenset[str] = frozenset(), depth: int = 0) -> None:
        """Inspect each parent before traversing it, including every local link target.

        lstat/readlink open the reparse point itself. Resolving even a locally
        spelled junction first could open a remote share or a device. Relative,
        unknown and cyclic targets are refused rather than resolved to find out.
        """
        text = local_spelling(text)
        key = text.casefold()
        if depth >= 32 or key in seen:
            raise PathRefused("home unavailable: the state home's links could not be checked")
        path = Path(text)
        for part in (*reversed(path.parents), path):
            try:
                found = os.lstat(part)
            except FileNotFoundError:
                return
            if (stat.S_ISLNK(found.st_mode)
                    or getattr(found, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                target = os.readlink(part)
                local_links(target, seen | {key}, depth + 1)

    try:
        raw_home = os.environ.get("G6_HOME", "")
        if raw_home:
            local_spelling(raw_home)
        home = (Path(raw_home) if raw_home else Path.home() / ".g6") if pending_only else g6_home()
        # Check the one returned object too, including the default home, before
        # contained or any native filesystem operation sees it.
        text = local_spelling(str(home))
        if str(home) != text:
            home = Path(text)
        local_links(text)
        if pending_only:
            # Pure operations discover a journal without another home lookup
            # or resolution when none exists. Check links before even this stat.
            candidate = home / "research" / "pending-cleanup"
            local_links(str(candidate))
            try:
                os.lstat(candidate)
            except FileNotFoundError:
                if not any(path.parent == home / "research" / "scratch"
                           for path, _, _ in _PENDING_RESEARCH.values()):
                    return None
    except PathRefused:
        raise
    except Exception:
        raise PathRefused("home unavailable: the default home could not be determined") from None
    # Use the very object checked above. state_path() would resolve home again.
    return contained(home, "research/scratch")


class _StreamExit:
    """Synchronous exit and physical close, with completion recorded afterwards.

    An exceptional exit is never evidence of a closed handle. If it was
    invoked, finish through close rather than invoking user exit a second time.
    Once fdopen transfers ownership, never close its numeric descriptor again:
    another thread could already have reused that descriptor.
    """

    def __init__(self, stream: Any, owner: _OwnedStream) -> None:
        self._stream, self._owner = stream, owner
        self._pending = object()
        self._result: Any = self._pending
        self._failed = False
        self._failed_close = False
        self._closed = False
        # Keep the physical object, not its reusable descriptor number. A
        # wrapping stream may expose that object through raw or stream.
        physical = stream
        if not callable(getattr(physical, "close", None)):
            physical = getattr(stream, "raw", getattr(stream, "stream", None))
        self._close = getattr(physical, "close", None)

    def __enter__(self) -> Any:
        return self._stream.__enter__()

    def __exit__(self, *exc: Any, original: BaseException | None = None) -> None:
        try:
            if self._result is self._pending and not self._failed:
                try:
                    self._result = self._stream.__exit__(*exc)
                except BaseException as failure:
                    original = _first_cleanup_failure(original, failure)
                    # Distinguish an abort before the call from an invoked exit,
                    # solely to avoid repeating exit, never to infer closure.
                    exit_code = getattr(self._stream.__exit__, "__code__", None)
                    self._failed = exit_code is None
                    trace = failure.__traceback__
                    while trace is not None:
                        if trace.tb_frame.f_code is exit_code:
                            self._failed = True
                            break
                        trace = trace.tb_next
                    raise original
        finally:
            try:
                # Hook completion and physical closure are separate obligations.
                # An invoked hook (successful or failed) always reaches close.
                # There are no await points, worker tasks or deferred releases.
                if (self._result is not self._pending or self._failed) and not self._closed:
                    with _cleanup_io(original, [], translate_os_error=False):
                        if self._close is not None:
                            failure: BaseException | None = None
                            for _ in range(3):
                                try:
                                    self._close()
                                except BaseException as interrupted:
                                    self._failed_close = True
                                    failure = _first_cleanup_failure(failure, interrupted)
                                else:
                                    self._closed = True
                                    break
                            if failure is not None:
                                raise failure
                        elif self._result is not self._pending:
                            # A close-only context manager may have no separate
                            # close method. Only its successful return completes
                            # that resource; an exceptional return never does.
                            self._closed = True
            finally:
                if self._result is not self._pending or self._closed:
                    if self._closed:
                        self._owner._state = "closed"


class _OwnerLock:
    """A release lease prevents recovery from releasing a subsequent caller's lock."""

    def __init__(self) -> None:
        self._native = Lock()
        self.lease: object | None = None
        self.attempts = 0

    def acquire(self, *args: Any, **kwargs: Any) -> bool:
        return self._native.acquire(*args, **kwargs)

    def release(self) -> None:
        lease = self.lease
        self._native.release()
        if self.lease is lease:
            self.lease = None

    def locked(self) -> bool:
        return self._native.locked()

    def __enter__(self) -> None:
        self.acquire()
        self.lease, self.attempts = object(), 0

    def finish_release(self) -> BaseException | None:
        lease = self.lease

        def release() -> None:
            self.attempts += 1
            self.release()

        return _retry_cleanup(release, attempts=3 - self.attempts,
                              finished=lambda: self.lease is not lease or not self.locked())

    def __exit__(self, kind: Any, original: BaseException | None, trace: Any) -> None:
        failure = self.finish_release()
        if failure is not None:
            raise _first_cleanup_failure(original, failure)


class _OwnedStream:
    """Own a stream's exit under a lock, including recovery before invocation.

    Concurrent/reentrant exit observes closing/closed and does nothing. The
    action marks completion only after the underlying exit has finished.
    """

    def __init__(self, stream: Any) -> None:
        self._lock = _OwnerLock()
        self._state = "open"
        self._stream = _StreamExit(stream, self)

    def __enter__(self) -> Any:
        return self._stream.__enter__()

    def __exit__(self, *exc: Any) -> None:
        # Reentrant/concurrent completion cannot acquire the nonrecursive lock.
        # No async work or suspension occurs anywhere in this owner/finalizer.
        if self._state != "open":
            return
        acquired = False
        lease = None
        original: BaseException | None = None
        try:
            with self._lock:
                acquired = True
                lease = getattr(self._lock, "lease", None)
                if self._state != "open":
                    return
                try:
                    self._state = "closing"
                finally:
                    try:
                        self._stream.__exit__(*exc)
                    except BaseException as failure:
                        original = failure
                        raise
                    finally:
                        if self._state != "closed" and not self._stream._failed_close:
                            # The retry must see the first failure even when
                            # the exit hook already returned before close failed.
                            with _cleanup_io(original, [], translate_os_error=False):
                                self._stream.__exit__(*exc, original=original)
        except BaseException as failure:
            original = _first_cleanup_failure(original, failure)
        finally:
            # Also covers an abort at the native context-manager exit boundary,
            # before Lock.__exit__ runs. Closing/closed owners admit no new work.
            # A normal exit or an exception in the body already released it;
            # never release a lock another caller acquired after that handoff.
            try:
                if (acquired and self._lock.locked()
                        and (not isinstance(self._lock, _OwnerLock) or self._lock.lease is lease)):
                    failure = (self._lock.finish_release() if isinstance(self._lock, _OwnerLock) else
                               _retry_cleanup(self._lock.release, attempts=2,
                                              finished=lambda: not self._lock.locked()))
                    if failure is not None:
                        original = _first_cleanup_failure(original, failure)
            finally:
                if original is not None:
                    raise original


def _note_cleanup(original: BaseException, failure: BaseException) -> None:
    """Report a secondary failure in stable, path-free words; preserve the primary."""
    try:
        original._g6_research_cleanup_failed = True
    except BaseException:
        pass
    try:
        note = f"{CLEANUP_FAILED}: research scratch cleanup failed ({type(failure).__name__})"
        original.add_note(note)
    except BaseException:
        pass  # Even allocation/attachment of a diagnostic is best effort.
    try:
        logging.getLogger(__name__).warning("%s: research scratch cleanup failed (%s)",
                                          CLEANUP_FAILED, type(failure).__name__, extra={"code": CLEANUP_FAILED})
    except BaseException:
        pass  # A logging handler cannot replace the exception being preserved.


def _first_cleanup_failure(original: BaseException | None, failure: BaseException) -> BaseException:
    """An abort outranks an ordinary error; otherwise keep the first failure."""
    if original is None or original is failure:
        return failure
    if isinstance(original, Exception) and not isinstance(failure, Exception):
        _note_cleanup(failure, original)
        return failure
    _note_cleanup(original, failure)
    return original


@contextmanager
def _cleanup_io(original: BaseException | None, failures: list[BaseException], *,
                translate_os_error: bool = True) -> Iterator[None]:
    """Use this invocation's explicit primary and failure list, never ambient exception state."""
    try:
        yield
    except BaseException as failure:
        try:
            failures.append(failure)
        except BaseException:
            pass  # Failure bookkeeping must not replace a primary either.
        winner = _first_cleanup_failure(original, failure)
        if original is None:
            # Translate only at the ledger boundary, after close retries have
            # chosen their winner and attached secondary diagnostics to it.
            reported = (PathRefused("the file system refused a scratch operation")
                        if translate_os_error and isinstance(failure, OSError) else failure)
            _note_cleanup(reported, failure)
            if reported is failure:
                raise
            raise reported from None
        if winner is not original:
            raise


class _ScratchCleanup:
    """One invocation's attempted and completed cleanup steps, including re-entry."""

    def __init__(self) -> None:
        self.close_attempted = self.close_completed = False
        self.delete_attempts = 0
        self.delete_completed = False


def _remove_scratch(path: Path, failures: list[BaseException],
                    state: _ScratchCleanup) -> BaseException | None:
    """Finish deletion, returning an abort for the finalizer to propagate afterwards."""
    def remove() -> None:
        state.delete_attempts += 1
        path.unlink(missing_ok=True)
        state.delete_completed = True

    failure = _retry_cleanup(remove, attempts=3 - state.delete_attempts,
                             finished=lambda: state.delete_completed)
    if isinstance(failure, Exception):
        raise failure
    return failure


def _retry_cleanup(action: Callable[[], Any], *, attempts: int = 3,
                   finished: Callable[[], bool] | None = None) -> BaseException | None:
    """Complete one synchronous step, retaining the first failure at the winning rank."""
    original: BaseException | None = None
    for _ in range(attempts):
        try:
            if finished is not None and finished():
                break
            action()
        except BaseException as failure:
            original = _first_cleanup_failure(original, failure)
        else:
            break
    return original


class _RawClose:
    """An untransferred fd: prove closure before retrying its reusable number."""

    def __init__(self, fd: int | None = None) -> None:
        self.fd, self.closed, self.attempted = fd, False, False
        self.attempts = 0
        self.identity: tuple[int, int] | None = None

    def __call__(self) -> None:
        if self.fd is None or self.attempted:
            return
        def close() -> None:
            self.attempts += 1
            try:
                before = os.fstat(self.fd)
            except OSError as failure:
                if failure.errno == errno.EBADF:
                    self.closed = True
                raise
            identity = (before.st_dev, before.st_ino)
            if self.identity is None:
                self.identity = identity
            elif self.identity != identity:
                self.closed = True  # The original fd closed and its number was reused.
                return
            try:
                os.close(self.fd)
            except BaseException as failure:
                # An interrupt can arrive after the native close took effect.
                # Only a separate fstat proving EBADF permits skipping it.
                try:
                    after = os.fstat(self.fd)
                except BaseException as check:
                    if isinstance(check, OSError) and check.errno == errno.EBADF:
                        self.closed = True
                    else:
                        failure = _first_cleanup_failure(failure, check)
                else:
                    self.closed = (after.st_dev, after.st_ino) != self.identity
                raise failure
            self.closed = True

        failure = _retry_cleanup(close, attempts=3 - self.attempts, finished=lambda: self.closed)
        self.attempted = True
        if failure is not None:
            raise failure


_PROCESS_OWNER = uuid.uuid4().hex
# Keep strong object ownership, never recover a numeric fd from a disk marker.
_PENDING_RESEARCH: dict[str, tuple[Path, _RawClose | None, Any]] = {}
_PENDING_REPLAY_LOCK = RLock()


def _pending_folder(folder: Path) -> Path:
    pending = folder.parent / "pending-cleanup"
    try:
        found = os.lstat(pending)
    except FileNotFoundError:
        return pending
    if (not stat.S_ISDIR(found.st_mode) or stat.S_ISLNK(found.st_mode)
            or getattr(found, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise PathRefused("research cleanup journal must be a plain directory")
    return pending


def _keep_pending(folder: Path, path: Path, raw: _RawClose | None, owner: Any, *,
                  token: str | None = None) -> None:
    """Persist a relative scratch name and process/object owner before returning failure."""
    token = uuid.uuid4().hex if token is None else token
    _PENDING_RESEARCH[token] = (path, raw, owner)
    pending = _pending_folder(folder)
    record = {"version": 1, "owner": {"pid": os.getpid(), "instance": _PROCESS_OWNER, "token": token,
                                       "kind": "stream" if owner is not None else "raw",
                                       "fd": raw.fd if raw is not None else None},
              "scratch": path.name}

    def write() -> None:
        from g6.core.storage import contained, plain_file

        pending.mkdir(parents=True, exist_ok=True)
        target = contained(pending, token + ".pending", refuse_links=True)
        try:
            os.lstat(target)
        except FileNotFoundError:
            pass
        else:
            plain_file(target)
        with target.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(record, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

    failure = _retry_cleanup(write)
    if failure is not None:
        if isinstance(failure, Exception):
            reported = _Refused(CLEANUP_FAILED, "research pending cleanup could not be recorded")
            _note_cleanup(reported, failure)
            raise reported from None
        raise failure


def _physical_stream(stream: Any) -> Any:
    if callable(getattr(stream, "close", None)):
        return stream
    return getattr(stream, "raw", getattr(stream, "stream", None))


def _close_pending(raw: _RawClose | None, owner: Any) -> bool:
    if isinstance(owner, _OwnedStream):
        return not owner._stream._closed or owner._lock.locked()
    if owner is not None:
        for _ in range(4):
            closed = getattr(owner, "closed", None)
            if isinstance(closed, bool):
                return not closed
            owner = getattr(owner, "raw", getattr(owner, "stream", None))
        return True
    return raw is not None and raw.fd is not None and not raw.closed


def _process_alive(pid: int) -> bool:
    """Probe ownership without sending a signal or touching another process's fds."""
    if os.name != "nt":
        # Conservatively keep a foreign owner's marker on unsupported hosts.
        return True
    import ctypes
    from ctypes import wintypes

    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    api.OpenProcess.restype = wintypes.HANDLE
    api.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    api.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = api.OpenProcess(0x1000, False, pid)  # query limited information only
    if not handle:
        if ctypes.get_last_error() == 87:  # no process with that id
            return False
        raise OSError("research cleanup owner could not be checked")
    try:
        code = wintypes.DWORD()
        if not api.GetExitCodeProcess(handle, ctypes.byref(code)):
            raise OSError("research cleanup owner could not be checked")
        return code.value == 259  # STILL_ACTIVE
    finally:
        api.CloseHandle(handle)


def _recover_pending_research(folder: Path | None = None, *, probe: bool = False) -> int:
    """Serialize replay so two callers cannot retry the same descriptor concurrently."""
    folder = _scratch_folder(pending_only=probe) if folder is None else folder
    if folder is None:
        return 0
    if (not _pending_folder(folder).exists()
            and not any(path.parent == folder for path, _, _ in _PENDING_RESEARCH.values())):
        return 0
    if _PENDING_REPLAY_LOCK._is_owned():
        raise _Refused(CLEANUP_FAILED, "research cleanup is already in progress")
    original: BaseException | None = None
    try:
        if not _PENDING_REPLAY_LOCK.acquire(blocking=False):
            raise _Refused(CLEANUP_FAILED, "research cleanup is already in progress")
        return _recover_pending_journal(folder)
    except BaseException as failure:
        original = failure
        raise
    finally:
        if _PENDING_REPLAY_LOCK._is_owned():
            failure = _retry_cleanup(_PENDING_REPLAY_LOCK.release,
                                     finished=lambda: not _PENDING_REPLAY_LOCK._is_owned())
            if failure is not None:
                raise _first_cleanup_failure(original, failure)


def _recover_pending_journal(folder: Path | None = None, *, probe: bool = False) -> int:
    """Replay only journal-owned cleanup. Foreign live owners remain reported and pending."""
    from g6.core.storage import contained, plain_file

    folder = _scratch_folder(pending_only=probe) if folder is None else folder
    if folder is None:
        return 0
    # Retry an interrupted journal write with the same ownership token.
    for token, (path, raw, owner) in list(_PENDING_RESEARCH.items()):
        if path.parent == folder:
            _keep_pending(folder, path, raw, owner, token=token)
    pending = _pending_folder(folder)
    if not pending.exists():
        return 0
    recovered = 0
    original: BaseException | None = None
    for marker in sorted(pending.glob("*.pending")):
        try:
            plain_file(marker)
            if marker.stat().st_size > 4096:
                raise ValueError("research cleanup marker is invalid")
            record = json.loads(marker.read_text(encoding="utf-8"))
            identity = record["owner"]
            token, scratch = identity["token"], record["scratch"]
            if (record["version"] != 1 or not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token)
                    or marker.name != token + ".pending" or not isinstance(scratch, str)
                    or not re.fullmatch(r"[A-Za-z0-9_-]+\.jsonl", scratch)
                    or type(identity["pid"]) is not int or identity["pid"] <= 0):
                raise ValueError("research cleanup marker is invalid")
            path = contained(folder, scratch, refuse_links=True)
            retained = _PENDING_RESEARCH.get(token)
            failure: BaseException | None = None
            close_pending = False
            if identity["instance"] == _PROCESS_OWNER:
                if identity["pid"] != os.getpid() or retained is None or retained[0] != path:
                    raise ValueError("research cleanup owner is unavailable")
                _, raw, owner = retained
                try:
                    if isinstance(owner, _OwnedStream):
                        owner._stream.__exit__(None, None, None)
                    elif owner is not None:
                        interrupted = _retry_cleanup(_physical_stream(owner).close)
                        if interrupted is not None:
                            raise interrupted
                    elif raw is not None:
                        raw.attempted = False
                        raw.attempts = 0
                        raw()
                except BaseException as interrupted:
                    failure = interrupted
                finally:
                    if isinstance(owner, _OwnedStream) and owner._lock.locked():
                        release = _retry_cleanup(owner._lock.release, finished=lambda: not owner._lock.locked())
                        if release is not None:
                            failure = _first_cleanup_failure(failure, release)
                close_pending = _close_pending(raw, owner)
            elif identity["pid"] != os.getpid() and _process_alive(identity["pid"]):
                raise ValueError("research cleanup owner is still running")
            # A dead process's descriptors were closed by the OS. Never close
            # the marker's descriptor number in this process, even after reuse.
            deletion = _retry_cleanup(lambda: path.unlink(missing_ok=True))
            if deletion is not None:
                failure = _first_cleanup_failure(failure, deletion)
            if not close_pending and not path.exists():
                removal = _retry_cleanup(lambda: marker.unlink(missing_ok=True))
                if removal is not None:
                    failure = _first_cleanup_failure(failure, removal)
                if not marker.exists():
                    _PENDING_RESEARCH.pop(token, None)
                    recovered += 1
            if close_pending and failure is None:
                failure = OSError("research cleanup remains pending")
            if failure is not None:
                raise failure
        except BaseException as failure:
            original = _first_cleanup_failure(original, failure)
    if original is not None:
        if not isinstance(original, Exception):
            raise original
        raise _Refused(CLEANUP_FAILED, "research scratch cleanup remains pending") from None
    return recovered


@contextmanager
def _ledger_file(text: str) -> Iterator[Path]:
    """``text`` in a scratch file under ``G6_HOME`` for ECHA's own file reader, removed afterwards."""
    if not text.strip():
        raise _Refused(INPUT_INVALID, "ledger_jsonl is required: the ledger's JSON lines, one entry a line")
    fd = None
    scratch_path = None
    name = None
    owned_stream = None  # The transferred descriptor belongs only to this stream.
    raw_close = _RawClose()  # Construct the guard before any descriptor exists.
    original: BaseException | None = None
    failures: list[BaseException] = []
    state = _ScratchCleanup()

    def delete() -> BaseException | None:
        if state.delete_completed or state.delete_attempts >= 3:
            return None
        try:
            if scratch_path is not None:
                return _remove_scratch(scratch_path, failures, state)
            if name is not None:
                return _remove_scratch(folder.joinpath(name), failures, state)
        except BaseException as failure:
            if isinstance(failure, Exception):
                raise
            # An abort before entering the remover has not had its retry.
            with _cleanup_io(failure, failures):
                if scratch_path is not None:
                    _remove_scratch(scratch_path, failures, state)
                elif name is not None:
                    _remove_scratch(folder.joinpath(name), failures, state)
            return failure
        return None

    def cleanup() -> None:
        nonlocal original
        try:
            try:
                with _cleanup_io(original, failures):
                    if state.close_attempted or state.close_completed:
                        pass
                    elif owned_stream is not None:
                        state.close_attempted = True
                        exc = ((type(original), original, original.__traceback__)
                               if original is not None else (None, None, None))
                        try:
                            owned_stream.__exit__(*exc)
                        except BaseException as failure:
                            if not isinstance(failure, Exception):
                                # The call itself can be interrupted before the
                                # owner starts. Complete it synchronously before
                                # _cleanup_io records/preserves the primary.
                                with _cleanup_io(failure, failures):
                                    owned_stream.__exit__(*exc)
                            raise
                    elif raw_close is not None:
                        state.close_attempted = True
                        try:
                            raw_close()
                        except BaseException as failure:
                            if not raw_close.attempted:
                                with _cleanup_io(failure, failures):
                                    raw_close()
                            raise
            except BaseException as failure:
                # Deletion must use the winning close failure too, so its own
                # failure cannot displace a stop request during this finally.
                original = _first_cleanup_failure(original, failure)
                raise
            finally:
                state.close_completed = not _close_pending(raw_close, owned_stream)
                with _cleanup_io(original, failures):
                    try:
                        abort = delete()
                    except BaseException as failure:
                        if isinstance(failure, Exception):
                            raise
                        with _cleanup_io(failure, failures):
                            delete()
                        abort = failure
                    if abort is not None:
                        if original is None:
                            original = abort
                        raise abort
        except BaseException as failure:
            if original is None and isinstance(failure, Exception):
                original = failure
            raise

    try:
        try:
            folder = _scratch_folder()
            _recover_pending_research(folder)
            with _scratch_io():
                folder.mkdir(parents=True, exist_ok=True)
                # The finally owns the returned fd until the prebuilt guard
                # takes it in one assignment. No cleanup-path construction can
                # run before that handoff; a stop on the handoff closes it too.
                try:
                    fd, name = tempfile.mkstemp(suffix=".jsonl", dir=folder)
                    raw_close.fd = fd
                finally:
                    if fd is not None and raw_close.fd is None:
                        raw_close.fd = fd
                        with _cleanup_io(sys.exception(), failures):
                            raw_close()
                scratch_path = Path(name)
            with _scratch_io():
                owned_stream = os.fdopen(fd, "w", encoding="utf-8", newline="\n")
                owned_stream = _OwnedStream(owned_stream)
                stream = owned_stream
                out = stream.__enter__()
                out.write(text)
                with _cleanup_io(None, failures):
                    owned_stream.__exit__(None, None, None)
            yield scratch_path
        except BaseException as failure:
            original = failure
            raise
        finally:
            cleanup()
    except BaseException as failure:
        # Entry is not a step attempt. Finish steps the interrupted finalizer
        # never reached; its state skips completed or exhausted steps and keeps
        # the same per-step budgets when this is a second entry.
        original = _first_cleanup_failure(original, failure)
        with _cleanup_io(original, failures):
            cleanup()
        if original is not None:
            raise original
        raise
    finally:
        # This obligation survives both normal unwinding and interrupted entry
        # to the cleanup function. Keep the actual stream/raw owner alive too.
        if fd is not None and name is not None:
            with _cleanup_io(original, failures):
                path = scratch_path if scratch_path is not None else folder.joinpath(name)
                owner = owned_stream
                close_pending = _close_pending(raw_close, owner)
                if close_pending or path.exists():
                    _keep_pending(folder, path, raw_close, owner)
                    failure = _Refused(CLEANUP_FAILED, "research scratch cleanup remains pending")
                    if original is None:
                        raise failure
                    _note_cleanup(original, failure)
        # Publish the collected secondary status after cleanup or its recovery,
        # even when a failure was captured after the reporting wrapper returned.
        if failures and original is not None:
            try:
                original._g6_research_cleanup_failed = True
            except BaseException:
                pass


def _jsonl(entries: list[dict]) -> str:
    return "".join(json.dumps(entry, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n" for entry in entries)


def _echa_example(d: ResearchInput) -> dict[str, Any]:
    from g6.research.echa import Ledger, evaluate_claim, example, trace_claim

    ledger = Ledger()
    claims = example.build(ledger)
    said = [{"claim_id": claim_id, "expected": label, **evaluate_claim(ledger, claim_id)}
            for label, claim_id in claims.items()]
    return _answer("echa_example", d, synthetic=True, claims=said,
                   ledger_ok=trace_claim(ledger, claims["supported"])["ledger_ok"], head=ledger.head(),
                   ledger_jsonl=_jsonl(ledger.entries()))


def _echa_open(d: ResearchInput, path: Path) -> Any:
    from g6.research.echa import Ledger, LedgerError

    try:
        with _scratch_io():
            return Ledger(path, expect_head=d.expect_head)
    except LedgerError as exc:
        raise _Refused(LEDGER_BROKEN, f"the ledger does not open: {exc}", problems=[str(exc)]) from None


def _echa_verify(d: ResearchInput) -> dict[str, Any]:
    from g6.research.echa import Ledger

    with _ledger_file(d.ledger_jsonl) as path:
        _validate_echa_records(d.ledger_jsonl)
        with _scratch_io():
            problems = list(Ledger.audit(path, expect_head=d.expect_head))
            head = "" if problems else Ledger(path).head()
    if problems:
        raise _Refused(LEDGER_BROKEN, f"the ledger has {len(problems)} problem(s); the first: {problems[0]}",
                       problems=problems)
    return _answer("echa_verify_ledger", d, problems=[], head=head, anchored=d.expect_head is not None)


def _echa_claims(d: ResearchInput) -> dict[str, Any]:
    from g6.research.echa import evaluate_claim

    with _ledger_file(d.ledger_jsonl) as path:
        _validate_echa_records(d.ledger_jsonl)
        ledger = _echa_open(d, path)
        ids = d.claim_ids or [e["id"] for e in ledger.entries() if e["kind"] == "claim"]
        try:
            said = [{"claim_id": claim_id, **evaluate_claim(ledger, claim_id)} for claim_id in ids]
        except (KeyError, ValueError, TypeError) as exc:
            raise _Refused(INPUT_INVALID, f"a claim could not be evaluated: {exc}") from None
    return _answer("echa_evaluate_claims", d, claims=said, head=ledger.head())


def _echa_view(d: ResearchInput) -> dict[str, Any]:
    from g6.core.ledger import ChainLedger, LedgerError
    from g6.research.echa import certificate_view

    if d.certificate is None or not d.artifact_sha256:
        raise _Refused(INPUT_INVALID, "certificate and artifact_sha256 are required")

    def view(ledger: Any) -> dict:
        try:
            return certificate_view(d.certificate, artifact_sha256=d.artifact_sha256, ledger=ledger)
        except ValueError as exc:
            raise _Refused(INPUT_INVALID, str(exc)) from None

    if not d.ledger_jsonl:
        return _answer("echa_certificate_view", d, view=view(None), ledger_given=False)
    with _ledger_file(d.ledger_jsonl) as path:
        try:
            with _scratch_io():
                ledger = ChainLedger(path, expect_head=d.expect_head)
        except LedgerError as exc:
            raise _Refused(LEDGER_BROKEN, f"the issuer's ledger does not open: {exc}", problems=[str(exc)]) from None
        return _answer("echa_certificate_view", d, view=view(ledger), ledger_given=True)


def _mission(d: ResearchInput) -> Any:
    from g6.research.mission_bridge import IRRejected, MissionIR, fixtures

    if (d.mission is None) == (not d.fixture):
        raise _Refused(INPUT_INVALID, "give exactly one of mission (a MissionIR document) or fixture")
    try:
        return MissionIR.from_dict(fixtures.load(d.fixture) if d.fixture else d.mission)
    except IRRejected as exc:
        raise _Refused(INPUT_INVALID, f"the mission does not read: {exc}", problems=list(exc.problems)) from None


def _mission_validate(d: ResearchInput) -> dict[str, Any]:
    from g6.research.mission_bridge import OpFact, validate, fixtures

    ir = _mission(d)
    if d.catalogue is not None:
        try:
            catalogue = {op: OpFact(fact.get("effect", ""), fact.get("authority", "")) for op, fact in
                         d.catalogue.items()}
        except ValueError as exc:
            raise _Refused(INPUT_INVALID, f"catalogue: {exc}") from None
    else:
        catalogue = fixtures.replay_catalogue() if d.fixture else {}
    findings = [asdict(f) for f in validate(ir, catalogue)]
    if findings:
        raise _Refused(MISSION_FINDINGS, f"the mission screen found {len(findings)} problem(s); the first: "
                                         f"{findings[0]['code']} at {findings[0]['node']}", findings=findings,
                       mission_sha256=ir.sha256)
    return _answer("mission_validate", d, findings=[], mission_sha256=ir.sha256,
                   note="a pass of this screen only: the graph is well formed against this catalogue")


def _mission_replay(d: ResearchInput) -> dict[str, Any]:
    from g6.research.mission_bridge import fixtures
    from g6.research.mission_bridge.replay import replay

    ir = _mission(d)
    recording = fixtures.recording(d.fixture) if d.fixture else {}
    inputs = d.inputs if d.inputs is not None else recording.get("inputs", {})
    decisions = d.decisions if d.decisions is not None else recording.get("decisions", [])
    recorded = d.recorded if d.recorded is not None else recording.get("outputs", {})
    try:
        trace = replay(ir, inputs=inputs, decisions=decisions, recorded=recorded)
    except ValueError as exc:
        raise _Refused(INPUT_INVALID, str(exc)) from None
    return _answer("mission_replay", d, trace=asdict(trace), mission_sha256=ir.sha256,
                   note="a replay over recorded values: no operation ran, and the values are what was recorded")


def _value_at(case: Any, field: str) -> tuple[bool, Any]:
    value = case
    for key in field.split("."):
        if isinstance(value, Mapping) and key in value:
            value = value[key]
        elif isinstance(value, list) and key.isdigit() and int(key) < len(value):
            value = value[int(key)]
        else:
            return False, None
    return True, value


def _as_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, allow_nan=False)


def _holds(condition: Condition, case: Any) -> bool:
    found, value = _value_at(case, condition.field)
    if not found:
        return False
    if condition.op == "equals":
        return _as_json(value) == _as_json(condition.value)
    if condition.op == "in":
        if not isinstance(condition.value, list):
            raise TypeError("an 'in' condition's value is a list")
        return _as_json(value) in {_as_json(item) for item in condition.value}
    if isinstance(value, str) and isinstance(condition.value, str):
        return condition.value in value
    if isinstance(value, list):
        return _as_json(condition.value) in {_as_json(item) for item in value}
    raise TypeError(f"{condition.field} is neither text nor a list, so 'contains' cannot be read")


def _guard(conditions: list[Condition]) -> Callable[[Any], bool]:
    """The candidate guard the conditions state: it flags a case when any condition holds."""
    return lambda case: any(_holds(condition, case) for condition in conditions)


def _ahi_validate(d: ResearchInput) -> dict[str, Any]:
    from g6.research.ahi import AdaptationProposal, Control, validate_locally

    if d.proposal is None:
        raise _Refused(INPUT_INVALID, "proposal is required")
    lists = ("source_case_ids", "falsifiers", "touched_paths")
    try:
        proposal = AdaptationProposal(**{k: tuple(v) if k in lists and isinstance(v, list) else v
                                         for k, v in d.proposal.items()})
        controls = [Control(**control) for control in d.controls]
    except (TypeError, ValueError) as exc:
        raise _Refused(INPUT_INVALID, f"the proposal or a control does not read: {exc}") from None
    validation = validate_locally(proposal, _guard(d.guard), controls)
    said = {**asdict(validation), "digest": validation.digest}
    if validation.status != "local_validated":
        raise _Refused(NOT_VALIDATED, f"the candidate guard is {validation.status}: {'; '.join(validation.reasons)}",
                       validation=said)
    return _answer("ahi_validate_locally", d, validation=said,
                   note="local validation only; promotion stays behind g6.core.adaptation_gate")


_RUN: dict[str, Callable[[ResearchInput], dict[str, Any]]] = {
    "echa_example": _echa_example,
    "echa_verify_ledger": _echa_verify,
    "echa_evaluate_claims": _echa_claims,
    "echa_certificate_view": _echa_view,
    "mission_validate": _mission_validate,
    "mission_replay": _mission_replay,
    "ahi_validate_locally": _ahi_validate,
}


@component_maturity(
    "experimental",
    reason="research programmes (ECHA, the mission bridge, AHI) behind thin adapters; pure computation on the "
           "caller's records and synthetic fixtures; every answer labelled research and qualified-draft at most",
)
class ResearchBlock(AIBlock[ResearchInput, dict, dict]):
    """Run one research function on the caller's records and label the answer research. Never ``verified``."""

    __g6_block_contract__ = BlockContract(
        name="research",
        purpose="Research analyses: ECHA's claim rule, ledger check and audit view, the mission bridge's pre-run "
                "screen and replay, and AHI's local validation; never a product decision.",
        inputs_required_per_op={"echa_verify_ledger": ("ledger_jsonl",), "echa_evaluate_claims": ("ledger_jsonl",),
                                "echa_certificate_view": ("certificate", "artifact_sha256"),
                                "ahi_validate_locally": ("proposal", "controls", "guard")},
        outputs_per_op={op: ("label", "completion_state") for op in _RUN},
        bad_at=("deciding a requirement's status (the issuer does)", "promoting an adaptation",
                "showing a mission would work when run"),
        guarantees=("every answer is labelled research and qualified-draft at most",
                    "no network, model or program; no write outside G6_HOME"))

    def __init__(self, name: str = "research", state: dict | None = None) -> None:
        super().__init__(name=name, state=state or {})

    def screen_raw(self, raw: dict[str, Any]) -> Result[dict] | None:
        """Give known ops' ill-typed parameters the same research envelope as other input refusals.

        Unknown ops/fields and invalid Unicode keep the door's existing validation refusal. A successful screen
        never feeds raw input to infer: the registry still builds ResearchInput in the usual way.
        """
        op = raw.get("op")
        if op not in _RUN:
            return None
        try:
            ResearchInput.model_validate(raw, strict=True)
        except ValidationError as exc:
            errors = exc.errors(include_input=False, include_context=False, include_url=False)
            if any(error["type"] in ("extra_forbidden", "string_unicode") for error in errors):
                return None
            ids = {name: raw[name] for name in ("request_id", "run_id")
                   if isinstance(raw.get(name), str) and len(raw[name]) <= 100}
            data = ResearchInput(op=op, **ids)
            first = errors[0]
            field = ".".join(str(part) for part in first["loc"])
            return Result.ok(_answer(op, data, code=INPUT_INVALID, reason=f"{field}: {first['msg']}"))
        return None

    def infer(self, data: ResearchInput) -> Result[dict]:
        with _opted_in():
            try:
                # Ledger calls resolve their home once, inside _ledger_file.
                # Other calls also offer recovery without allocating scratch.
                if data.op not in {"echa_verify_ledger", "echa_evaluate_claims"} and not (
                        data.op == "echa_certificate_view" and data.ledger_jsonl):
                    _recover_pending_research(probe=True)
                if data.op == "ops":
                    return Result.ok(_answer("ops", data, ops=list(_OPS), sensitive=[]))
                if data.op == "help":
                    return Result.ok(_answer("help", data, help=[*_OPS.values(), _HOW]))
                _validate_params(data)
                return Result.ok(_RUN[data.op](data))
            except _Refused as refused:
                return Result.ok(_answer(data.op, data, code=refused.code, reason=refused.reason,
                                         cleanup_failed=bool(getattr(refused, "_g6_research_cleanup_failed", False)),
                                         **refused.fields))
            except PathRefused as exc:
                return Result.ok(_answer(data.op, data, code=INPUT_INVALID,
                                         reason=f"{_STORAGE_PREFIX}{exc}",
                                         cleanup_failed=bool(getattr(exc, "_g6_research_cleanup_failed", False))))
            except (TypeError, ValueError, OverflowError) as exc:
                code = LEDGER_BROKEN if data.op in ("echa_verify_ledger", "echa_evaluate_claims") else INPUT_INVALID
                return Result.ok(_answer(data.op, data, code=code, reason=f"the research input does not read: {exc}",
                                         cleanup_failed=bool(getattr(exc, "_g6_research_cleanup_failed", False))))


__all__ = ["FIXTURES", "INPUT_INVALID", "LEDGER_BROKEN", "MISSION_FINDINGS", "NOT_VALIDATED", "RESEARCH_ONLY",
           "Condition", "ResearchBlock", "ResearchInput"]
