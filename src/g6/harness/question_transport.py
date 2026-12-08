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
        held = json.loads((Path(folder) / SLOTS).read_bytes())
        return held if isinstance(held, dict) and type(held.get("used")) is int and held["used"] >= 0 else {"used": 0}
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


def dispatch(boundary, folder, question: str, *, candidate_event: str, pre_checkpoint_sha256: str,
             clock=None, _before_dispatch=None) -> Dispatch:
    """Use one slot and send ``question`` through the mounted transport, recording ``question_dispatched`` before the
    send and ``question_received`` after it. Wait at most ``MAX_SECONDS`` on the worker; a timeout spends the slot
    and records an error. A late worker cannot publish its reply. With no transport: ``unavailable``, no send.
    ``_before_dispatch`` is the Stop's final decision writer: called with availability under the mount lock,
    returning the decision event id. An unavailable Stop or an unrecorded decision spends no slot."""
    from g6.harness import session_frame

    folder = Path(folder)
    with _MOUNT_LOCK:
        transport = mounted()
        if _before_dispatch is not None:
            # A Stop finalises its ask/defer here, after selection and the fresh checkpoint, under the
            # same lock as mount/withdrawal and slot reservation. Direct dispatch keeps its unavailable slot rule.
            candidate_event = _before_dispatch(transport is not None)
            if transport is None or not candidate_event:
                return Dispatch("unavailable", used(folder))
        slots = _slots(folder)
        ordinal = slots["used"] + 1
        channel = "scripted" if transport is not None else "unavailable"
        head = dict(question_sha256=hashlib.sha256(question.encode("utf-8")).hexdigest(), ordinal=ordinal,
                    channel=channel, pre_checkpoint_sha256=pre_checkpoint_sha256, candidate_event=candidate_event)
        if ordinal > MAX_QUESTIONS:
            sent = session_frame.write(boundary, "question_dispatched", dict(head, status="cap_refused"))
            return Dispatch("cap_refused", ordinal, dispatch_event=_id(sent))
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        (folder / SLOTS).write_bytes(json.dumps({"used": ordinal}).encode("utf-8"))   # used before any send
        sent = session_frame.write(boundary, "question_dispatched", dict(
            head, status="sent" if transport is not None else "unavailable"))
    # Production uses the high-resolution monotonic counter (Windows monotonic_ns is too coarse).
    # Keep the historical seconds-clock seam for callers supplying a deterministic clock explicitly.
    clock_ns = time.perf_counter_ns if clock is None else lambda: int(clock() * 1_000_000_000)
    began = clock_ns()
    deadline = began + int(MAX_SECONDS * 1_000_000_000)
    seconds = 0.0
    reply = Reply("unavailable")
    if transport is not None:
        # The worker and waiter arbitrate once under this lock. Only the waiter writes files/events.
        reply_lock = threading.Lock()
        closed = False
        binding = digest_binding(boundary, ordinal)

        def ask():
            nonlocal reply, seconds, closed
            try:
                found = transport.ask(question, binding)
            except Exception:  # noqa: BLE001 - a failing transport leaves an error and its slot stays used
                found = Reply("error")
            with reply_lock:
                if closed:
                    return
                arrived = clock_ns()
                seconds = max(0.0, (arrived - began) / 1_000_000_000)
                if (arrived <= deadline and isinstance(found, Reply) and found.result in RESULTS
                        and isinstance(found.answer, bytes) and len(found.answer) <= MAX_ANSWER_BYTES):
                    reply = found
                closed = True

        reply = Reply("error")
        try:
            worker = threading.Thread(target=ask, daemon=True)
            worker.start()
            remaining = MAX_SECONDS
            while True:
                worker.join(remaining)
                with reply_lock:
                    if closed:
                        break
                    ended = clock_ns()
                    if ended >= deadline:
                        seconds = max(0.0, (ended - began) / 1_000_000_000)
                        closed = True
                        break
                    # A coarse/early relative wait is not a timeout until the same counter reaches the deadline.
                    remaining = (deadline - ended) / 1_000_000_000
        except Exception:  # noqa: BLE001 - a worker that cannot start or join is also an error result
            with reply_lock:
                if not closed:
                    seconds = max(0.0, (clock_ns() - began) / 1_000_000_000)
                    reply, closed = Reply("error"), True
    else:
        seconds = max(0.0, (clock_ns() - began) / 1_000_000_000)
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
        slots = {"used": ordinal, "pending": {"answer_event": received, "pre": pre_checkpoint_sha256}}
        (folder / SLOTS).write_bytes(json.dumps(slots).encode("utf-8"))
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
    (folder / SLOTS).write_bytes(json.dumps({"used": slots["used"]}).encode("utf-8"))
    return status
