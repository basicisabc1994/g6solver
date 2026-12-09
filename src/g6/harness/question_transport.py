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
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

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
# Keep live observer boundaries available for retries; ordinary EventBoundary attribution is
# also in the intent, so reopening in another process does not depend on this cache.
_START_BOUNDARIES: dict[Path, object] = {}
_RECOVERY_REFUSED = "question_recovery_refused"


def _owner(value) -> bool:
    return (isinstance(value, dict) and set(value) == {"request_id", "nonce"}
            and _hex(value["request_id"]) and _hex(value["nonce"]))


def _owns(record: dict, actor: dict) -> bool:
    return (isinstance(record, dict) and isinstance(actor, dict)
            and _owner(actor.get("owner")) and record.get("owner") == actor["owner"])


def _read_slots(path: Path) -> dict:
    held = json.loads(path.read_bytes())
    return (held if isinstance(held, dict) and type(held.get("used")) is int and held["used"] >= 0
            else {"used": MAX_QUESTIONS})


def mount(transport: Transport | None) -> None:
    """The custodian's explicit act, in Python only: no setting, tool argument or file mounts a transport."""
    global _MOUNTED
    with _MOUNT_LOCK:
        _MOUNTED = transport


def mounted() -> Transport | None:
    with _MOUNT_LOCK:
        return _MOUNTED


def _slots(folder: Path) -> dict:
    try:
        path = Path(folder) / SLOTS
        restore = path.with_name(path.name + ".restore")
        # Snapshot without the lock: a suspended status reader cannot block a dispatch. Its copy is
        # usable only if the current primary's generation still owns that exact recovery copy.
        try:
            backup = restore.read_bytes()
        except FileNotFoundError:
            backup = None
        with _MOUNT_LOCK:
            try:
                refusal = _recover_start(path)
            except FileNotFoundError as exc:
                raise OSError("question start recovery evidence is incomplete") from exc
            state = _slot_state(path)
            if refusal:
                return _read_slots(path)  # Refusal is read-only, including all recovery evidence.
            if state["mid_write"]:
                try:
                    recorded = json.loads(path.with_name(path.name + ".restore.state").read_bytes())
                except (FileNotFoundError, ValueError):
                    recorded = {}
                if not _owns(state, recorded):
                    return _read_slots(path)
                if backup is None or hashlib.sha256(backup).hexdigest() != state.get("restore_sha256"):
                    return {"used": MAX_QUESTIONS}
                _restore_slots(path, None if state.get("absent") else backup)
            else:
                try:
                    recorded = json.loads(path.with_name(path.name + ".restore.state").read_bytes())
                except (FileNotFoundError, ValueError):
                    recorded = None
                # Compatibility for pre-intent rollback requests left on disk by an earlier build.
                # New starts are recovered above through their write-ahead intent. Ledger-only
                # answer/checkpoint publications still use the mid-write marker and backup.
                if (isinstance(recorded, dict) and recorded.get("rollback") is True
                        and recorded.get("mid_write") is True
                        and type(recorded.get("generation")) is int
                        and recorded["generation"] == state["generation"]):
                    if not _owns(state, recorded) or state.get("start_outcome") == "started":
                        return _read_slots(path)
                    # The pre-lock snapshot may predate this reservation. Read its owned copy
                    # under the lock; an unreadable or mismatched request must retain evidence.
                    try:
                        backup = restore.read_bytes()
                    except FileNotFoundError:
                        return {"used": MAX_QUESTIONS}
                    if (type(recorded.get("absent")) is not bool
                            or (recorded["absent"] and backup != b"")
                            or hashlib.sha256(backup).hexdigest() != recorded.get("restore_sha256")):
                        return {"used": MAX_QUESTIONS}
                    _restore_slots(path, None if recorded["absent"] else backup)
                else:
                    # An unowned/older copy is not ours to delete, even when it cannot apply.
                    if isinstance(recorded, dict) and _owns(state, recorded):
                        _discard_slots_backup(path)
                    elif (not restore.exists()
                          and not path.with_name(path.name + ".restore.state").exists()):
                        _discard_slots_backup(path)  # Preserve the historical empty-cleanup boundary.
            return _read_slots(path)
    except FileNotFoundError:
        return {"used": 0}
    except (OSError, ValueError):
        return {"used": MAX_QUESTIONS}      # a ledger that cannot be read gives no further slot


def used(folder: Path) -> int:
    return _slots(folder)["used"]


def _id(result) -> str:
    return result.event_id if result is not None and result.status in _STORED else ""


def _hex(value: str) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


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
        if path.read_bytes() != data:
            raise OSError("incomplete question ledger publication")
    finally:
        temporary.unlink(missing_ok=True)


def _start_file(path: Path) -> Path:
    return path.with_name(path.name + ".intent")


def _write_start(path: Path, intent: dict, step: str) -> None:
    intent["step"] = step
    _atomic_slot_file(_start_file(path), json.dumps(intent).encode("utf-8"))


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
    state = _slot_state(path)
    prior = path.read_bytes() if path.exists() else b""
    unchanged = (hashlib.sha256(prior).hexdigest() == intent["restore_sha256"]
                 and intent["absent"] == (not path.exists()))
    if (state["generation"] == intent["generation"] - 1 and not state["mid_write"]
            and state.get("owner") == intent["prior_owner"]):
        # Preparation never bound the backup: no primary mutation was permitted yet.
        if not unchanged:
            raise OSError(_RECOVERY_REFUSED)
        _mark_slots(path, dict(generation=intent["generation"], mid_write=False,
                              owner=intent["owner"], start_outcome="restored"))
        return
    if (not _owns(state, intent) or state["generation"] != intent["generation"]
            or state.get("start_outcome") == "started"):
        raise OSError(_RECOVERY_REFUSED)
    if unchanged and state.get("start_outcome") in ("restored", "cancelled"):
        return
    backup = path.with_name(intent["backup"])
    previous = backup.read_bytes()
    if (hashlib.sha256(previous).hexdigest() != intent["restore_sha256"]
            or (intent["absent"] and previous != b"")):
        raise OSError("question start backup is incomplete")
    restoring = dict(generation=intent["generation"], mid_write=True,
                     restore_sha256=intent["restore_sha256"], absent=intent["absent"],
                     owner=intent["owner"], start_outcome="restoring")
    _mark_slots(path, restoring)
    # Retain the checked copy throughout restoration and cancellation, including retries.
    _atomic_slot_file(backup, previous)
    if intent["absent"]:
        path.unlink(missing_ok=True)
    else:
        _atomic_slot_file(path, previous)
    _mark_slots(path, dict(generation=intent["generation"], mid_write=False,
                          owner=intent["owner"], start_outcome="restored"))


def _clean_start(path: Path, intent: dict) -> None:
    """Consume a cancelled backup only after terminal publication; an interrupted fallback is redoable."""
    state = _slot_state(path)
    if (not _owns(state, intent) or state["generation"] != intent["generation"]
            or state.get("start_outcome") != intent["step"]):
        raise OSError(_RECOVERY_REFUSED)
    if intent["step"] == "started" or intent["absent"]:
        _discard_slots_backup(path)
        return
    backup = path.with_name(intent["backup"])
    try:
        previous = backup.read_bytes()
    except FileNotFoundError:
        _discard_slots_backup(path)
        return
    if hashlib.sha256(previous).hexdigest() != intent["restore_sha256"]:
        raise OSError("terminal question start backup is incomplete")
    # A prior fallback may have stopped mid-write; the terminal intent still owns this redo.
    _atomic_slot_file(path, previous)
    path.with_name(path.name + ".restore.state").unlink(missing_ok=True)
    try:
        backup.replace(path)
    except OSError:
        if not backup.exists():
            raise
        path.write_bytes(previous)
        with path.open("r+b") as stream:
            os.fsync(stream.fileno())
        if path.read_bytes() != previous:
            raise OSError("question start cleanup did not preserve the ledger")
        backup.unlink(missing_ok=True)


def _recover_start(path: Path) -> str | None:
    """Replay one start intent on every open; clear it only after terminal cleanup."""
    from g6.harness import session_frame

    try:
        intent = json.loads(_start_file(path).read_bytes())
    except FileNotFoundError:
        _START_BOUNDARIES.pop(path, None)
        return
    except ValueError:
        return _RECOVERY_REFUSED
    # Unknown ownership (including old-format intents) is readable, never destructive.
    if (not isinstance(intent, dict) or not _owner(intent.get("owner"))
            or intent.get("request_id") != intent["owner"]["request_id"]
            or intent.get("ledger") != os.path.normcase(os.path.abspath(path))):
        return _RECOVERY_REFUSED
    if (not isinstance(intent, dict) or intent.get("version") != 1
            or type(intent.get("generation")) is not int or intent["generation"] < 1
            or intent.get("backup") != path.name + ".restore"
            or type(intent.get("absent")) is not bool or not _hex(intent.get("restore_sha256"))
            or not _hex(intent.get("request_id"))
            or type(intent.get("published")) is not bool
            or intent.get("channel") not in ("scripted", "unavailable")
            or intent.get("reason") not in ("decision_unrecorded", "worker_not_started")
            or (intent.get("dispatch_event") != "" and not _hex(intent.get("dispatch_event")))
            or not isinstance(intent.get("reservation"), dict)
            or type(intent["reservation"].get("used")) is not int
            or not isinstance(intent.get("boundary"), dict)
            or "prior_owner" not in intent
            or (intent["prior_owner"] is not None and not _owner(intent["prior_owner"]))
            or intent.get("step") not in ("intent", "reserved", "publishing", "published", "starting",
                                          "restored", "cancelled", "started")):
        return _RECOVERY_REFUSED
    try:
        state = _slot_state(path)
    except ValueError:
        return _RECOVERY_REFUSED
    if _owns(state, intent):
        if (state["generation"] != intent["generation"]
                or (state.get("start_outcome") == "started" and intent["step"] != "started")
                or (state.get("start_outcome") == "cancelled"
                    and intent["step"] not in ("restored", "cancelled"))):
            return _RECOVERY_REFUSED
    else:
        # Only a pristine pre-reservation ledger can admit a not-yet-bound intent.
        # The local ledger address, prior owner and exact bytes bind this non-destructive cut.
        prior = path.read_bytes() if path.exists() else b""
        if (intent["step"] != "intent" or state["mid_write"]
                or state["generation"] != intent["generation"] - 1
                or "prior_owner" not in intent or state.get("owner") != intent["prior_owner"]
                or hashlib.sha256(prior).hexdigest() != intent["restore_sha256"]
                or intent["absent"] != (not path.exists())):
            return _RECOVERY_REFUSED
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
                              owner=intent["owner"], start_outcome="cancelled"))
        _write_start(path, intent, "cancelled")
    else:
        # Confirmation remains authoritative after the transient intent has been consumed.
        _mark_slots(path, dict(generation=intent["generation"], mid_write=False,
                              owner=intent["owner"], start_outcome=intent["step"]))
    _clean_start(path, intent)
    _start_file(path).unlink(missing_ok=True)
    _START_BOUNDARIES.pop(path, None)


def _slot_state(path: Path) -> dict:
    """The primary's generation marker is separate so rollback preserves legacy ledger bytes exactly."""
    try:
        state = json.loads(path.with_name(path.name + ".state").read_bytes())
    except FileNotFoundError:
        return {"generation": 0, "mid_write": False}
    if (not isinstance(state, dict) or type(state.get("generation")) is not int or state["generation"] < 0
            or type(state.get("mid_write")) is not bool):
        raise ValueError("invalid question ledger generation")
    return state


def _mark_slots(path: Path, state: dict) -> None:
    _atomic_slot_file(path.with_name(path.name + ".state"), json.dumps(state).encode("utf-8"))


def _prepare_slots(path: Path, previous: bytes | None) -> None:
    state = _slot_state(path)
    try:
        intent = json.loads(_start_file(path).read_bytes())
    except FileNotFoundError:
        intent = None
    if intent is not None:
        if (not _owner(intent.get("owner"))
                or intent.get("ledger") != os.path.normcase(os.path.abspath(path))
                or state.get("owner") != intent.get("prior_owner")
                or intent.get("generation") != state["generation"] + 1):
            raise OSError(_RECOVERY_REFUSED)
        owner = intent["owner"]
        outcome = "unconfirmed"
    else:
        if _blocked_recovery(path):
            raise OSError(_RECOVERY_REFUSED)
        owner = state.get("owner")
        if not _owner(owner):
            owner = dict(request_id=hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
                         nonce=hashlib.sha256(uuid.uuid4().bytes).hexdigest())
        outcome = state.get("start_outcome", "ledger")
    backup = previous if previous is not None else b""
    _atomic_slot_file(path.with_name(path.name + ".restore"), backup)
    # This durable marker binds the backup to the primary's mid-write generation. It is published
    # only after the entire backup is checked, and before any byte of the primary is touched.
    state = dict(generation=state["generation"] + 1, mid_write=True,
                 restore_sha256=hashlib.sha256(backup).hexdigest(), absent=previous is None,
                 owner=owner, start_outcome=outcome)
    _atomic_slot_file(path.with_name(path.name + ".restore.state"), json.dumps(state).encode("utf-8"))
    _mark_slots(path, state)


def _discard_slots_backup(path: Path) -> None:
    path.with_name(path.name + ".restore.state").unlink(missing_ok=True)
    path.with_name(path.name + ".restore").unlink(missing_ok=True)


def _finish_slots(path: Path, *, retain_backup: bool = False) -> None:
    state = _slot_state(path)
    if not _owner(state.get("owner")):
        raise OSError(_RECOVERY_REFUSED)
    _mark_slots(path, dict(generation=state["generation"], mid_write=False,
                          owner=state["owner"], start_outcome=state.get("start_outcome", "ledger")))
    if not retain_backup:
        _discard_slots_backup(path)


def _publish_slots(path: Path, slots: dict) -> None:
    previous = path.read_bytes() if path.exists() else None
    if _start_file(path).exists() or _slot_state(path)["mid_write"]:
        raise OSError("question ledger recovery remains incomplete")
    _prepare_slots(path, previous)
    try:
        path.write_bytes(json.dumps(slots).encode("utf-8"))
        _finish_slots(path)
    except Exception:
        _restore_slots(path, previous)
        raise


def _blocked_recovery(path: Path) -> bool:
    """Refused evidence remains untouched and cannot be replaced by a new publication."""
    if _start_file(path).exists():
        return True
    try:
        recorded = json.loads(path.with_name(path.name + ".restore.state").read_bytes())
    except FileNotFoundError:
        return path.with_name(path.name + ".restore").exists()
    except ValueError:
        return True
    return not isinstance(recorded, dict) or not _owns(_slot_state(path), recorded)


def _restore_slots(path: Path, previous: bytes | None) -> None:
    """Recover ledger-only publications and pre-intent backups, preserving the exact prior ledger."""
    with _MOUNT_LOCK:
        state = _slot_state(path)
        restore = path.with_name(path.name + ".restore")
        recovery_state = path.with_name(path.name + ".restore.state")
        try:
            actor = json.loads(recovery_state.read_bytes())
        except (FileNotFoundError, ValueError) as exc:
            raise OSError(_RECOVERY_REFUSED) from exc
        if (not isinstance(actor, dict) or not _owns(state, actor)
                or actor.get("generation") != state["generation"]
                or (not state["mid_write"] and state.get("start_outcome") == "started")):
            raise OSError(_RECOVERY_REFUSED)
        if not state["mid_write"]:
            if (not path.exists() and previous is None) or (path.exists() and path.read_bytes() == previous):
                _discard_slots_backup(path)
                return
            # An unstarted worker still owns its completed reservation's backup. Rebind only that
            # exact generation before refreshing the copy, so an interrupted refresh remains recoverable.
            try:
                backup = restore.read_bytes()
                recorded = json.loads(recovery_state.read_bytes())
            except (FileNotFoundError, ValueError):
                backup, recorded = None, None
            if (isinstance(recorded, dict) and recorded.get("mid_write") is True
                    and type(recorded.get("generation")) is int
                    and recorded["generation"] == state["generation"]
                    and backup == (previous if previous is not None else b"")
                    and hashlib.sha256(backup).hexdigest() == recorded.get("restore_sha256")
                    and recorded.get("absent") is (previous is None)):
                # Publish the request independently first. If the primary marker cannot be
                # rebound, reopening must still recover this unstarted worker's reservation.
                recorded = dict(recorded, rollback=True)
                _atomic_slot_file(recovery_state, json.dumps(recorded).encode("utf-8"))
                _mark_slots(path, recorded)
            else:
                raise OSError(_RECOVERY_REFUSED)
            state = _slot_state(path)
        try:
            backup = restore.read_bytes()
            recorded = json.loads(recovery_state.read_bytes())
        except (FileNotFoundError, ValueError) as exc:
            raise OSError("question slot recovery metadata is incomplete") from exc
        if (recorded != state or hashlib.sha256(backup).hexdigest() != state.get("restore_sha256")
                or backup != (previous if previous is not None else b"")):
            raise OSError("question slot recovery does not match its generation")
        # Atomic refresh leaves the old bound copy in place until the new copy succeeds.
        _atomic_slot_file(restore, backup)
        if previous is None:
            path.unlink(missing_ok=True)
        else:
            # Restore and sync the primary without consuming the only recovery evidence. The completed
            # marker can then become authoritative even if the process stops before the final rename.
            _atomic_slot_file(path, previous)
        _mark_slots(path, dict(generation=state["generation"], mid_write=False,
                              owner=state["owner"], start_outcome=state.get("start_outcome", "ledger")))
        recovery_state.unlink(missing_ok=True)
        # Consume the backup last: every earlier cut leaves it available for a retry.
        if previous is None:
            restore.unlink(missing_ok=True)
        else:
            try:
                restore.replace(path)
            except OSError:
                if not restore.exists():
                    raise  # Replacement completed; the restored primary already has a completed marker.
                # A failed rename has not consumed the backup. Rebind it before the historical direct-write
                # fallback, so a partial fallback remains recoverable, too.
                _atomic_slot_file(recovery_state, json.dumps(state).encode("utf-8"))
                _mark_slots(path, state)
                path.write_bytes(previous)
                with path.open("r+b") as stream:
                    os.fsync(stream.fileno())
                if path.read_bytes() != previous:
                    raise OSError("question slot recovery did not preserve the ledger")
                _finish_slots(path)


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

    with _MOUNT_LOCK:
        transport = mounted()
        if _before_dispatch is not None and transport is None:
            _before_dispatch(False)
            return Dispatch("unavailable", used(folder))
        slots = _slots(folder)
        ordinal = slots["used"] + 1
        channel = "scripted" if transport is not None else "unavailable"
        head = dict(question_sha256=hashlib.sha256(question.encode("utf-8")).hexdigest(), ordinal=ordinal,
                    channel=channel, pre_checkpoint_sha256=pre_checkpoint_sha256, candidate_event=candidate_event)
        if ordinal > MAX_QUESTIONS:
            sent = session_frame.write(boundary, "question_dispatched", dict(head, status="cap_refused"))
            if _before_dispatch is not None:
                _before_dispatch(False)
            return Dispatch("cap_refused", ordinal, dispatch_event=_id(sent))
        if _blocked_recovery(folder / SLOTS):
            if _before_dispatch is not None:
                _before_dispatch(False)
            return Dispatch("unavailable", slots["used"])
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        slot_path = folder / SLOTS
        previous = slot_path.read_bytes() if slot_path.exists() else None
        sent = None
        request_id = hashlib.sha256(uuid.uuid4().bytes).hexdigest()
        attribution = {key: getattr(boundary, key, None)
                       for key in ("task", "run", "session_id", "phase", "invocation_id")}
        attribution["project"] = getattr(getattr(boundary, "record", None), "project", None)
        from g6.harness.workflow.typed_writer import event_id

        intent = dict(version=1, request_id=request_id,
                      owner=dict(request_id=request_id, nonce=hashlib.sha256(uuid.uuid4().bytes).hexdigest()),
                      prior_owner=_slot_state(slot_path).get("owner"),
                      ledger=os.path.normcase(os.path.abspath(slot_path)), reservation=dict(slots, used=ordinal),
                      backup=slot_path.name + ".restore", generation=_slot_state(slot_path)["generation"] + 1,
                      absent=previous is None, restore_sha256=hashlib.sha256(previous or b"").hexdigest(),
                      boundary=attribution, channel=channel, reason="decision_unrecorded", published=False,
                      dispatch_event=event_id(boundary.run, "question_dispatched", request_id)
                      if attribution["run"] is not None else "")
        _START_BOUNDARIES[slot_path] = boundary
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
            if _before_dispatch is not None and not _before_dispatch(True):
                return Dispatch("unavailable", slots["used"])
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
                                        owner=intent["owner"], start_outcome="started"))
            accepted = True
            start_confirmed.set()
            _recover_start(slot_path)
        finally:
            if not accepted:
                try:
                    _recover_start(slot_path)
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
    if _id(sent):
        received = _id(session_frame.write(boundary, "question_received", dict(data, dispatch_event=_id(sent))))
    if received and answer_sha256:
        with _MOUNT_LOCK:
            slots = _slots(folder)
            slots.update(used=max(slots["used"], ordinal),
                         pending={"answer_event": received, "pre": pre_checkpoint_sha256})
            _publish_slots(folder / SLOTS, slots)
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
    """After an answer, at the next review or at the phase's end: ``answer_checkpoint`` with both checkpoints, once.
    The status written, or "" when no answer waits for one."""
    from g6.harness import session_frame

    folder = Path(folder)
    with _MOUNT_LOCK:
        slots = _slots(folder)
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
        session_frame.write(boundary, "answer_checkpoint", data)
        _publish_slots(folder / SLOTS, {"used": slots["used"]})
        return status
