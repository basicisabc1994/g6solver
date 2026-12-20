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
path-free note and warning; without an active exception, failed cleanup is a storage refusal. Each scratch run
has a directory owned by its PID and process start time. Ledger calls and doctor sweep only provably dead owners.
Unresolved dead-run removal is pending; doctor warns without claiming the scratch is clean.
LIMIT: an interrupted run may leave its scratch until the next ledger call or doctor sweeps it. A live owner is
never touched or waited for; unknown ownership is left alone. No op reads a path the caller names.
"""
from __future__ import annotations

import errno
import json
import logging
import os
import re
import stat
import shutil
import sys
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from collections import Counter
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from g6.core.decoder_limits import json_value as _decode_json
from g6.core.ai_block import AIBlock
from g6.core.block_contract import BlockContract
from g6.core.maturity import component_maturity
from g6.core.outbound_privacy import (
    _OUTBOUND_FIELD_CHARS,
    _STORAGE_FALLBACK,
    _STORAGE_PREFIX,
    _WITHHELD,
    outbound_text as _outbound_text,
)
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
            entry = _decode_json(line)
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


_CALL_SCRATCH_FOLDER: ContextVar[Path | None] = ContextVar("research_scratch_folder", default=None)
_OUTBOUND_DEPTH = 64
_OUTBOUND_ITEMS = 100_000
_OUTBOUND_CHARS = 2_000_000


def _outbound(value: Any) -> Any:
    """Iterative envelope privacy pass, bounded in depth, visits and text size.

    Over-budget subtrees are withheld without traversing them. Tuple values
    become JSON arrays. Colliding keys receive stable, collision-free indices so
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
            masked_counts = Counter(masked for _, masked, _ in entries)
            original_keys = {key for key, _, _ in entries if isinstance(key, str)}
            reserved = set(masked_counts) | original_keys
            result: dict[str, Any] = {}
            parent[slot] = result
            children = []
            for index, (key, masked, child) in enumerate(entries):
                if (masked_counts[masked] > 1 or masked in result
                        or (key != masked and masked in original_keys)):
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


def _scratch_folder() -> Path:
    """Resolve and gate one home's scratch folder for the whole call."""
    from g6.core.storage import contained, g6_home

    def local_spelling(text: str) -> str:
        """One lexical gate, before even expanduser can inspect a configured root."""
        if os.name != "nt":
            # A double leading slash can name an implementation-defined network
            # root. Keep Windows share/device spellings and rewritten parents
            # out of the POSIX branch too, before any lookup follows them.
            if (not text.startswith("/") or text.startswith("//") or "\\" in text
                    or re.search(r"[\x00-\x1f\x7f]", text)
                    or os.path.normpath(text) != text):
                raise PathRefused("home unavailable: a local absolute state home is required")
            return text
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
        key = text.casefold() if os.name == "nt" else text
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
        home = g6_home()
        # Check the one returned object too, including the default home, before
        # contained or any native filesystem operation sees it.
        text = local_spelling(str(home))
        if str(home) != text:
            home = Path(text)
        # One walk covers home and the scratch ancestry before containment can
        # follow a reparse. Sweep and allocation reuse the resolved folder.
        local_links(str(home / "research" / "scratch"))
    except PathRefused:
        raise
    except Exception:
        raise PathRefused("home unavailable: the default home could not be determined") from None
    # Use the very object checked above. state_path() would look up home again.
    return contained(home, "research/scratch")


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
        return failure
    return original


def _process_start(pid: int) -> int | None:
    """Windows creation FILETIME, None for a dead PID, OSError for unknown.

    Only standard-library ctypes is used. Query the creation time and exit code
    on the same process handle so PID reuse cannot splice two observations.
    No signal is sent and no descriptor number is retained or closed.
    """
    if os.name != "nt":
        raise OSError("research scratch owner cannot be checked on this host")
    import ctypes
    from ctypes import wintypes

    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    api.OpenProcess.restype = wintypes.HANDLE
    api.GetProcessTimes.argtypes = [wintypes.HANDLE, *([ctypes.POINTER(wintypes.FILETIME)] * 4)]
    api.GetProcessTimes.restype = wintypes.BOOL
    api.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    api.GetExitCodeProcess.restype = wintypes.BOOL
    api.CloseHandle.argtypes = [wintypes.HANDLE]
    api.CloseHandle.restype = wintypes.BOOL
    handle = api.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        if ctypes.get_last_error() == 87:  # ERROR_INVALID_PARAMETER: PID does not exist
            return None
        raise OSError("research scratch owner could not be checked")
    try:
        created, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
        if not api.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited),
                                   ctypes.byref(kernel), ctypes.byref(user)):
            raise OSError("research scratch owner could not be checked")
        code = wintypes.DWORD()
        if not api.GetExitCodeProcess(handle, ctypes.byref(code)):
            raise OSError("research scratch owner could not be checked")
        if code.value != 259 or exited.dwHighDateTime or exited.dwLowDateTime:  # STILL_ACTIVE
            return None
        return (created.dwHighDateTime << 32) | created.dwLowDateTime
    finally:
        api.CloseHandle(handle)


_RUN_OWNER = re.compile(r"([1-9][0-9]{0,9})-([1-9][0-9]{0,19})-[0-9a-f]{32}")


def _is_absence(failure: OSError) -> bool:
    """Windows also maps unreachable storage to ENOENT; that is not absence."""
    return failure.errno in (errno.ENOENT, errno.ENOTDIR) and (
        os.name != "nt" or getattr(failure, "winerror", None) in (None, 2, 3)
    )


def _removed_by_peer(run: Path, deadline: float) -> bool:
    """Only explicit absence is success; unreadable/delete-pending is unknown.

    Recheck at most eleven times, sharing one second of retry waiting across
    the entire sweep. Never retry deletion or wait on an owner's liveness.
    """
    for attempt in range(11):
        try:
            os.lstat(run)
        except OSError as failure:
            if _is_absence(failure):
                return True
        except Exception:
            pass  # Any other observation is unknown, never evidence of absence.
        remaining = deadline - time.monotonic()
        if attempt == 10 or remaining <= 0:
            break
        time.sleep(min(0.1, remaining))
    return False


def _sweep_research_scratch(folder: Path) -> tuple[int, int]:
    """Remove only plain run directories whose PID/start owner is provably dead.

    Return (removed, pending). Unknown/malformed/live owners are left alone and
    never block a call. Concurrent sweepers need no lock: absence is success.
    A failed removal is rechecked with lstat; ENOENT/ENOTDIR establishes absence
    only with winerror None/2/3 on Windows. Unreadable entries with dead owners
    and failed removals without confirmed absence are pending, never known clean.
    All failed removals share a one-second retry deadline and bounded attempts.
    The caller supplies its gated home's resolved scratch folder. The sweep
    never looks up, gates or resolves home again.
    No journal, retained object, or reusable numeric fd participates in recovery.
    """
    removed = pending = 0
    deadline = None
    try:
        runs = list(folder.iterdir())
    except FileNotFoundError as failure:
        return removed, 0 if _is_absence(failure) else 1
    except Exception:
        return removed, 1
    for run in runs:
        match = _RUN_OWNER.fullmatch(run.name)
        if match is None:
            continue
        pid, start = int(match[1]), int(match[2])
        if pid > 0xFFFFFFFF or start > 0xFFFFFFFFFFFFFFFF:
            continue
        try:
            found = run.lstat()
        except Exception as failure:
            if isinstance(failure, OSError) and _is_absence(failure):
                continue  # A peer removed the entry after enumeration.
            found = None  # Check ownership before reporting unreadability.
        if found is not None and (
                not stat.S_ISDIR(found.st_mode) or stat.S_ISLNK(found.st_mode)
                or getattr(found, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            continue
        try:
            current = _process_start(pid)
        except Exception:
            continue  # Unreadable ownership is not evidence of death.
        if current is not None and current == start:
            continue
        if found is None:
            pending += 1
            continue  # A dead owner does not make an unreadable entry safe to delete.
        try:
            shutil.rmtree(run)
            removed += 1
        except Exception:
            if deadline is None:
                deadline = time.monotonic() + 1.0
            if not _removed_by_peer(run, deadline):
                pending += 1
    return removed, pending


@contextmanager
def _ledger_file(text: str) -> Iterator[Path]:
    """One run directory, one stream close and one best-effort directory deletion.

    A stop can interrupt any instruction. Any remaining scratch is discoverable
    by its owner's PID and creation time after that process dies. Never replay a
    close or retry a numeric fd, even if an earlier close did not return.
    """
    if not text.strip():
        raise _Refused(INPUT_INVALID, "ledger_jsonl is required: the ledger's JSON lines, one entry a line")
    run = None
    run_info = None
    stream = None
    created_path = None
    created_info = None
    creation_checked = False
    original: BaseException | None = None
    try:
        # infer owns the call's checked folder; direct helper users still gate
        # their own home. Context-local state keeps concurrent calls separate.
        folder = _CALL_SCRATCH_FOLDER.get()
        if folder is None:
            folder = _scratch_folder()
        with _scratch_io():
            from g6.core.semantic import _final_path
            from g6.core.storage import _lstat, _opened_inside

            # _scratch_folder inspected links before resolving the home once.
            # Reuse that pinned home, even if its original spelling was a local
            # junction. Later checks must never resolve the root again.
            home = folder.parents[1]

            def checked(path: Path) -> None:
                try:
                    if not path.is_absolute() or (path != home and home not in path.parents):
                        raise PathRefused("research scratch is outside its pinned home")
                    # Check from the drive root before traversing any reparse
                    # point, including a replacement of the pinned home itself.
                    for part in (*reversed(path.parents), path):
                        found = _lstat(part)
                        if found is not None and (
                                stat.S_ISLNK(found.st_mode)
                                or getattr(found, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                            raise PathRefused("research scratch has a linked path component")
                    # This checks open's spelling and root identity against the
                    # already resolved home without calling Path.resolve again.
                    if _opened_inside(home, path) is None:
                        raise PathRefused("research scratch is outside its pinned home")
                except PathRefused:
                    raise _Refused(LEDGER_BROKEN, "research scratch path could not be kept inside home") from None

            def opened_path(fd: int) -> Path:
                final = _final_path(fd)
                # The native handle API returns a verbatim path. Only a local
                # drive prefix may be dropped; checked refuses other forms.
                if re.match(r"^\\\\\?\\[A-Za-z]:\\", final):
                    final = final[4:]
                return Path(final)

            def validate_opened(fd: int) -> None:
                nonlocal created_path
                if created_info is None or not os.path.samestat(created_info, os.fstat(fd)):
                    raise _Refused(LEDGER_BROKEN, "research scratch stream changed during creation")
                created_path = opened_path(fd)
                checked(created_path)
                checked(scratch_path)
                if created_path != scratch_path or not os.path.samestat(created_info, scratch_path.lstat()):
                    raise _Refused(LEDGER_BROKEN, "research scratch changed during creation")

            def opener(path: str, flags: int) -> int:
                nonlocal created_info
                # builtin open calls this after any wrapper has run, immediately
                # before OS creation. The mode still supplies O_EXCL.
                checked(Path(path))
                fd = os.open(path, flags, 0o600)
                try:
                    created_info = os.fstat(fd)
                    validate_opened(fd)
                    return fd
                except BaseException as failure:
                    try:
                        os.close(fd)  # ownership has not yet passed to open
                    except BaseException as cleanup:
                        primary = _first_cleanup_failure(failure, cleanup)
                        _note_cleanup(primary, cleanup)
                        raise primary
                    raise

            start = _process_start(os.getpid())
            if start is None or start <= 0:
                raise PathRefused("research scratch owner could not be determined")
            checked(folder)
            folder.mkdir(parents=True, exist_ok=True)
            candidate = folder / f"{os.getpid()}-{start}-{uuid.uuid4().hex}"
            checked(candidate)
            candidate.mkdir()
            run = candidate  # cleanup owns only a directory this call made
            run_info = run.lstat()
            scratch_path = run / "ledger.jsonl"
            checked(scratch_path)
            stream = open(scratch_path, "x", encoding="utf-8", newline="\n", opener=opener)
            # The opener checks its OS descriptor before open owns it. Keep the
            # returned stream's contract to write, flush and one close only.
            creation_checked = True
            stream.write(text)
            stream.flush()  # ECHA reads the file while this object still owns it.
        yield scratch_path
    except BaseException as failure:
        original = failure
        raise
    finally:
        # No retry or entry-recovery machinery. Each operation is attempted
        # once; rank every observed failure before deciding what escapes.
        body_failed = original is not None
        cleanup_failures: list[BaseException] = []
        try:
            if stream is not None:
                try:
                    stream.close()
                except BaseException as failure:
                    cleanup_failures.append(failure)
                    original = _first_cleanup_failure(original, failure)
        finally:
            if run is not None:
                try:
                    if creation_checked:
                        shutil.rmtree(run)
                    else:
                        # A refused open may have created a file outside home.
                        # Remove only that same regular file, never a replacement
                        # or a pre-existing file, and never traverse the run.
                        if created_path is not None and created_info is not None:
                            found = created_path.lstat()
                            if (stat.S_ISREG(found.st_mode) and created_info.st_ino
                                    and os.path.samestat(created_info, found)):
                                created_path.unlink()
                        found = run.lstat()
                        if (run_info is not None and run_info.st_ino
                                and os.path.samestat(run_info, found)
                                and not getattr(found, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                                and not stat.S_ISLNK(found.st_mode)):
                            run.rmdir()
                except BaseException as failure:
                    cleanup_failures.append(failure)
                    original = _first_cleanup_failure(original, failure)
        if cleanup_failures and original is not None:
            if not body_failed and isinstance(original, OSError):
                reported = PathRefused("the file system refused a scratch operation")
                for failure in cleanup_failures:
                    _note_cleanup(reported, failure)
                raise reported from None
            # Rank first, then record each actual cleanup failure exactly once
            # on the exception that escapes, including a cleanup stop.
            for failure in cleanup_failures:
                _note_cleanup(original, failure)
        if original is not None:
            raise original


def _jsonl(entries: list[dict]) -> str:
    return "".join(json.dumps(entry, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n" for entry in entries)


def _echa_example(d: ResearchInput) -> dict[str, Any]:
    from g6.research.echa import Ledger, evaluate_claim, example, trace_claim

    ledger = Ledger()
    claims = example.build(ledger)
    said = [{"claim_id": claim_id, "expected": label, **evaluate_claim(ledger, claim_id)}
            for label, claim_id in claims.items()]
    try:
        return _answer("echa_example", d, synthetic=True, claims=said,
                       ledger_ok=trace_claim(ledger, claims["supported"])["ledger_ok"], head=ledger.head(),
                       ledger_jsonl=_jsonl(ledger.entries()))
    except (RecursionError, MemoryError):
        raise _Refused(LEDGER_BROKEN, "a JSON record exceeds decoder limits") from None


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
        try:
            ids = d.claim_ids or [e["id"] for e in ledger.entries() if e["kind"] == "claim"]
        except (RecursionError, MemoryError):
            raise _Refused(LEDGER_BROKEN, "a JSON record exceeds decoder limits") from None
        try:
            said = [{"claim_id": claim_id, **evaluate_claim(ledger, claim_id)} for claim_id in ids]
        except (KeyError, ValueError, TypeError) as exc:
            raise _Refused(INPUT_INVALID, f"a claim could not be evaluated: {exc}") from None
    try:
        head = ledger.head()
    except (RecursionError, MemoryError):
        raise _Refused(LEDGER_BROKEN, "a JSON record exceeds decoder limits") from None
    return _answer("echa_evaluate_claims", d, claims=said, head=head)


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
        except (LedgerError, RecursionError, MemoryError) as exc:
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


def _uses_ledger(op: str, ledger_jsonl: Any) -> bool:
    """Only ledger operations need a home, including their validation refusals."""
    return op in {"echa_verify_ledger", "echa_evaluate_claims"} or (
        op == "echa_certificate_view" and bool(ledger_jsonl)
    )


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
            storage_refusal = None
            if _uses_ledger(op, raw.get("ledger_jsonl")):
                try:
                    _sweep_research_scratch(_scratch_folder())
                except PathRefused as refused:
                    storage_refusal = f"{_STORAGE_PREFIX}{refused}"
            errors = exc.errors(include_input=False, include_context=False, include_url=False)
            if any(error["type"] in ("extra_forbidden", "string_unicode") for error in errors):
                return None
            ids = {name: raw[name] for name in ("request_id", "run_id")
                   if isinstance(raw.get(name), str) and len(raw[name]) <= 100}
            data = ResearchInput(op=op, **ids)
            if storage_refusal is not None:
                return Result.ok(_answer(op, data, code=INPUT_INVALID, reason=storage_refusal))
            first = errors[0]
            field = ".".join(str(part) for part in first["loc"])
            return Result.ok(_answer(op, data, code=INPUT_INVALID, reason=f"{field}: {first['msg']}"))
        return None

    def infer(self, data: ResearchInput) -> Result[dict]:
        with _opted_in():
            token = _CALL_SCRATCH_FOLDER.set(None)
            try:
                if _uses_ledger(data.op, data.ledger_jsonl):
                    folder = _scratch_folder()
                    _CALL_SCRATCH_FOLDER.set(folder)
                    _sweep_research_scratch(folder)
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
            finally:
                _CALL_SCRATCH_FOLDER.reset(token)


__all__ = ["FIXTURES", "INPUT_INVALID", "LEDGER_BROKEN", "MISSION_FINDINGS", "NOT_VALIDATED", "RESEARCH_ONLY",
           "Condition", "ResearchBlock", "ResearchInput"]
