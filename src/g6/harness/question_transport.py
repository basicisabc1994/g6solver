# SPDX-License-Identifier: Apache-2.0
"""The scripted-question contract (W2 steps 14 and 15): how an admitted ``ask`` would reach a respondent that is not a
person, with no dialog. Nothing in G6 mounts a transport, so by default every dispatch records ``unavailable`` and no
question is asked: there is no fallback, no dialog and no answer made up by the harness.

A custodian mounts a transport in Python (``mount``): ``ask(question, binding) -> Reply``, taking the selected question
text and an opaque binding and returning inert answer bytes with a custody digest. A session has three slots, counted in
its folder and never reset by a continuation; a repeat, a ``not_stated`` reply, a timeout, an error and a direct dispatch
without a transport each use one. A Stop whose transport was withdrawn defers without dispatching or spending a slot.
A fourth dispatch records ``cap_refused`` and sends nothing. The answer's bytes are kept
once, under their own SHA-256, beside the session's other artifacts; events carry digests only.

An answer is inert. It is not a person's confirmation, a test oracle or evidence that anything is right: this module
never builds a ``question_store.Answer``, never calls its ``confirm``, mints no confirmed expectation and gives the
learning stores nothing. It may inform the author's next attempt, and that is all.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from g6.core.decoder_limits import json_value as _decode_json

MAX_QUESTIONS = 3
MAX_SECONDS = 10.0
MAX_ANSWER_BYTES = 16 * 1024
SLOTS = "question_slots.json"
ANSWERS = "answers"
RESULTS = ("answered", "not_stated", "refused", "unavailable", "error")
_STORED = ("written", "duplicate")


@dataclass(frozen=True)
class Reply:
    """What a transport returns: ``result`` (one of ``RESULTS``), the answer's bytes for ``answered``, and the
    custodian's digests for its own custody receipt and manifests. Never an approval of an option."""
    result: str
    answer: bytes = b""
    custody_sha256: str = ""
    body_manifest_sha256: str = ""
    span_manifest_sha256: str = ""


class Transport(Protocol):
    def ask(self, question: str, binding: str) -> Reply: ...


@dataclass(frozen=True)
class Dispatch:
    """One dispatch as recorded. ``answer`` is inert bytes ("" unless answered); ``ordinal`` is the slot it used
    (the refused one's number for ``cap_refused``)."""
    status: str
    ordinal: int
    result: str = "unavailable"
    answer: bytes = b""
    answer_sha256: str = ""
    dispatch_event: str = ""
    answer_event: str = ""


_MOUNTED: Transport | None = None
_MOUNT_LOCK = threading.RLock()
# Only live dispatches retain a mirror of successful .state writes. It supplies
# the redo write before any post-receipt read, never recovery admission. The
# mount lock serializes this mirror with newer reservations and terminal cleanup.
_LIVE_STATES: dict[Path, dict] = {}
# Keep live observer boundaries available for retries; ordinary EventBoundary attribution is
# also in the intent, so reopening in another process does not depend on this cache.
_START_BOUNDARIES: dict[Path, object] = {}
_RECOVERY_REFUSED = "question_recovery_refused"
_RECOVERY_UNKNOWN = "question_recovery_unknown"
MAX_EVIDENCE_BYTES = 1024 * 1024
MAX_EVIDENCE_DEPTH = 64


class RecoveryRefused(OSError):
    """Definitively inadmissible evidence; only operator reconciliation may clear it."""


class RecoveryUnknown(OSError):
    """A retryable failure; no new dispatch or Stop allowance is authorized."""


class RecoveryAttemptFailed(RecoveryUnknown):
    """A locked cleanup attempt failed; its caller decides the retry region."""


class OwedWriteFailed(RecoveryUnknown):
    """Write-ahead debt is retained; copying it is an uncounted transient (Q4)."""


class EvidenceCap(RecoveryRefused):
    """Evidence exceeds a pre-decode resource bound."""


def _evidence_bytes(path: Path) -> bytes:
    # Refuse oversized files before allocating/decoding them. Check again after
    # reading: a file that grew since stat still cannot reach the JSON decoder.
    try:
        if path.stat().st_size > MAX_EVIDENCE_BYTES:
            raise EvidenceCap(_RECOVERY_REFUSED)
        data = path.read_bytes()
    except EvidenceCap:
        raise
    except FileNotFoundError:
        raise
    except MemoryError as exc:
        raise EvidenceCap(_RECOVERY_REFUSED) from exc
    except OSError as exc:
        raise RecoveryUnknown(f"{_RECOVERY_UNKNOWN}: {exc}") from exc
    if len(data) > MAX_EVIDENCE_BYTES:
        raise EvidenceCap(_RECOVERY_REFUSED)
    return data


def _decode_evidence(data: bytes):
    """Scan nesting iteratively BEFORE invoking Python's recursive JSON decoder.

    Decode first to normalize UTF-8/16/32 exactly as json.loads does. Brackets
    in strings (including escaped quotes and backslashes) do not affect depth.
    The JSON decoder still validates syntax; this scan grants no schema authority.
    """
    if len(data) > MAX_EVIDENCE_BYTES:
        raise EvidenceCap(_RECOVERY_REFUSED)
    text = data.decode(json.detect_encoding(data))
    depth, quoted, escaped = 0, False, False
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "[{":
            depth += 1
            if depth > MAX_EVIDENCE_DEPTH:
                raise EvidenceCap(_RECOVERY_REFUSED)
        elif char in "]}":
            depth -= 1
    try:
        return _decode_json(text)
    except (RecursionError, MemoryError) as exc:
        raise EvidenceCap(_RECOVERY_REFUSED) from exc


@contextmanager
def recovery_lock():
    """A busy recovery lock is uncertainty, never permission to spend or mutate."""
    if not _MOUNT_LOCK.acquire(blocking=False):
        raise RecoveryUnknown(_RECOVERY_UNKNOWN)
    try:
        yield
    finally:
        _MOUNT_LOCK.release()


def _owner(value) -> bool:
    return (isinstance(value, dict) and set(value) == {"request_id", "nonce"}
            and _hex(value["request_id"]) and _hex(value["nonce"]))


RECOVERY_ARTIFACTS = ("state", "backup", "marker", "intent")


def owned_by(artifact, ledger: Path, owner):
    """The single recovery I/O gate: validate the WHOLE evidence set before any use.

    A string reads checked evidence; (kind, operation, value) requests a mutation.
    Even terminal cleanup must pass this gate. Unpublished .tmp files are staging,
    never recovery authority. No caller opens a recovery file itself.

    Backups are envelopes so copying only the bytes (even an identical old primary)
    cannot launder another ledger's evidence through a local marker. A legacy
    primary's initial record id is its exact-byte digest; reservations carry that id
    in the primary thereafter. Rollback preserves legacy bytes, including no id.
    """
    ledger = Path(ledger)
    if artifact == "state_ledger":
        # Resolve a published state file's mirror key without rereading evidence.
        return ledger.with_name(ledger.name.removesuffix(".state")).resolve()
    paths = {kind: ledger.with_name(ledger.name + suffix) for kind, suffix in
             (("state", ".state"), ("backup", ".restore"),
              ("marker", ".restore.state"), ("intent", ".intent"))}
    if isinstance(artifact, tuple) and artifact[:2] == ("intent", "owe"):
        # The admitted live intent is the write-ahead carrier. Do not read .state
        # here: that read is allowed to fail after the receipt (F1).
        intent, owed = artifact[2]
        try:
            current = _decode_evidence(_evidence_bytes(paths["intent"]))
        except FileNotFoundError:
            return  # A later dispatch already consumed this start; use its live .state.
        except (ValueError, UnicodeError) as exc:
            raise RecoveryRefused(_RECOVERY_REFUSED) from exc
        if current != intent:
            # Overlapping replies retain the existing newer-reservation merge
            # protocol. Never replace a newer start with the delayed one's intent.
            owned_by("inventory", ledger, None)
            return
        if (current.get("step") != "started" or current.get("owner") != owner or not _valid_owed(owed)
                or owed["owner"] != owner or owed["ordinal"] != current["reservation"]["used"]):
            raise RecoveryRefused(_RECOVERY_REFUSED)
        _atomic_slot_file(paths["intent"], json.dumps(dict(current, owed_answer=owed)).encode("utf-8"))
        return
    if artifact == "owed_answer" or (isinstance(artifact, tuple) and artifact[:2] == ("state", "owe")):
        # A reply's redo record must precede the fallible primary read. These
        # state-only operations still live inside the single recovery I/O gate.
        try:
            live = _LIVE_STATES.get(ledger.resolve())
            # A mirror survives read transients, never deletion of its authority.
            paths["state"].stat()
            state = (dict(live["state"]) if artifact != "owed_answer" and live and live["state"] is not None
                     else _decode_evidence(_evidence_bytes(paths["state"])))
        except FileNotFoundError:
            if artifact == "owed_answer":
                return False
            raise RecoveryUnknown(_RECOVERY_UNKNOWN) from None
        except (ValueError, UnicodeError) as exc:
            raise RecoveryRefused(_RECOVERY_REFUSED) from exc
        if not isinstance(state, dict):
            raise RecoveryRefused(_RECOVERY_REFUSED)
        if artifact == "owed_answer":
            return "owed_answer" in state
        intent, owed = artifact[2]
        identity = state.get("ledger_id")
        if (not _valid_owed(owed) or owed["owner"] != intent["owner"]
                or not isinstance(identity, dict) or set(identity) != {"path_sha256", "record_id"}
                or identity["path_sha256"] != hashlib.sha256(
                    os.path.normcase(os.path.abspath(ledger)).encode("utf-8")).hexdigest()
                or not _hex(identity["record_id"]) or identity != intent["ledger_id"]
                or not _owner(state.get("owner")) or type(state.get("generation")) is not int
                or state["generation"] < intent["generation"]):
            raise RecoveryRefused(_RECOVERY_REFUSED)
        existing = state.get("owed_answer")
        if existing and existing["ordinal"] > owed["ordinal"]:
            return  # A delayed older reply cannot displace a newer owed checkpoint.
        state["owed_answer"] = owed
        _atomic_slot_file(paths["state"], json.dumps(state).encode("utf-8"))
        return
    records = {}
    for kind, path in paths.items():
        try:
            records[kind] = _decode_evidence(_evidence_bytes(path))
            if not isinstance(records[kind], dict):
                raise RecoveryRefused(_RECOVERY_REFUSED)
        except FileNotFoundError:
            records[kind] = None
        except (ValueError, UnicodeError) as exc:
            raise RecoveryRefused(_RECOVERY_REFUSED) from exc

    # Prospective intents pass exactly the same admission as persisted ones.
    # Nothing is written until the entire candidate set, including freshness,
    # has passed this single gate.
    if isinstance(artifact, tuple) and artifact[:2] == ("intent", "admit"):
        if records["intent"] is not None:
            raise RecoveryRefused(_RECOVERY_REFUSED)
        records["intent"] = _decode_evidence(json.dumps(artifact[2]).encode("utf-8"))

    address = hashlib.sha256(os.path.normcase(os.path.abspath(ledger)).encode("utf-8")).hexdigest()
    unreadable = primary_error = False
    try:
        primary = _evidence_bytes(ledger)
    except FileNotFoundError:
        primary = b""
    except EvidenceCap:
        primary, unreadable = b"", True
    except OSError:
        primary_error = True
        primary, unreadable = b"", True
    value = {}
    try:
        if unreadable:
            raise ValueError("unreadable primary")
        value = _decode_evidence(primary) if primary else {}
        if not isinstance(value, dict):
            raise ValueError("invalid primary")
        record_id = value.get("record_id", hashlib.sha256(primary).hexdigest())
        if not _hex(record_id):
            raise ValueError("invalid primary record id")
    except EvidenceCap:
        unreadable, record_id = True, None
    except (ValueError, UnicodeError):
        record_id = None  # Only bound in-progress recovery may repair an unreadable primary.

    state = records["state"]
    if state is None:
        if records["intent"] is not None and records["intent"].get("step") == "started":
            raise RecoveryUnknown(_RECOVERY_UNKNOWN)
        # After the documented operator step, the unchanged primary retains the
        # generation fence even though all recovery sidecars have been removed.
        state = dict(generation=value.get("generation", 0), mid_write=False)
    if (not isinstance(state, dict) or type(state.get("generation")) is not int
            or state["generation"] < 0 or type(state.get("mid_write")) is not bool):
        raise RecoveryRefused(_RECOVERY_REFUSED)
    # Absence is the ONLY legacy spelling. None, partial and wrong-type owners refuse.
    outcomes = ("ledger", "unconfirmed", "restoring", "restored", "cancelled", "started")
    if "owner" in state and (not _owner(state["owner"]) or state.get("start_outcome") not in outcomes):
        raise RecoveryRefused(_RECOVERY_REFUSED)
    if "owed_answer" in state:
        owed = state["owed_answer"]
        if "owner" not in state or not _valid_owed(owed):
            raise RecoveryRefused(_RECOVERY_REFUSED)
    # Older internal writers may publish a record without its id during the
    # guarded write. _finish_slots installs the id before declaring it complete.
    if (state["mid_write"] and isinstance(value, dict) and "record_id" not in value
            and isinstance(state.get("ledger_id"), dict)):
        record_id = None

    binding = None
    for kind, record in records.items():
        if record is None:
            continue
        if kind == "state" and "owner" not in state:
            continue
        if not isinstance(record, dict) or not _owner(record.get("owner")):
            raise RecoveryRefused(_RECOVERY_REFUSED)
        identity = record.get("ledger_id")
        if (not isinstance(identity, dict) or set(identity) != {"path_sha256", "record_id"}
                or identity["path_sha256"] != address or not _hex(identity["record_id"])
                or (record_id is not None and identity["record_id"] != record_id)
                or (binding is not None and identity != binding)):
            raise RecoveryRefused(_RECOVERY_REFUSED)
        binding = identity
    binding = binding or dict(path_sha256=address, record_id=record_id)
    # Primary corruption alone is a spent-cap condition, not recovery evidence.
    # The recovery gate must not suppress its historical cap_refused audit row.

    intent, marker, backup = (records[key] for key in ("intent", "marker", "backup"))
    if intent is not None:
        boundary_keys = {"project", "task", "run", "session_id", "phase", "invocation_id"}
        intent_keys = {"version", "request_id", "owner", "prior_owner", "ledger", "ledger_id", "reservation",
                       "backup", "generation", "absent", "restore_sha256", "boundary", "channel", "reason",
                       "published", "dispatch_event", "step"}
        required_types = {"version": int, "request_id": str, "owner": dict, "ledger": str, "ledger_id": dict,
                          "reservation": dict, "backup": str, "generation": int, "absent": bool,
                          "restore_sha256": str, "boundary": dict, "channel": str, "reason": str,
                          "published": bool, "dispatch_event": str, "step": str}
        if (set(intent) - {"owed_answer", "settled_non_answer"} != intent_keys
                or any(type(intent.get(key)) is not kind for key, kind in required_types.items())
                or intent["version"] != 1
                or intent.get("ledger") != os.path.normcase(os.path.abspath(ledger))
                or intent.get("request_id") != intent["owner"]["request_id"]
                or type(intent.get("generation")) is not int or intent["generation"] < 1
                or intent.get("backup") != paths["backup"].name
                or type(intent.get("absent")) is not bool or not _hex(intent.get("restore_sha256"))
                or type(intent.get("published")) is not bool
                or intent.get("channel") not in ("scripted", "unavailable")
                or intent.get("reason") not in ("decision_unrecorded", "worker_not_started")
                or (intent.get("dispatch_event") != "" and not _hex(intent.get("dispatch_event")))
                or not isinstance(intent.get("reservation"), dict)
                or type(intent["reservation"].get("used")) is not int
                or not 1 <= intent["reservation"]["used"] <= MAX_QUESTIONS
                or type(intent["reservation"].get("generation")) is not int
                or intent["reservation"]["generation"] != intent["generation"]
                or intent["reservation"].get("record_id") != binding["record_id"]
                or not isinstance(intent.get("boundary"), dict)
                or set(intent["boundary"]) != boundary_keys
                or any(type(intent["boundary"][key]) is not str for key in boundary_keys - {"invocation_id"})
                or (intent["boundary"]["invocation_id"] is not None
                    and type(intent["boundary"]["invocation_id"]) is not str)
                or "prior_owner" not in intent
                or (intent["prior_owner"] is not None and not _owner(intent["prior_owner"]))
                or intent.get("step") not in ("intent", "reserved", "publishing", "published", "starting",
                                              "restored", "cancelled", "started")):
            raise RecoveryRefused(_RECOVERY_REFUSED)
        if "settled_non_answer" in intent and (
                intent["settled_non_answer"] is not True or intent["step"] != "started"
                or "owed_answer" in intent):
            raise RecoveryRefused(_RECOVERY_REFUSED)
        if "owed_answer" in intent and (
                intent["step"] != "started" or not _valid_owed(intent["owed_answer"])
                or intent["owed_answer"]["owner"] != intent["owner"]
                or intent["owed_answer"]["ordinal"] != intent["reservation"]["used"]):
            raise RecoveryRefused(_RECOVERY_REFUSED)
        if state.get("owner") == intent["owner"]:
            if (state["generation"] != intent["generation"]
                    or (state.get("start_outcome") == "started" and intent.get("step") != "started")
                    or (state.get("start_outcome") == "cancelled"
                        and intent.get("step") not in ("restored", "cancelled"))):
                raise RecoveryRefused(_RECOVERY_REFUSED)
        elif (intent.get("step") != "intent" or state["mid_write"]
              or state["generation"] != intent["generation"] - 1
              or "prior_owner" not in intent or state.get("owner") != intent["prior_owner"]
              or hashlib.sha256(primary).hexdigest() != intent.get("restore_sha256")
              or intent.get("absent") != (not ledger.exists())):
            raise RecoveryRefused(_RECOVERY_REFUSED)
    if marker is not None:
        if (type(marker.get("generation")) is not int or marker.get("mid_write") is not True
                or type(marker.get("absent")) is not bool or not _hex(marker.get("restore_sha256"))
                or marker.get("start_outcome") not in outcomes
                or ("rollback" in marker and type(marker["rollback"]) is not bool)
                or ("prior_owner" in marker and marker["prior_owner"] is not None
                    and not _owner(marker["prior_owner"]))):
            raise RecoveryRefused(_RECOVERY_REFUSED)
        if intent is not None:
            if (marker["owner"] != intent["owner"] or marker["generation"] != intent["generation"]
                    or marker["restore_sha256"] != intent["restore_sha256"]
                    or marker["absent"] is not intent["absent"]):
                raise RecoveryRefused(_RECOVERY_REFUSED)
        elif marker["generation"] == state["generation"] + 1 and not state["mid_write"]:
            # Marker-before-backup cut. The untouched prior primary binds this preparation.
            if ("prior_owner" not in marker or marker["prior_owner"] != state.get("owner")
                    or hashlib.sha256(primary).hexdigest() != marker["restore_sha256"]
                    or marker["absent"] != (not ledger.exists())):
                raise RecoveryRefused(_RECOVERY_REFUSED)
        elif marker["generation"] != state["generation"] or marker["owner"] != state.get("owner"):
            raise RecoveryRefused(_RECOVERY_REFUSED)
    if backup is not None:
        if (marker is None or backup["owner"] != marker["owner"]
                or type(backup.get("generation")) is not int
                or backup.get("generation") != marker["generation"]
                or backup.get("restore_sha256") != marker["restore_sha256"]
                or backup.get("absent") is not marker["absent"]
                or not isinstance(backup.get("payload"), str)):
            raise RecoveryRefused(_RECOVERY_REFUSED)
        try:
            previous = bytes.fromhex(backup["payload"])
        except ValueError as exc:
            raise RecoveryRefused(_RECOVERY_REFUSED) from exc
        if (hashlib.sha256(previous).hexdigest() != marker["restore_sha256"]
                or (marker["absent"] and previous != b"")):
            raise RecoveryRefused(_RECOVERY_REFUSED)
    else:
        previous = None
        if state["mid_write"]:
            raise RecoveryRefused(_RECOVERY_REFUSED)
    if (marker is not None and marker.get("rollback") is True and not state["mid_write"]
            and state.get("start_outcome") == "started"
            and hashlib.sha256(primary).hexdigest() != marker["restore_sha256"]):
        raise RecoveryRefused(_RECOVERY_REFUSED)
    if state["mid_write"] and marker is None:
        raise RecoveryRefused(_RECOVERY_REFUSED)
    if state["mid_write"] and (type(state.get("absent")) is not bool or not _hex(state.get("restore_sha256"))):
        raise RecoveryRefused(_RECOVERY_REFUSED)
    if state["mid_write"] and any(state.get(key) != marker[key] for key in
                                   ("generation", "owner", "absent", "restore_sha256")):
        raise RecoveryRefused(_RECOVERY_REFUSED)
    if "owner" not in state and state["mid_write"]:
        raise RecoveryRefused(_RECOVERY_REFUSED)
    if unreadable and (intent is not None or marker is not None or state["mid_write"]):
        if primary_error:
            raise RecoveryUnknown(_RECOVERY_UNKNOWN)
        raise RecoveryRefused(_RECOVERY_REFUSED)

    # The primary, rather than another replayable sidecar, supplies freshness.
    # A transaction publishes its generation with its reservation. Before that
    # publication, and after an exact-byte rollback, the primary is still the
    # checked prior image: these cuts authorize cleanup, never a refund of a
    # different/newer primary. An interrupted in-progress primary remains bound
    # by the admitted owner, marker and backup above.
    primary_generation = value.get("generation", 0) if record_id is not None else None
    if primary_generation is not None:
        if type(primary_generation) is not int or primary_generation < 0:
            raise RecoveryRefused(_RECOVERY_REFUSED)
        for record in records.values():
            if record is None or "owner" not in record:
                continue
            generation = record.get("generation")
            prior = intent or marker or state
            unchanged = (hashlib.sha256(primary).hexdigest() == prior.get("restore_sha256")
                         and prior.get("absent") == (not ledger.exists()))
            if (type(generation) is not int or generation < primary_generation
                    or (generation != primary_generation and not unchanged
                        and not (state["mid_write"] and "generation" not in value))):
                raise RecoveryRefused(_RECOVERY_REFUSED)

    if isinstance(artifact, str):
        if artifact == "identity":
            return dict(binding)
        if artifact == "inventory":
            return dict(records, state=state, previous=previous,
                        present=tuple(kind for kind, record in records.items() if record is not None),
                        primary_error=primary_error)
        result = previous if artifact == "backup" else records[artifact]
        if result is not None and owner is not None:
            actor = marker if artifact == "backup" else result
            if actor.get("owner") != owner:
                raise RecoveryRefused(_RECOVERY_REFUSED)
        return result

    kind, operation, data = artifact
    held = records[kind]
    if held is not None and owner is not None and held.get("owner") != owner:
        # A new attempt may replace only the completed primary state, after its intent
        # has bound the previous owner. It cannot inherit a foreign backup or marker.
        if not (kind == "state" and (
                (intent is not None and intent["owner"] == owner
                 and intent.get("prior_owner") == held.get("owner"))
                or (marker is not None and marker["owner"] == owner
                    and marker["generation"] == held["generation"] + 1
                    and marker.get("prior_owner") == held.get("owner")))):
            raise RecoveryRefused(_RECOVERY_REFUSED)
    if operation == "admit":
        # Admission includes the resources needed by the proposed transaction,
        # so its reservation/restore envelope cannot strand an over-cap intent.
        _decode_evidence(json.dumps(data["reservation"]).encode("utf-8"))
        envelope = dict(owner=data["owner"], ledger_id=data["ledger_id"], generation=data["generation"],
                        absent=data["absent"], restore_sha256=data["restore_sha256"], payload=primary.hex())
        _decode_evidence(json.dumps(envelope).encode("utf-8"))
        return
    if operation == "write":
        _atomic_slot_file(paths[kind], json.dumps(data).encode("utf-8"))
    elif operation == "delete":
        if ((kind == "backup" and (state["mid_write"]
                                   or (intent is not None and intent["step"] not in ("started", "cancelled"))))
                or (kind == "marker" and backup is not None)
                or (kind == "intent" and (backup is not None or marker is not None
                                          or intent["step"] not in ("started", "cancelled")))):
            raise RecoveryRefused(_RECOVERY_REFUSED)
        paths[kind].unlink(missing_ok=True)
    elif operation == "path":
        return paths[kind]
    else:
        raise ValueError("unknown recovery operation")


def _read_slots(path: Path) -> dict:
    held = _decode_evidence(_evidence_bytes(path))
    if not isinstance(held, dict) or type(held.get("used")) is not int or held["used"] < 0:
        return {"used": MAX_QUESTIONS}
    delivered = held.get("delivered", [])
    if (not isinstance(delivered, list) or len(delivered) > MAX_QUESTIONS
            or any(not _hex(ident) for ident in delivered) or len(set(delivered)) != len(delivered)):
        raise RecoveryRefused(_RECOVERY_REFUSED)
    ordinal = held.get("answer_ordinal", 0)
    if type(ordinal) is not int or not 0 <= ordinal <= min(held["used"], MAX_QUESTIONS):
        raise RecoveryRefused(_RECOVERY_REFUSED)
    return held


def mount(transport: Transport | None) -> None:
    """The custodian's explicit act, in Python only: no setting, tool argument or file mounts a transport."""
    global _MOUNTED
    with _MOUNT_LOCK:
        _MOUNTED = transport


def mounted() -> Transport | None:
    with _MOUNT_LOCK:
        return _MOUNTED


def _slots(folder: Path) -> dict:
    """Observe admitted spend even while receipt or cancellation reconciliation is unknown.

    This status-only fallback never admits a dispatch or consumes its intent.
    Other uncertainty retains the historical fail-closed spent-cap view.
    """
    try:
        return _open_slots(folder)
    except RecoveryUnknown as exc:
        try:
            with recovery_lock():
                path = Path(folder) / SLOTS
                held = owned_by("inventory", path, None)
                intent, state = held["intent"], held["state"]
                if (intent is not None and intent["step"] == "restored"
                        and not held["primary_error"] and not state["mid_write"]
                        and state.get("start_outcome") in ("restored", "cancelled")
                        and state.get("owner") == intent["owner"]
                        and state["generation"] == intent["generation"]):
                    # The prior primary is restored, but cancellation still needs
                    # its audit row replay, even after the cancelled state was
                    # written. Observe only its exact admitted bytes; the
                    # retained intent continues to block dispatch through open.
                    primary = _evidence_bytes(path) if path.exists() else b""
                    if (hashlib.sha256(primary).hexdigest() == intent["restore_sha256"]
                            and intent["absent"] == (not path.exists())):
                        return _read_slots(path) if path.exists() else {"used": 0}
                if (isinstance(exc, OwedWriteFailed) and intent is not None and intent["step"] == "started"
                        and not held["primary_error"] and not state["mid_write"]
                        and state.get("start_outcome") in ("unconfirmed", "started")
                        and state.get("owner") == intent["owner"]):
                    # The started intent precedes its started state and the
                    # worker's send. That cut still owns exactly one reservation.
                    # Observation neither confirms the send nor clears the intent.
                    slots = _read_slots(path)
                    if (slots.get("generation") == intent["generation"]
                            and slots["used"] == intent["reservation"]["used"]):
                        return slots
        except (OSError, ValueError):
            pass
        return {"used": MAX_QUESTIONS}
    except OSError:
        return {"used": MAX_QUESTIONS}


def _open_slots(folder: Path, *, stop: bool = False) -> dict:
    try:
        path = Path(folder) / SLOTS
        # A suspended status reader may not block a dispatch. Admission is repeated
        # under the lock; this initial snapshot never authorizes a mutation.
        try:
            admitted = owned_by("inventory", path, None)
            if stop and admitted["primary_error"]:
                raise RecoveryUnknown(_RECOVERY_UNKNOWN)
        except (RecoveryRefused, ValueError):
            return _read_slots_or_cap(path, transient=stop)
        except OSError as exc:
            raise RecoveryUnknown(_RECOVERY_UNKNOWN) from exc
        with recovery_lock():
            if _recover_start(path) == _RECOVERY_REFUSED:
                raise RecoveryRefused(_RECOVERY_REFUSED)
            held = owned_by("inventory", path, None)
            state, marker = held["state"], held["marker"]
            if marker is not None:
                if state["mid_write"] or (marker.get("rollback") is True and held["backup"] is not None):
                    _restore_slots(path, None if marker["absent"] else held["previous"])
                else:
                    # Includes marker-before-backup, completed restoration, and
                    # backup-before-marker-removal cuts. All were admitted together.
                    _discard_slots_backup(path)
            else:
                try:
                    _discard_slots_backup(path)  # Preserve the historical empty-cleanup boundary.
                except RecoveryRefused:
                    raise
                except OSError as exc:
                    raise RecoveryAttemptFailed(f"{_RECOVERY_UNKNOWN}: {exc}") from exc
            return _read_slots_or_cap(path, transient=stop)
    except FileNotFoundError:
        return {"used": 0}
    except (RecoveryRefused, ValueError):
        return {"used": MAX_QUESTIONS}      # a ledger that cannot be read gives no further slot
    except (RecoveryAttemptFailed, OwedWriteFailed):
        raise
    except OSError as exc:
        raise RecoveryUnknown(f"{_RECOVERY_UNKNOWN}: {exc}") from exc


def _read_slots_or_cap(path: Path, *, transient: bool = False) -> dict:
    try:
        return _read_slots(path)
    except FileNotFoundError:
        return {"used": 0}
    except RecoveryUnknown:
        if transient:
            raise
        return {"used": MAX_QUESTIONS}
    except (OSError, ValueError):
        return {"used": MAX_QUESTIONS}


def used(folder: Path) -> int:
    return _slots(folder)["used"]


def _id(result) -> str:
    return result.event_id if result is not None and result.status in _STORED else ""


def _hex(value: str) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _valid_owed(owed) -> bool:
    return (isinstance(owed, dict) and set(owed) == {"answer_event", "pre", "ordinal", "owner"}
            and _hex(owed["answer_event"]) and _hex(owed["pre"])
            and type(owed["ordinal"]) is int and 1 <= owed["ordinal"] <= MAX_QUESTIONS
            and _owner(owed["owner"]))


def _atomic_slot_file(path: Path, data: bytes) -> None:
    """Publish a complete, fsynced file; never expose a partial backup as recovery evidence."""
    temporary = path.with_name(path.name + ".tmp")
    try:
        with temporary.open("wb") as stream:
            if stream.write(data) != len(data):
                raise OSError("short question ledger write")
            stream.flush()
            os.fsync(stream.fileno())
        if temporary.read_bytes() != data:
            raise OSError("incomplete question ledger copy")
        temporary.replace(path)
        if path.name.endswith(".state"):
            ledger = owned_by("state_ledger", path, None)
            if (live := _LIVE_STATES.get(ledger)) is not None:
                # The replace published these bytes even if its verification
                # read is transiently unavailable. Mirror only actual writes.
                live["state"] = _decode_json(data)
        if _evidence_bytes(path) != data:
            raise OSError("incomplete question ledger publication")
    finally:
        temporary.unlink(missing_ok=True)


def _start_file(path: Path) -> Path:
    return owned_by(("intent", "path", None), path, None)


def _write_start(path: Path, intent: dict, step: str) -> None:
    intent["step"] = step
    intent.setdefault("ledger_id", owned_by("identity", path, None))
    owned_by(("intent", "write", intent), path, intent["owner"])


def _start_boundary(path: Path, intent: dict):
    boundary = _START_BOUNDARIES.get(path)
    if boundary is None:
        from g6.harness.workflow.record import ProjectRecord
        from g6.harness.workflow_boundary import EventBoundary

        attribution = dict(intent["boundary"])
        project = attribution.pop("project")
        boundary = EventBoundary(record=ProjectRecord(project), **attribution)
    return boundary


def _restore_start(path: Path, intent: dict) -> None:
    """Restore a start's exact generation without consuming its write-ahead evidence."""
    held = owned_by("inventory", path, None)
    state = held["state"]
    prior = _evidence_bytes(path) if path.exists() else b""
    unchanged = (hashlib.sha256(prior).hexdigest() == intent["restore_sha256"]
                 and intent["absent"] == (not path.exists()))
    if (state["generation"] == intent["generation"] - 1 and not state["mid_write"]
            and state.get("owner") == intent["prior_owner"]):
        # Preparation never bound the backup: no primary mutation was permitted yet.
        if not unchanged:
            raise RecoveryRefused(_RECOVERY_REFUSED)
        _mark_slots(path, dict(generation=intent["generation"], mid_write=False,
                              owner=intent["owner"], ledger_id=intent["ledger_id"], start_outcome="restored"))
        return
    if (state.get("owner") != intent["owner"] or state["generation"] != intent["generation"]
            or state.get("start_outcome") == "started"):
        raise RecoveryRefused(_RECOVERY_REFUSED)
    if unchanged and state.get("start_outcome") in ("restored", "cancelled"):
        return
    previous = owned_by("backup", path, intent["owner"])
    if (previous is None or hashlib.sha256(previous).hexdigest() != intent["restore_sha256"]
            or (intent["absent"] and previous != b"")):
        raise RecoveryRefused(_RECOVERY_REFUSED)
    restoring = dict(generation=intent["generation"], mid_write=True,
                     restore_sha256=intent["restore_sha256"], absent=intent["absent"],
                     owner=intent["owner"], ledger_id=intent["ledger_id"], start_outcome="restoring")
    _mark_slots(path, restoring)
    # Retain the checked envelope throughout restoration and durable cancellation.
    if intent["absent"]:
        path.unlink(missing_ok=True)
    else:
        try:
            _atomic_slot_file(path, previous)
        except RecoveryRefused:
            raise
        except OSError:
            # Retry only the checked primary bytes, retaining the owned envelope.
            # A failed fallback reaches the existing durable Stop retry counter.
            _atomic_slot_file(path, previous)
    _mark_slots(path, dict(generation=intent["generation"], mid_write=False,
                          owner=intent["owner"], ledger_id=intent["ledger_id"], start_outcome="restored"))


def _clean_start(path: Path, intent: dict) -> None:
    """Consume a cancelled backup only after terminal publication; an interrupted fallback is redoable."""
    state = _slot_state(path)
    if (state.get("owner") != intent["owner"] or state["generation"] != intent["generation"]
            or state.get("start_outcome") != intent["step"]):
        raise RecoveryRefused(_RECOVERY_REFUSED)
    if intent["step"] == "started" or intent["absent"]:
        _discard_slots_backup(path)
        return
    previous = owned_by("backup", path, intent["owner"])
    if previous is None:
        _discard_slots_backup(path)
        return
    if hashlib.sha256(previous).hexdigest() != intent["restore_sha256"]:
        raise RecoveryRefused(_RECOVERY_REFUSED)
    # Keep the envelope and marker until the primary is durable; cleanup is redoable.
    _atomic_slot_file(path, previous)
    _discard_slots_backup(path)


def _recover_start(path: Path) -> str | None:
    try:
        return _recover_start_owned(path)
    except RecoveryRefused:
        return _RECOVERY_REFUSED
    except OwedWriteFailed:
        raise
    except OSError as exc:
        raise RecoveryUnknown(f"{_RECOVERY_UNKNOWN}: {exc}") from exc


def _promote_owed(path: Path, intent=None) -> None:
    """Promote admitted caches into the sole debt record, never into pending.

    Only a readable started intent can request receipt replay, and only for its
    own dispatch. An unavailable ledger retains that intent, uncounted (Q4).
    The live waiter can settle a known non-answer without consulting a ledger.
    """
    with recovery_lock():
        intent = owned_by("intent", path, None) if intent is None else intent
        if intent is None:
            return
        owed = intent.get("owed_answer")
        if owed is None:
            live = _LIVE_STATES.get(path.resolve(), {})
            settled = any(start.get("request_id") == intent["request_id"] and start["settled"]
                          for start in live.get("starts", {}).values())
            if (intent["step"] != "started" or settled or intent.get("settled_non_answer")
                    or intent["channel"] != "scripted"
                    or not intent["dispatch_event"]):
                return
        try:
            state_owed = _slot_state(path).get("owed_answer")
            if owed is None:
                if state_owed and state_owed["owner"] == intent["owner"]:
                    return
                boundary = _start_boundary(path, intent)
                rows = list(boundary.record.events(task=boundary.task))
                sent = intent["dispatch_event"]
                dispatches = [e for e in rows if e.kind == "question_dispatched" and e.event_id == sent
                              and e.data.get("status") == "sent" and e.data.get("channel") == "scripted"]
                if len(dispatches) != 1:
                    raise OwedWriteFailed(_RECOVERY_UNKNOWN)  # Missing ledger is not a settled non-answer.
                replies = [e for e in rows if e.kind == "question_received"
                           and e.data.get("dispatch_event") == sent and e.data.get("result") == "answered"
                           and _hex(e.data.get("answer_sha256"))]
                if len(dispatches) == len(replies) == 1:
                    data = dispatches[0].data
                    owed = dict(answer_event=replies[0].event_id, pre=data.get("pre_checkpoint_sha256"),
                                ordinal=data.get("ordinal"), owner=intent["owner"])
                    if not _valid_owed(owed):
                        raise RecoveryRefused(_RECOVERY_REFUSED)
                    owned_by(("intent", "owe", (intent, owed)), path, intent["owner"])
            if owed and state_owed != owed:
                owned_by(("state", "owe", (intent, owed)), path, intent["owner"])
        except RecoveryRefused:
            raise
        except Exception as exc:  # noqa: BLE001 - unreadable receipt/copy retains the admitted intent (Q4)
            raise OwedWriteFailed(_RECOVERY_UNKNOWN) from exc


def _recover_start_owned(path: Path) -> str | None:
    """Replay one start intent on every open; clear it only after terminal cleanup."""
    from g6.harness import session_frame

    try:
        intent = owned_by("intent", path, None)
    except (RecoveryRefused, ValueError):
        return _RECOVERY_REFUSED
    if intent is None:
        _START_BOUNDARIES.pop(path, None)
        return
    _promote_owed(path, intent)
    if intent["step"] not in ("started", "cancelled"):
        if intent["step"] != "restored":
            _restore_start(path, intent)
            _write_start(path, intent, "restored")
        sent = intent["dispatch_event"]
        if sent and intent["channel"] == "scripted":
            boundary = _start_boundary(path, intent)
            # Publication may have reached the event ledger before its acknowledgement reached
            # the intent. The preallocated request identity locates that exact event after restart.
            if not intent["published"]:
                sent = next((e.event_id for e in boundary.record.events(task=boundary.task)
                             if e.event_id == sent and e.kind == "question_dispatched"), "")
            if sent:
                cancelled = session_frame.write(boundary, "question_dispatch_cancelled", dict(
                    dispatch_event=sent, reason=intent["reason"]),
                    occurrence_id=hashlib.sha256((intent["request_id"] + ":cancel").encode()).hexdigest())
                if not _id(cancelled):
                    raise OSError("question dispatch cancellation was not recorded")
        _mark_slots(path, dict(generation=intent["generation"], mid_write=False,
                              owner=intent["owner"], ledger_id=intent["ledger_id"], start_outcome="cancelled",
                              restore_sha256=intent["restore_sha256"], absent=intent["absent"]))
        _write_start(path, intent, "cancelled")
    else:
        # Confirmation remains authoritative after the transient intent has been consumed.
        _mark_slots(path, dict(generation=intent["generation"], mid_write=False,
                              owner=intent["owner"], ledger_id=intent["ledger_id"], start_outcome=intent["step"],
                              restore_sha256=intent["restore_sha256"], absent=intent["absent"]))
    _clean_start(path, intent)
    owned_by(("intent", "delete", None), path, intent["owner"])
    _START_BOUNDARIES.pop(path, None)


def _slot_state(path: Path) -> dict:
    """Read the primary's admitted generation without changing legacy primary bytes."""
    return owned_by("inventory", path, None)["state"]


def _mark_slots(path: Path, state: dict) -> None:
    state = dict(state)
    if "owner" in state:
        state.setdefault("ledger_id", owned_by("identity", path, None))
        held = owned_by("inventory", path, None)
        if held["state"].get("owed_answer"):
            state["owed_answer"] = held["state"]["owed_answer"]
        prior = held["intent"] or held["marker"] or held["state"]
        for key in ("restore_sha256", "absent"):
            if key in prior:
                state.setdefault(key, prior[key])
    owned_by(("state", "write", state), path, state.get("owner"))


def _prepare_slots(path: Path, previous: bytes | None) -> None:
    held = owned_by("inventory", path, None)
    state, intent = held["state"], held["intent"]
    if state["mid_write"] or held["marker"] is not None or held["backup"] is not None:
        raise RecoveryRefused(_RECOVERY_REFUSED)
    if intent is not None:
        if (state.get("owner") != intent.get("prior_owner")
                or intent.get("generation") != state["generation"] + 1):
            raise RecoveryRefused(_RECOVERY_REFUSED)
        owner, outcome = intent["owner"], "unconfirmed"
    else:
        owner = state.get("owner")
        if "owner" not in state:
            owner = dict(request_id=hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
                         nonce=hashlib.sha256(uuid.uuid4().bytes).hexdigest())
        outcome = state.get("start_outcome", "ledger")
    identity = owned_by("identity", path, None)
    backup = previous if previous is not None else b""
    marker = dict(generation=state["generation"] + 1, mid_write=True,
                  restore_sha256=hashlib.sha256(backup).hexdigest(), absent=previous is None,
                  owner=owner, prior_owner=state.get("owner"), ledger_id=identity, start_outcome=outcome)
    # Marker FIRST. Before the state is rebound the primary is unchanged, so a
    # marker-only or marker+backup preparation cut can be safely abandoned.
    owned_by(("marker", "write", marker), path, owner)
    envelope = dict(owner=owner, ledger_id=identity, generation=marker["generation"],
                    absent=previous is None, restore_sha256=marker["restore_sha256"], payload=backup.hex())
    owned_by(("backup", "write", envelope), path, owner)
    _mark_slots(path, marker)


def _discard_slots_backup(path: Path) -> None:
    held = owned_by("inventory", path, None)
    marker = held["marker"]
    owner = marker["owner"] if marker is not None else held["state"].get("owner")
    # Backup FIRST. The surviving marker authorizes every interrupted cleanup.
    owned_by(("backup", "delete", None), path, owner)
    owned_by(("marker", "delete", None), path, owner)


def _finish_slots(path: Path, *, retain_backup: bool = False) -> None:
    state = _slot_state(path)
    if "owner" not in state:
        raise RecoveryRefused(_RECOVERY_REFUSED)
    if path.exists():
        primary = _evidence_bytes(path)
        slots = _decode_evidence(primary)
        if (hashlib.sha256(primary).hexdigest() != state.get("restore_sha256")
                and ("record_id" not in slots or slots.get("generation") != state["generation"])):
            _atomic_slot_file(path, json.dumps(dict(slots, record_id=state["ledger_id"]["record_id"],
                                                   generation=state["generation"])).encode("utf-8"))
    _mark_slots(path, dict(generation=state["generation"], mid_write=False,
                          owner=state["owner"], ledger_id=state["ledger_id"],
                          start_outcome=state.get("start_outcome", "ledger")))
    if not retain_backup:
        _discard_slots_backup(path)


def _publish_slots(path: Path, slots: dict) -> None:
    if _blocked_recovery(path) or _slot_state(path)["mid_write"]:
        raise RecoveryRefused(_RECOVERY_REFUSED)
    previous = _evidence_bytes(path) if path.exists() else None
    identity = owned_by("identity", path, None)
    _prepare_slots(path, previous)
    try:
        data = json.dumps(dict(slots, record_id=identity["record_id"],
                               generation=_slot_state(path)["generation"])).encode("utf-8")
        if "delivered" in slots:
            # Bind the new primary generation while retaining its prior answer.
            # A failed preparation still rolls back to the exact checked bytes;
            # only the atomic publication below consumes/replaces pending.
            preparing = _decode_evidence(previous) if previous else {"used": 0}
            path.write_bytes(json.dumps(dict(preparing, record_id=identity["record_id"],
                                            generation=_slot_state(path)["generation"])).encode("utf-8"))
            # Consumption/replacement and its fence are one durable publication.
            _atomic_slot_file(path, data)
        else:
            path.write_bytes(data)
        _finish_slots(path)
    except Exception:
        _restore_slots(path, previous)
        raise


def _blocked_recovery(path: Path) -> bool:
    """All evidence is checked together, including state-only malformed owners."""
    try:
        held = owned_by("inventory", path, None)
        return held["intent"] is not None or held["marker"] is not None or held["state"]["mid_write"]
    except (RecoveryRefused, ValueError):
        return True
    except OSError as exc:
        raise RecoveryUnknown(_RECOVERY_UNKNOWN) from exc


def _restore_slots(path: Path, previous: bytes | None) -> None:
    """Restore ledger-only publications or an explicitly owned pre-intent rollback."""
    with _MOUNT_LOCK:
        held = owned_by("inventory", path, None)
        state, actor = held["state"], held["marker"]
        if (actor is None or actor["generation"] != state["generation"]
                or actor["owner"] != state.get("owner")):
            raise RecoveryRefused(_RECOVERY_REFUSED)
        if (held["backup"] is None and held["intent"] is None and not actor.get("rollback")
                and not state["mid_write"] and state.get("start_outcome") == "started"):
            # Backup deletion succeeded; the admitted lone marker still owns
            # cleanup of the completed publication. Retry without rolling back.
            raise RecoveryUnknown(_RECOVERY_UNKNOWN)
        if held["previous"] != (previous if previous is not None else b""):
            raise RecoveryRefused(_RECOVERY_REFUSED)
        unchanged = (not path.exists() and previous is None) or (path.exists() and _evidence_bytes(path) == previous)
        if not state["mid_write"]:
            if unchanged:
                _discard_slots_backup(path)
                return
            if state.get("start_outcome") == "started":
                # The completed publication and its checked backup are intact.
                # Never roll a started publication back for a cleanup fault;
                # retain its evidence so the next open can retry cleanup.
                raise RecoveryUnknown(_RECOVERY_UNKNOWN)
            # Write-ahead rollback request: preserve ownership even if rebinding
            # the primary state is interrupted. This is the legacy rollback path.
            actor = dict(actor, rollback=True)
            owned_by(("marker", "write", actor), path, actor["owner"])
            _mark_slots(path, actor)
        if previous is None:
            path.unlink(missing_ok=True)
        else:
            _atomic_slot_file(path, previous)
        _mark_slots(path, dict(generation=actor["generation"], mid_write=False,
                              owner=actor["owner"], ledger_id=actor["ledger_id"],
                              start_outcome=state.get("start_outcome", "ledger")))
        _discard_slots_backup(path)


def has_owed_answer(folder: Path) -> bool:
    """Read the trigger under the same lock as all owed-answer writes/merges."""
    with recovery_lock():
        if not (Path(folder) / (SLOTS + ".state")).exists():
            return False
        return owned_by("owed_answer", Path(folder) / SLOTS, None)


def merge_owed_answer(folder: Path) -> None:
    """Idempotently repay the answer checkpoint in the single .state record.

    Restore a newer failed reservation first, retain the checkpoint before start
    cleanup, then publish its own transaction. Remove the redo field only after
    publication succeeds. All .state rewrites carry it through recovery.
    """
    with _MOUNT_LOCK:
        path = Path(folder) / SLOTS
        if not has_owed_answer(folder):
            return
        held = owned_by("inventory", path, None)
        owed = held["state"]["owed_answer"]
        current = held["intent"]
        retained = current is not None and current["owner"] == owed["owner"]
        if retained:
            if current["step"] != "started":
                raise RecoveryRefused(_RECOVERY_REFUSED)
            slots = _read_slots_or_cap(path, transient=True)
        else:
            slots = _open_slots(Path(folder), stop=True)
            if _blocked_recovery(path):
                raise RecoveryRefused(_RECOVERY_REFUSED)
        pending = slots.get("pending") or {}
        already = (pending.get("answer_event") == owed["answer_event"]
                   or owed["answer_event"] in slots.get("delivered", []))
        # A reply may never have been pending: it can arrive only after a newer
        # answer's checkpoint was consumed. Keep the published ordinal in the
        # primary across consumption and restart, alongside the id fences.
        newer = (slots.get("answer_ordinal", 0) >= owed["ordinal"]
                 or bool(pending and slots["used"] > owed["ordinal"] and not already))
        if not already and not newer:
            if pending:
                slots["delivered"] = [*slots.get("delivered", []), pending["answer_event"]]
            slots.update(used=max(slots["used"], owed["ordinal"]),
                         pending={"answer_event": owed["answer_event"], "pre": owed["pre"]})
            if owed["ordinal"] > 1:
                # Slot one has no predecessor to fence. Preserve its historical
                # primary shape, including a first answer delayed by non-answers.
                slots["answer_ordinal"] = owed["ordinal"]
            if retained:
                _atomic_slot_file(path, json.dumps(slots).encode("utf-8"))
            else:
                _publish_slots(path, slots)
        # Failed delivery retains the intent cache as well as the sole debt
        # record. Only a delivered/fenced checkpoint permits terminal cleanup.
        if _recover_start(path) == _RECOVERY_REFUSED:
            raise RecoveryRefused(_RECOVERY_REFUSED)
        if retained:
            _publish_slots(path, slots)
        state = _slot_state(path)
        if state.get("owed_answer") == owed:
            state.pop("owed_answer")
            # This is a patch of the existing record, never a second sidecar.
            owned_by(("state", "write", state), path, state.get("owner"))


def _plain_reply(found) -> Reply:
    """Snapshot and validate transport-owned values on the worker, never under its publication lock."""
    if not isinstance(found, Reply) or not isinstance(found.result, str) or not isinstance(found.answer, bytes):
        return Reply("error")
    result, answer = str(found.result), bytes(found.answer)
    if type(result) is not str or type(answer) is not bytes or result not in RESULTS or len(answer) > MAX_ANSWER_BYTES:
        return Reply("error")
    manifests = []
    for key in ("custody_sha256", "body_manifest_sha256", "span_manifest_sha256"):
        value = getattr(found, key)
        value = str(value) if isinstance(value, str) else ""
        manifests.append(value if type(value) is str and _hex(value) else "")
    return Reply(result, answer, *manifests)


def dispatch(boundary, folder, question: str, *, candidate_event: str, pre_checkpoint_sha256: str,
             clock=None, _before_dispatch=None) -> Dispatch:
    """Dispatch after complete owned admission; retryable I/O raises RecoveryUnknown (an OSError)."""
    path = (Path(folder) / SLOTS).resolve()
    start = {"settled": True}
    with (recovery_lock() if _before_dispatch is not None else _MOUNT_LOCK):
        live = _LIVE_STATES.setdefault(path, {"users": 0, "state": None})
        live["users"] += 1
        live.setdefault("starts", {})[id(start)] = start
    try:
        return _dispatch(boundary, folder, question, candidate_event=candidate_event,
                         pre_checkpoint_sha256=pre_checkpoint_sha256, clock=clock,
                         _before_dispatch=_before_dispatch, _live_start=start)
    except RecoveryRefused:
        return Dispatch("unavailable", 0, result=_RECOVERY_REFUSED)
    finally:
        with _MOUNT_LOCK:
            del live["starts"][id(start)]
            live["users"] -= 1
            if not live["users"]:
                del _LIVE_STATES[path]


def _dispatch(boundary, folder, question: str, *, candidate_event: str, pre_checkpoint_sha256: str,
              clock=None, _before_dispatch=None, _live_start=None) -> Dispatch:
    """Use one slot and send ``question`` through the mounted transport, recording ``question_dispatched`` before the
    send and ``question_received`` after it. Wait at most ``MAX_SECONDS`` on the worker; a timeout spends the slot
    and records an error. A late worker cannot publish its reply. With no transport: ``unavailable``, no send.
    ``_before_dispatch`` is the Stop's final decision writer: called under the mount lock after reservation and
    dispatch writes succeed, or with False on withdrawal or cap refusal. ``candidate_event`` names its reserved
    occurrence. If the decision append fails or the worker cannot start, ``question_dispatch_cancelled`` corrects
    the pre-send dispatch record and the slot is restored.
    An unavailable Stop or an unrecorded dispatch spends no slot and cannot record an ask."""
    from g6.harness import session_frame

    folder = Path(folder)
    # Only the waiter writes files/events. Validation runs on the worker outside the publication lock.
    clock_ns = time.perf_counter_ns if clock is None else lambda: int(clock() * 1_000_000_000)
    reply_lock = threading.Lock()
    closed = False
    reply = Reply("unavailable")
    start_confirmed = threading.Event()
    accepted = False

    def ask():
        nonlocal reply, arrived, closed
        # Starting the thread alone cannot authorize a send. A crash before the durable
        # confirmation leaves an unconfirmed intent and a worker that never called transport.
        start_confirmed.wait()
        if not accepted:
            return
        try:
            found = _plain_reply(transport.ask(question, binding))
        except Exception:  # noqa: BLE001 - a failing transport leaves an error and its slot stays used
            found = Reply("error")
        with reply_lock:
            if closed:
                return
            arrived = clock_ns()
            if arrived <= deadline:
                reply = found
            closed = True

    with (recovery_lock() if _before_dispatch is not None else _MOUNT_LOCK):
        transport = mounted()
        # Refusal precedes withdrawal callbacks, cap events and every new write.
        # Open may recover local evidence; a refused set is retained byte for byte.
        slots = _open_slots(folder, stop=_before_dispatch is not None)
        if _blocked_recovery(folder / SLOTS):
            return Dispatch("unavailable", slots["used"], result=_RECOVERY_REFUSED)
        if _before_dispatch is not None and transport is None:
            _before_dispatch(False)
            return Dispatch("unavailable", slots["used"])
        ordinal = slots["used"] + 1
        channel = "scripted" if transport is not None else "unavailable"
        head = dict(question_sha256=hashlib.sha256(question.encode("utf-8")).hexdigest(), ordinal=ordinal,
                    channel=channel, pre_checkpoint_sha256=pre_checkpoint_sha256, candidate_event=candidate_event)
        if ordinal > MAX_QUESTIONS:
            sent = session_frame.write(boundary, "question_dispatched", dict(head, status="cap_refused"))
            if _before_dispatch is not None:
                _before_dispatch(False)
            return Dispatch("cap_refused", ordinal, dispatch_event=_id(sent))
        slot_path = folder / SLOTS
        previous = _evidence_bytes(slot_path) if slot_path.exists() else None
        sent = None
        request_id = hashlib.sha256(uuid.uuid4().bytes).hexdigest()
        if _live_start is not None:
            _live_start["request_id"] = request_id
        # Observer-only boundaries may omit attribution; encode that absence as
        # text, never as a null required field in a durable recovery intent.
        attribution = {key: getattr(boundary, key, "") for key in ("task", "run", "session_id", "phase")}
        attribution["invocation_id"] = getattr(boundary, "invocation_id", None)
        attribution["project"] = getattr(getattr(boundary, "record", None), "project", "")
        from g6.harness.workflow.typed_writer import event_id

        intent = dict(version=1, request_id=request_id,
                      owner=dict(request_id=request_id, nonce=hashlib.sha256(uuid.uuid4().bytes).hexdigest()),
                      prior_owner=_slot_state(slot_path).get("owner"),
                      ledger=os.path.normcase(os.path.abspath(slot_path)),
                      ledger_id=owned_by("identity", slot_path, None),
                      reservation=dict(slots, used=ordinal,
                                       generation=_slot_state(slot_path)["generation"] + 1,
                                       record_id=owned_by("identity", slot_path, None)["record_id"]),
                      backup=slot_path.name + ".restore", generation=_slot_state(slot_path)["generation"] + 1,
                      absent=previous is None, restore_sha256=hashlib.sha256(previous or b"").hexdigest(),
                      boundary=attribution, channel=channel, reason="decision_unrecorded", published=False,
                      dispatch_event=event_id(attribution["run"], "question_dispatched", request_id)
                      if attribution["run"] else "")
        intent["step"] = "intent"
        owned_by(("intent", "admit", intent), slot_path, intent["owner"])
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        _START_BOUNDARIES[slot_path] = boundary
        callback_finished = False
        try:
            _write_start(slot_path, intent, "intent")
            _prepare_slots(slot_path, previous)
            slot_path.write_bytes(json.dumps(intent["reservation"]).encode("utf-8"))
            _write_start(slot_path, intent, "reserved")
            _write_start(slot_path, intent, "publishing")
            sent = session_frame.write(boundary, "question_dispatched", dict(
                head, status="sent" if transport is not None else "unavailable"), occurrence_id=request_id)
            if not _id(sent):
                intent["dispatch_event"] = ""
                return Dispatch("unavailable", slots["used"])
            intent.update(dispatch_event=_id(sent), published=True)
            _write_start(slot_path, intent, "published")
            if _before_dispatch is not None:
                if not _before_dispatch(True):
                    return Dispatch("unavailable", slots["used"])
                callback_finished = True
            intent["reason"] = "worker_not_started"
            _write_start(slot_path, intent, "starting")
            _finish_slots(slot_path, retain_backup=True)
            began = arrived = clock_ns()
            deadline = began + int(MAX_SECONDS * 1_000_000_000)
            if transport is not None:
                binding = digest_binding(boundary, ordinal)
                reply = Reply("error")
                try:
                    worker = threading.Thread(target=ask, daemon=True)
                    worker.start()
                except Exception:  # noqa: BLE001 - no worker started, so no send or spent slot
                    return Dispatch("unavailable", slots["used"], dispatch_event=_id(sent))
            _write_start(slot_path, intent, "started")
            _mark_slots(slot_path, dict(generation=intent["generation"], mid_write=False,
                                        owner=intent["owner"], ledger_id=intent["ledger_id"], start_outcome="started"))
            accepted = True
            start_confirmed.set()
        finally:
            if not accepted:
                interrupted = sys.exception()
                try:
                    try:
                        if _recover_start(slot_path) == _RECOVERY_REFUSED:
                            raise RecoveryRefused(_RECOVERY_REFUSED)
                    except RecoveryRefused:
                        raise
                    except OSError:
                        # Cancellation/sidecar bookkeeping may remain pending,
                        # but restore the admitted primary before returning the
                        # callback's already spent continuation. Retain the
                        # intent so the next Stop only replays bookkeeping.
                        if callback_finished:
                            try:
                                _restore_start(slot_path, intent)
                            except OSError:
                                pass  # Keep the owned envelope for the next Stop.
                        raise
                except Exception:
                    # An Exception during cleanup cannot replace a stop signal.
                    if interrupted is None or isinstance(interrupted, Exception):
                        # Dispatch callers must observe failed cancellation. The
                        # Stop envelope preserves an already committed decision.
                        raise
                finally:
                    start_confirmed.set()
    if transport is not None:
        try:
            remaining = MAX_SECONDS
            while True:
                worker.join(remaining)
                with reply_lock:
                    if closed:
                        break
                    ended = clock_ns()
                    if ended >= deadline:
                        arrived = ended
                        closed = True
                        break
                    # A coarse/early relative wait is not a timeout until the same counter reaches the deadline.
                    remaining = (deadline - ended) / 1_000_000_000
        except Exception:  # noqa: BLE001 - a worker that cannot join is also an error result
            with reply_lock:
                if not closed:
                    arrived = clock_ns()
                    reply, closed = Reply("error"), True
    else:
        arrived = clock_ns()
    seconds = max(0.0, (arrived - began) / 1_000_000_000)
    data = dict(result=reply.result, sentence_count=0, seconds=seconds)
    answer, answer_sha256 = b"", ""
    if reply.result == "answered":
        answer, answer_sha256 = reply.answer, hashlib.sha256(reply.answer).hexdigest()
        where = folder / ANSWERS
        where.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            with (where / f"{answer_sha256}.bin").open("xb") as stream:
                stream.write(answer)
        except FileExistsError:
            pass
        text = answer.decode("utf-8", "replace")
        data.update(answer_sha256=answer_sha256,
                    sentence_count=sum(1 for part in text.replace("!", ".").replace("?", ".").split(".") if part.strip()))
    for key in ("custody_sha256", "body_manifest_sha256", "span_manifest_sha256"):
        if _hex(getattr(reply, key)):
            data[key] = getattr(reply, key)
    received = ""
    if _live_start is not None:
        # Only live knowledge of a waiting/non-answer start can skip receipt
        # replay. Once an answered receipt may exist, disk recovery must settle it.
        _live_start["settled"] = not bool(answer_sha256)
    if _id(sent):
        received = _id(session_frame.write(boundary, "question_received", dict(data, dispatch_event=_id(sent))))
    try:
        # Completion waits for any reservation already holding the lock. Only
        # admission uses the nonblocking gate: this worker has already sent and
        # recorded its reply, and must merge into the newest admitted primary.
        with _MOUNT_LOCK:
            if received and answer_sha256:
                owed = dict(answer_event=received, pre=pre_checkpoint_sha256, ordinal=ordinal, owner=intent["owner"])
                try:
                    owned_by(("intent", "owe", (intent, owed)), slot_path, intent["owner"])
                except RecoveryRefused:
                    raise
                except OSError:
                    # If the write-ahead carrier itself has one transient, the
                    # live receipt can still make the original durable redo.
                    owned_by(("state", "owe", (intent, owed)), slot_path, intent["owner"])
                    raise
                owned_by(("state", "owe", (intent, owed)), slot_path, intent["owner"])
                merge_owed_answer(folder)
            else:
                current = owned_by("intent", slot_path, None)
                if not answer_sha256 and current is not None and current["owner"] == intent["owner"]:
                    # A known non-answer needs no receipt replay. Retain that
                    # terminal fact across a failed backup cleanup and restart,
                    # including observers that have no readable event ledger.
                    current["settled_non_answer"] = True
                    try:
                        _write_start(slot_path, current, "started")
                    except RecoveryRefused:
                        raise
                    except OSError:
                        # The live waiter still knows this is a non-answer. One
                        # retry makes a single publication fault recoverable even
                        # when an observer has no receipt ledger to replay later.
                        _write_start(slot_path, current, "started")
                if _recover_start(slot_path) == _RECOVERY_REFUSED:
                    raise RecoveryRefused(_RECOVERY_REFUSED)
    except Exception as exc:  # noqa: BLE001 - cleanup cannot revoke a committed continuation
        if not callback_finished:
            raise
        from g6.harness import control

        control._post_spend_error(folder, exc)
    return Dispatch("sent" if transport is not None else "unavailable", ordinal, reply.result, answer, answer_sha256,
                    _id(sent), received)


def ask_selected(boundary, folder, candidates, *, artifact: str, candidate_event: str,
                 pre_checkpoint_sha256: str, _before_dispatch=None) -> Dispatch | None:
    """The question the tool's own selection picks from ``candidates`` (``behaviour_question.select``, as
    ``g6_confirm_behaviour`` uses it), sent as plain text through ``dispatch``. None when there is no candidate: no
    slot is used. Nothing is put in the question store and no dialog is opened."""
    from g6.harness import behaviour_question as bq

    chosen, _plan = bq.select(candidates)
    if chosen is None:
        return None
    case, _rule = chosen.questions(artifact)
    return dispatch(boundary, folder, bq.question_text(case), candidate_event=candidate_event,
                    pre_checkpoint_sha256=pre_checkpoint_sha256, _before_dispatch=_before_dispatch)


def digest_binding(boundary, ordinal: int) -> str:
    """The opaque binding a transport is given: no task text, path or question content."""
    from g6.core.ledger import digest

    return digest(["g6.question_binding.v1", boundary.session_id, boundary.task, ordinal])


def checkpoint(boundary, folder, post_checkpoint_sha256: str | None) -> str:
    """Publish an answer checkpoint, or return a stable recovery refusal/unknown code."""
    try:
        return _checkpoint(boundary, folder, post_checkpoint_sha256)
    except RecoveryRefused:
        return _RECOVERY_REFUSED
    except OSError:
        return _RECOVERY_UNKNOWN


def _checkpoint(boundary, folder, post_checkpoint_sha256: str | None) -> str:
    """After an answer, at the next review or at the phase's end: ``answer_checkpoint`` with both checkpoints, once.
    The status written, or "" when no answer waits for one."""
    from g6.harness import session_frame

    folder = Path(folder)
    with recovery_lock():
        slots = _open_slots(folder)
        if _blocked_recovery(folder / SLOTS):
            return _RECOVERY_REFUSED
        pending = slots.get("pending")
        if not isinstance(pending, dict) or not _hex(pending.get("answer_event")) or not _hex(pending.get("pre")):
            return ""
        status = ("missing" if not _hex(post_checkpoint_sha256) else
                  "changed" if post_checkpoint_sha256 != pending["pre"] else "no_change")
        data = dict(answer_event=pending["answer_event"], pre_checkpoint_sha256=pending["pre"], status=status)
        if status != "missing":
            data["post_checkpoint_sha256"] = post_checkpoint_sha256
        session_frame.write(boundary, "answer_checkpoint", data, occurrence_id=pending["answer_event"])
        remaining = dict(slots)
        remaining.pop("pending", None)
        remaining["delivered"] = [*slots.get("delivered", []), pending["answer_event"]]
        _publish_slots(folder / SLOTS, remaining)
        return status
