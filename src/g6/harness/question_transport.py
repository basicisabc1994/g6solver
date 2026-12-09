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
            state = _slot_state(path)
            if state["mid_write"]:
                if backup is None or hashlib.sha256(backup).hexdigest() != state.get("restore_sha256"):
                    return {"used": MAX_QUESTIONS}
                _restore_slots(path, None if state.get("absent") else backup)
            else:
                try:
                    recorded = json.loads(path.with_name(path.name + ".restore.state").read_bytes())
                except (FileNotFoundError, ValueError):
                    recorded = None
                # A failed startup records rollback ownership before rebinding the primary marker.
                # A completed reservation alone cannot distinguish it from a started worker whose
                # cleanup failed. Require the explicit request and its exact generation and copy.
                if (isinstance(recorded, dict) and recorded.get("rollback") is True
                        and recorded.get("mid_write") is True
                        and type(recorded.get("generation")) is int
                        and recorded["generation"] == state["generation"]):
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
                    _discard_slots_backup(path)  # unbound, partial or older than the primary
            held = json.loads(path.read_bytes())
            return (held if isinstance(held, dict) and type(held.get("used")) is int and held["used"] >= 0
                    else {"used": MAX_QUESTIONS})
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
    backup = previous if previous is not None else b""
    _atomic_slot_file(path.with_name(path.name + ".restore"), backup)
    # This durable marker binds the backup to the primary's mid-write generation. It is published
    # only after the entire backup is checked, and before any byte of the primary is touched.
    state = dict(generation=state["generation"] + 1, mid_write=True,
                 restore_sha256=hashlib.sha256(backup).hexdigest(), absent=previous is None)
    _atomic_slot_file(path.with_name(path.name + ".restore.state"), json.dumps(state).encode("utf-8"))
    _mark_slots(path, state)


def _discard_slots_backup(path: Path) -> None:
    path.with_name(path.name + ".restore.state").unlink(missing_ok=True)
    path.with_name(path.name + ".restore").unlink(missing_ok=True)


def _finish_slots(path: Path, *, retain_backup: bool = False) -> None:
    state = _slot_state(path)
    _mark_slots(path, dict(generation=state["generation"], mid_write=False))
    if not retain_backup:
        _discard_slots_backup(path)


def _publish_slots(path: Path, slots: dict) -> None:
    previous = path.read_bytes() if path.exists() else None
    if _slot_state(path)["mid_write"]:
        raise OSError("question ledger recovery remains incomplete")
    _prepare_slots(path, previous)
    try:
        path.write_bytes(json.dumps(slots).encode("utf-8"))
        _finish_slots(path)
    except Exception:
        _restore_slots(path, previous)
        raise


def _restore_slots(path: Path, previous: bytes | None) -> None:
    """Undo only the primary's current mid-write generation, preserving the exact prior ledger."""
    with _MOUNT_LOCK:
        state = _slot_state(path)
        restore = path.with_name(path.name + ".restore")
        recovery_state = path.with_name(path.name + ".restore.state")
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
                _prepare_slots(path, previous)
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
        _mark_slots(path, dict(generation=state["generation"], mid_write=False))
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

    def ask():
        nonlocal reply, arrived, closed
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
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        slot_path = folder / SLOTS
        previous = slot_path.read_bytes() if slot_path.exists() else None
        sent, accepted = None, False
        cancellation_reason = "decision_unrecorded"
        try:
            _prepare_slots(slot_path, previous)
            slot_path.write_bytes(json.dumps(dict(slots, used=ordinal)).encode("utf-8"))
            sent = session_frame.write(boundary, "question_dispatched", dict(
                head, status="sent" if transport is not None else "unavailable"))
            if not _id(sent):
                return Dispatch("unavailable", slots["used"])
            if _before_dispatch is not None and not _before_dispatch(True):
                return Dispatch("unavailable", slots["used"])
            cancellation_reason = "worker_not_started"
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
            accepted = True
            _discard_slots_backup(slot_path)
        finally:
            if not accepted:
                try:
                    if _id(sent) and transport is not None:
                        cancelled = session_frame.write(boundary, "question_dispatch_cancelled", dict(
                            dispatch_event=_id(sent), reason=cancellation_reason))
                        if not _id(cancelled):
                            raise OSError("question dispatch cancellation was not recorded")
                finally:
                    _restore_slots(slot_path, previous)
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
