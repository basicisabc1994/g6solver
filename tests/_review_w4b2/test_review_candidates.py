"""Review 2 candidates and controls. Sandbox-limited; no defect is certified here.

The committed memory seams replace IO only. Dispatch, entry scopes, memo decoding,
destination classification and typed event construction remain production code.
"""
from contextlib import contextmanager
import json

import pytest

from g6.harness import completion_hook as hook, completion_loop as loop, session_frame as sf
from tests.harness.test_hook_frame import wired, typed, memory_writer  # noqa: F401
from tests.harness.test_pretool_observer import (  # noqa: F401
    counted_inventory, tool_inventory_store,
)


@pytest.mark.parametrize("failure,status", [(RuntimeError, "error"), (TimeoutError, "timeout")])
def test_rearming_failure_has_its_prompt_entry_pair(wired, monkeypatch, failure, status):
    """Candidate: rearming dispatch currently precedes the new prompt scope."""
    frame, events, _, _, event = wired
    (frame.repo / "task.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(loop, "_load", lambda *args, **_: {"done": True})

    def rearm(*args):
        raise failure("synthetic rearm failure")

    monkeypatch.setattr(hook, "_again", rearm)
    with pytest.raises(failure, match="synthetic rearm failure"):
        hook.on_prompt(event)
    starts, finishes = typed(events, "entry_started"), typed(events, "entry_finished")
    assert [e.data["entry"] for e in starts] == ["prompt"]
    assert len(finishes) == 1
    assert finishes[0].data["start_event"] == starts[0].event_id
    assert finishes[0].data["status"] == status


def test_control_successful_rearming_has_one_pair(wired, monkeypatch):
    frame, events, _, _, event = wired
    (frame.repo / "task.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(loop, "_load", lambda *args, **_: {"done": True})
    monkeypatch.setattr(hook, "_again", lambda *args: True)
    assert hook.on_prompt(event) == {}
    starts, finishes = typed(events, "entry_started"), typed(events, "entry_finished")
    assert [e.data["entry"] for e in starts] == ["prompt"]
    assert len(finishes) == 1
    assert finishes[0].data["start_event"] == starts[0].event_id


@pytest.mark.parametrize("tamper", [False, True], ids=["control_original", "candidate_changed_policy"])
def test_reconstructed_memo_cannot_reduce_protected_scope(counted_inventory, monkeypatch, tamper):
    """Candidate: the memo binds identity fields, but not its policy payload."""
    frame, events, event, calls, inventory, saved = counted_inventory
    assert frame.tool_inventory() == inventory
    path = frame._tool_inventory_path()
    if tamper:
        body = json.loads(saved[path])
        # A structurally valid memo with its original identity binding unchanged.
        body.update(patterns=["unrelated/*"], bound=["g6/anchor.py"], paths=["g6/anchor.py"])
        saved[path] = json.dumps(body).encode("utf-8")
    again = sf.Frame(frame.boundary, frame.repo, frame.task,
                     protection_root=frame.protection_root, attachments=())
    monkeypatch.setattr(sf, "bind", lambda *args, **kwargs: again)
    payload = dict(event, tool_name="Edit", tool_use_id="native-id", tool_input={
        "file_path": str(frame.protection_root / "g6/pinned.py"), "old_string": "old", "new_string": "new"})
    assert hook.on_pretool(payload) == {}
    # LEAD NOTE 2026-12-02 (ruling W4R2-2): a memo whose payload no longer matches its digest is discarded and the
    # protected set is composed afresh, so the tampered case composes once more; the original memo is reused.
    assert calls == (["compose", "compose"] if tamper else ["compose"])
    observed = typed(events, "protected_tool")
    assert not observed or observed[-1].data["decision"] != "allow", (
        "A mutable memo downgraded a protected target to allow")
    if not tamper:
        assert observed
        assert observed[-1].data["decision"] == "deny_protected"


def test_control_reentrant_prompts_have_distinct_nested_pairs(wired, monkeypatch):
    frame, events, _, _, event = wired
    depth = 0

    def prepare(*args):
        nonlocal depth
        if depth == 0:
            depth += 1
            assert hook.on_prompt(event) == {}
        assert sf.current() is frame
        return ""

    monkeypatch.setattr(loop, "prepare", prepare)
    assert hook.on_prompt(event) == {}
    starts, finishes = typed(events, "entry_started"), typed(events, "entry_finished")
    assert len(starts) == len(finishes) == 2
    assert len({e.data["invocation_id"] for e in starts}) == 2
    assert [e.data["start_event"] for e in finishes] == [e.event_id for e in reversed(starts)]
    assert sf.current() is None


def test_control_half_entered_frame_preserves_dispatch(wired, monkeypatch):
    frame, events, _, _, event = wired
    original = frame.entry

    @contextmanager
    def broken_entry(*args, **kwargs):
        with original(*args, **kwargs):
            raise OSError("synthetic partial entry failure")
            yield  # pragma: no cover - retain a contextmanager generator

    monkeypatch.setattr(frame, "entry", broken_entry)
    dispatched = []
    monkeypatch.setattr(loop, "prepare", lambda *args: dispatched.append(True) or "unchanged")
    assert hook.on_prompt(event) == {"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit", "additionalContext": "unchanged"}}
    assert dispatched == [True]
    starts, finishes = typed(events, "entry_started"), typed(events, "entry_finished")
    assert len(starts) == len(finishes) == 1
    assert finishes[0].data["status"] == "error"
    assert sf.current() is None
