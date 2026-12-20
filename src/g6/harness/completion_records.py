# SPDX-License-Identifier: Apache-2.0
"""The completion loop's records, read and written as typed records: a run's ``state.json`` and a session's
``task.json``.

Each is read only in its shape (``g6.core.decoder_limits.shaped``): every field G6 knows has exactly its type, a JSON key
given twice is refused, a settled run says how it ended (``done``, ``code`` and ``ending`` together), each review names
its verdict, the patch it read, its test file and what that test did, each round names what failed and the tree it
went back on, and each scout's set where it is and why it was left out. Writing checks the same shape first, so the
loop never keeps a record it could not read back.

A record that is not in its shape is an explicit error, never a partial dict a caller reads past: the run reads as one
that left no clean review (``G6_E_NO_CLEAN_REVIEW``, ending ``untested``), with :data:`UNREADABLE_STATE` as its stop, no
origin but unknown, and nothing it held reused. So a damaged, torn or half-written record can never read as a review
that found nothing. A field G6 does not know is kept as it is: a record an older or a later G6 wrote still loads, while a
field it must hold and lacks (above; every record from 0.3.0 on holds them) makes it unreadable, never a default.

What it cannot do: tell a well-formed record G6 wrote from one written to look like it. The receipt beside each record
proves the bytes are the ones their producer completed, not who produced them.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from g6.core.decoder_limits import ListOf, decode, shaped
from g6.harness.patch_report import ENDINGS

#: The stable code a run whose record cannot be read ends with: whatever it held, it left no clean review.
NO_CLEAN_REVIEW = "G6_E_NO_CLEAN_REVIEW"
#: What such a run says, in G6's own words: nothing of the record is repeated.
UNREADABLE_STATE = ("G6 cannot read this run's retained completion record ({why}), so it reports nothing from it: no "
                    "review of it counts as clean and no count of its requests is known. A new loop reviews the patch: "
                    "the next prompt in Claude Code, or a new session over MCP.")
#: A run's request count, as the review loop's reply carries it.
SENT = "requests_sent"

#: A review of the review-until-clean loop: what it said, what it read and what its test did.
REVIEW = ({"verdict": str, "file": str, "patch": str, "results": dict},
          {"n": int, "rule": str, "why": str, "test": str, "error": str, "reviewer": str, "told": str, "claimed": str,
           "unrun": str, "boundary": str, "test_path": str, "failed": dict, "notes": dict, "observations": dict,
           "check_sources": dict, "masked": int, "review_returned": bool, "timeout_not_enforced": list,
           "timeout_notice_attempts": list})
#: The scouts' loop's critic: one reply, with no round of its own.
CRITIC = ({"verdict": str}, {key: kind for key, kind in REVIEW[1].items()} | {"file": str, "patch": str})
#: A round of either loop: what failed, the text that went back, and the tree it went back on (None until it has).
ROUND = ({"failing": ListOf(str), "text": str, "tree": (str, None)}, {})
#: A scout's set, and its run at the base commit (``completion_loop.ProbeRun``'s fields, and only those).
SET = ({"where": str, "left_out": str}, {"at_base": (dict, None), "refused": ListOf(str), "when": str})
PROBE_RUN = ({"exit": (int, None), "results": dict, "texts": dict},
             {"tail": str, "boundary": str, "kinds": dict, "assertions": dict})
#: The run itself.
STATE = {"done": bool, "code": str, "ending": str, "ended_patch": str, "report_sha256": str, "stop": str, "left": str,
         "reviewed": str, "started": float, "agent": str, "sets": dict, "rounds": ListOf(dict),
         "scout_rounds": ListOf(dict), "reviews": ListOf(dict), "critic": dict, "ran": dict, "boundary": str,
         "reviewer_notes": dict, "late": str, "visible": str, "final_assessment": dict, "workflow_evidence": (dict, None),
         "check_repairs": int, "row_due": str, "row": str, SENT: int, "consent_sources": list}
#: What a session's first call bound: its repository, its task and its base commit (and, for a hook's later loop, its
#: place in the session).
TASK = ({"repo": str, "task": str, "base": str}, {"run": int})


class RecordError(ValueError):
    """A record that is not in its shape: ``where`` names the first field that is not."""

    def __init__(self, where: str, why: str = "is not in its shape") -> None:
        super().__init__(f"{where} {why}")
        self.where = where


class StateRecord(dict):
    """A run's retained state, read in its shape. It is the mapping the loop has always kept, so its JSON is unchanged,
    with ``readable``: False for the stand-in of a record that could not be read, which is never written back."""

    readable: bool = True
    problem: str = ""


def _fields(record: Any, shape: tuple[dict, dict], where: str) -> None:
    required, optional = shape
    if not isinstance(record, dict):
        raise RecordError(where, "is not an object")
    for name, kind in (*required.items(), *optional.items()):
        if name not in record:
            if name in required:
                raise RecordError(f"{where}.{name}", "is missing")
            continue
        if not shaped({name: record[name]}, {name: kind}):
            raise RecordError(f"{where}.{name}")


def _mapping(value: dict, kind: Any, where: str) -> None:
    # entries are named by position, never by key: a key is the record's own content (a file, a label), not G6's words
    for n, one in enumerate(value.values()):
        if not shaped({"value": one}, {"value": kind}):
            raise RecordError(f"{where}[{n}]")


def _code(value: str, where: str) -> None:
    from g6.invariants import ERROR_CODE_PATTERN

    if value and not ERROR_CODE_PATTERN.fullmatch(value):
        raise RecordError(where, "is not a G6 code")


def _review(one: Any, where: str, shape: tuple[dict, dict] = REVIEW) -> None:
    _fields(one, shape, where)
    if "results" in one:
        _mapping(one["results"], str, f"{where}.results")
    if "failed" in one:
        _mapping(one["failed"], ListOf(str), f"{where}.failed")


def check_state(state: Mapping, *, legacy: bool = False) -> None:
    """Raise :class:`RecordError` unless ``state`` is a run's state in its shape."""
    _fields(state, ({}, STATE), "state")
    if state.get("done"):
        for name in ("code", "ending"):
            if name not in state:
                raise RecordError(f"state.{name}", "is missing from a settled run")
    if state.get("ending", "") not in ("", *ENDINGS):
        raise RecordError("state.ending", "is no ending the loop gives")
    _code(state.get("code", ""), "state.code")
    for name in (SENT, "check_repairs"):
        if state.get(name, 0) < 0:
            raise RecordError(f"state.{name}", "is negative")
    for n, one in enumerate(state.get("reviews", ())):
        shape = REVIEW
        if legacy:
            # 0.4.0 retained reviews did not carry patch. Keep the absence as
            # unknown on reads; new saves still require the explicit field.
            shape = ({key: kind for key, kind in REVIEW[0].items() if key != "patch"},
                     {**REVIEW[1], "patch": str})
        _review(one, f"state.reviews[{n}]", shape)
    if "critic" in state:
        _review(state["critic"], "state.critic", CRITIC)
    for key in ("rounds", "scout_rounds"):
        for n, one in enumerate(state.get(key, ())):
            _fields(one, ROUND, f"state.{key}[{n}]")
    for n, one in enumerate(state.get("sets", {}).values()):
        _fields(one, SET, f"state.sets[{n}]")
        run = one.get("at_base")
        if run is None:
            if not one["left_out"]:     # a set the loop runs again needs its run at the base to compare with
                raise RecordError(f"state.sets[{n}].at_base", "is missing from a set that was not left out")
            continue
        _fields(run, PROBE_RUN, f"state.sets[{n}].at_base")
        if set(run) - {*PROBE_RUN[0], *PROBE_RUN[1]}:
            raise RecordError(f"state.sets[{n}].at_base", "holds a field a probe run does not have")
        _mapping(run["results"], str, f"state.sets[{n}].at_base.results")
        _mapping(run["texts"], str, f"state.sets[{n}].at_base.texts")
        _mapping(run.get("kinds", {}), str, f"state.sets[{n}].at_base.kinds")
        _mapping(run.get("assertions", {}), bool, f"state.sets[{n}].at_base.assertions")
    _mapping(state.get("ran", {}), int, "state.ran")
    _mapping(state.get("reviewer_notes", {}), list, "state.reviewer_notes")


def _unique(pairs: list[tuple[str, Any]]) -> dict:
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("a JSON key is given twice")
    return found


def decode_record(body: bytes | str) -> Any:
    """A record's JSON, refusing a key given twice (``json`` would keep the last, so two readers could disagree) and a
    record past the decoder's limits."""
    return decode(body, object_pairs_hook=_unique)


def read_state(body: bytes | str) -> StateRecord:
    """The run's state from its checked bytes; :class:`RecordError` (a ``ValueError``) unless it is in its shape."""
    try:
        value = decode_record(body)
    except (ValueError, RecursionError, MemoryError):
        raise RecordError("state", "does not decode as JSON within G6's limits") from None
    check_state(value, legacy=True)
    return StateRecord(value)


def unreadable(why: str, unknown_source: Mapping) -> StateRecord:
    """The stand-in for a run whose record could not be read: settled, with no clean review and nothing of its own."""
    record = StateRecord({"done": True, "code": NO_CLEAN_REVIEW, "ending": "untested",
                          "stop": UNREADABLE_STATE.format(why=why), "consent_sources": [dict(unknown_source)]})
    record.readable, record.problem = False, why
    return record


def readable(state: Mapping) -> bool:
    """Whether state is usable: neither unreadable retained bytes nor a refused binding."""
    return not state.get("binding_refused") and getattr(state, "readable", True)


def encode_state(state: Mapping) -> bytes:
    """The bytes the loop keeps for ``state``, after checking its shape: it never writes what it could not read back, nor
    a stand-in for a record it could not read."""
    if not readable(state):
        raise RecordError("state", "is the stand-in for an unreadable record, which is never written back")
    check_state(state)
    return json.dumps(dict(state)).encode("utf-8")


def requests_sent(state: Mapping) -> int | None:
    """The count the run kept of requests that went out before a review of it was refused (the loop keeps one only then,
    and only above zero); None where it kept none or it is not a count."""
    value = state.get(SENT)
    return value if type(value) is int and value >= 0 else None


def read_task(body: bytes | str, *, exact: bool) -> dict:
    """A session's task binding from its checked bytes: strings for its repository, task and base, and, where not
    ``exact``, a run number. ``exact``: only those three fields (the review loop's own binding)."""
    try:
        value = decode_record(body)
    except (ValueError, RecursionError, MemoryError):
        raise RecordError("task", "does not decode as JSON within G6's limits") from None
    _fields(value, TASK, "task")
    if exact and set(value) != set(TASK[0]):
        raise RecordError("task", "names fields other than repo, task and base")
    if value.get("run", 0) < 0:
        raise RecordError("task.run", "is negative")
    return value


__all__ = ["NO_CLEAN_REVIEW", "RecordError", "SENT", "StateRecord", "UNREADABLE_STATE", "check_state", "decode_record",
           "encode_state", "read_state", "read_task", "readable", "requests_sent", "unreadable"]
