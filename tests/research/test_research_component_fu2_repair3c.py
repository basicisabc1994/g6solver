# SPDX-License-Identifier: Apache-2.0
"""Repair 3 completion: close retries retain the first failure at the winning rank."""
from __future__ import annotations

import json
import os

import pytest


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_first_exception_in_winning_rank_keeps_identity
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("first_type,second_type", [
    (KeyboardInterrupt, OSError),
    (OSError, KeyboardInterrupt),
    (OSError, OSError),
], ids=["abort-then-error", "error-then-abort", "first-of-two-errors"])
def test_close_failure_precedence(monkeypatch, tmp_path, first_type, second_type):
    from g6.core import llm, registry
    from g6.mcp import catalogue, invoke_reply
    from g6.research import component

    home = tmp_path / "home"
    monkeypatch.setenv("G6_HOME", str(home))
    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    first, second = first_type("first close"), second_type("second close")
    fdopen = os.fdopen
    owner_init = component._OwnedStream.__init__
    run = component._RUN["echa_verify_ledger"]
    files, owners, exits, closes, failures = [], [], [], [], []
    notes_before_retry = []
    armed = True

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def __enter__(self):
            return self

        def write(self, text):
            return self.raw.write(text)

        def __exit__(self, *exc):
            exits.append(exc)
            return self.raw.__exit__(*exc)

        def close(self):
            closes.append(armed)
            if armed:
                if len(closes) == 2:
                    notes_before_retry.extend(getattr(first, "__notes__", []))
                raise first if len(closes) == 1 else second
            return self.raw.close()

    def opened(*args, **kwargs):
        raw = fdopen(*args, **kwargs)
        files.append(raw)
        return Stream(raw)

    def initialise(self, stream):
        owner_init(self, stream)
        owners.append(self)

    def checked(data):
        try:
            return run(data)
        except BaseException as failure:
            failures.append(failure)
            raise

    escaped = reply = None
    example = invoke_reply("research", "echa_example", "{}")["result"]["ledger_jsonl"]
    with monkeypatch.context() as fault:
        fault.setattr(os, "fdopen", opened)
        fault.setattr(component._OwnedStream, "__init__", initialise)
        fault.setitem(component._RUN, "echa_verify_ledger", checked)
        try:
            reply = invoke_reply("research", "echa_verify_ledger", json.dumps({"ledger_jsonl": example}))
        except BaseException as failure:
            escaped = failure

    states = [(owner._state, owner._stream._closed) for owner in owners]
    unlocked = [not owner._lock.locked() for owner in owners]
    leftovers = list(home.rglob("*.jsonl"))
    armed = False
    second_close = None
    try:
        for owner in owners:
            owner._stream.__exit__(None, None, None)
            owner.__exit__(None, None, None)
    except BaseException as failure:
        second_close = failure
    finally:
        for raw in files:
            raw.close()
        for path in leftovers:
            path.unlink()

    assert len(owners) == 1 and len(exits) == 1 and closes[:2] == [True, True]
    assert states == [("closing", False)], "a failed physical close marked the stream closed"
    assert unlocked == [True] and not leftovers
    winner = first if first_type is KeyboardInterrupt else second if second_type is KeyboardInterrupt else None
    if winner is not None:
        assert escaped is winner, "close recovery replaced the winning abort"
        assert failures[0] is winner
        loser = second if winner is first else first
        notes = getattr(winner, "__notes__", [])
        assert any(note.startswith(component.CLEANUP_FAILED + ":") and type(loser).__name__ in note
                   for note in notes), "the displaced close failure needs a coded note on the winner"
        assert getattr(winner, "_g6_research_cleanup_failed", False)
    else:
        assert escaped is None and isinstance(failures[0], component.PathRefused)
        assert failures[0].__context__ is first, "the first ordinary close failure must win"
        coded_notes = [note for note in getattr(first, "__notes__", [])
                       if note.startswith(component.CLEANUP_FAILED + ":") and "OSError" in note]
        prior_notes = [note for note in notes_before_retry
                       if note.startswith(component.CLEANUP_FAILED + ":") and "OSError" in note]
        assert len(coded_notes) > len(prior_notes), "the second error must add a coded note on the first"
        for part in (reply, reply["result"]):
            assert part["warning_card"]["code"] == component.INPUT_INVALID
            assert part["warning_card"]["cleanup_warning"]["code"] == component.CLEANUP_FAILED
    assert second_close is None
    assert [(owner._state, owner._stream._closed) for owner in owners] == [("closed", True)]
    assert len(exits) == 1 and all(raw.closed for raw in files)
