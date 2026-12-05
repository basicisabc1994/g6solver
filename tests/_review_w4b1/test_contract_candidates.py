"""Review candidates only: runtime confirmation was blocked by pytest temp ACLs.

These assertions express the requested contracts. No production code is changed.
"""
import builtins
import threading

import pytest

from g6.harness import completion_hook as hook, completion_loop as loop, session_frame as sf
from g6.harness.protected_inventory import ProtectedInventory
from g6.self_training.merge_gate import ProtectedSet
from tests.harness.test_hook_frame import wired, typed, memory_writer  # noqa: F401


def test_control_prompt_stop_has_both_snapshots(wired):
    _, events, _, _, event = wired
    assert hook.on_prompt(event) == {}
    assert hook.on_stop(event) == {"systemMessage": "REPORT"}
    assert [e.data["moment"] for e in typed(events, "protected_snapshot")] == ["before", "after"]


def test_first_stop_without_prompt_has_session_and_snapshots(wired):
    # LEAD NOTE 2026-12-02 (ruling W4R1-6; W4.md:28, W5.md:27,28,49): W4 records an after snapshot of EVERY session,
    # so a Stop with no bound prompt still records one; no "before" is invented at Stop (it would be taken after the
    # work), and no session_open is written (W5 opens a session only when a prompt is accepted; unbound calls have
    # attribution missing). The missing baseline is named, never filled.
    _, events, _, _, event = wired
    assert hook.on_stop(event) == {"systemMessage": "REPORT"}
    kinds = [e.kind for e in events]
    assert "session_open" not in kinds, kinds
    snapshots = typed(events, "protected_snapshot")
    assert [e.data["moment"] for e in snapshots] == ["after"], kinds
    assert "previous_event" not in snapshots[0].data


def test_blank_prompt_is_still_observed(wired):
    _, events, _, _, event = wired
    assert hook.on_prompt({**event, "prompt": "  "}) == {}
    assert len(typed(events, "hook_observed")) == 1


def test_monitor_off_preserves_general_tool_hook_observation(wired, monkeypatch):
    _, events, _, _, event = wired
    monkeypatch.setenv("G6_PROTECTED_MONITOR", "off")
    assert hook.on_pretool(dict(event, tool_name="Bash", tool_input={"command": "true"})) == {}
    assert [e.data["event"] for e in typed(events, "hook_observed")] == ["pre_tool"]
    assert not typed(events, "protected_tool")


def test_prompt_dispatch_has_its_own_entry_pair(wired, monkeypatch):
    _, events, _, _, event = wired
    seen = []
    def prepare(*args):
        seen.extend(e.data["entry"] for e in typed(events, "entry_started"))
        return ""
    monkeypatch.setattr(loop, "prepare", prepare)
    assert hook.on_prompt(event) == {}
    assert seen == ["prompt"]
    assert len(typed(events, "entry_finished")) == 1


@pytest.mark.parametrize("stage", ["pre", "post"])
def test_tool_hook_has_its_own_entry_pair(wired, monkeypatch, stage):
    frame, events, _, _, event = wired
    inventory = ProtectedInventory(frame.repo, ProtectedSet(("g6/*",), ("g6/pinned.py",), complete=True),
                                   (), "outside", ("g6/pinned.py",), "complete")
    monkeypatch.setattr(frame, "tool_inventory", lambda: inventory)
    payload = dict(event, tool_name="Write", tool_input={"file_path": "task.py", "content": "new"},
                   tool_use_id="native-id")
    result = hook.on_pretool(payload) if stage == "pre" else hook.on_tool(payload)
    assert result == {}
    assert len(typed(events, "protected_tool")) == 1
    assert [e.data["entry"] for e in typed(events, "entry_started")] == [stage + "_tool"]
    assert len(typed(events, "entry_finished")) == 1


def fail_frame_import(monkeypatch):
    original = builtins.__import__
    def importing(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "g6.harness" and "session_frame" in (fromlist or ()):
            raise ImportError("synthetic unavailable observer")
        return original(name, globals, locals, fromlist, level)
    monkeypatch.setattr(builtins, "__import__", importing)


def test_control_stop_survives_frame_import_failure(wired, monkeypatch):
    _, _, _, _, event = wired
    fail_frame_import(monkeypatch)
    assert hook.on_stop(event) == {"systemMessage": "REPORT"}


def test_prompt_survives_frame_import_failure(wired, monkeypatch):
    _, _, _, _, event = wired
    fail_frame_import(monkeypatch)
    assert hook.on_prompt(event) == {}


def test_mcp_entry_survives_frame_import_failure(wired, monkeypatch):
    from g6.mcp import workflow
    frame, _, _, _, _ = wired
    fail_frame_import(monkeypatch)
    dispatched = []
    with workflow._frame_entry(str(frame.repo), frame.task, "tool_review_patch", {}):
        dispatched.append("review")
    assert dispatched == ["review"]


def test_repair_checkpoint_updates_state_binding(wired, monkeypatch):
    _, events, _, _, event = wired
    hook.on_prompt(event)
    checkpoint = "d" * 64
    monkeypatch.setattr(loop, "_patch_now", lambda *args: checkpoint)
    monkeypatch.setattr(loop, "advance", lambda *args, **kwargs: loop.Step(loop.CONTINUE, "repair"))
    assert hook.on_stop(event) == {"decision": "block", "reason": "repair"}
    assert typed(events, "state_bound")[-1].data["checkpoint_sha256"] == checkpoint


def test_control_record_off_preserves_replies(wired, monkeypatch):
    _, events, _, calls, event = wired
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    assert hook.on_prompt(event) == {}
    assert hook.on_stop(event) == {"systemMessage": "REPORT"}
    assert calls == [None] and not events


def test_pretool_does_not_wait_for_observer_record_lock(wired, monkeypatch):
    # LEAD NOTE 2026-12-02 (W4b review 1 candidate REJECTED): W5.md:39 reserves the session sequence durably BEFORE an
    # event is appended, so the observer records synchronously; the record lock is bounded (RecordLockFailed on
    # timeout). The check kept: the tool call goes ahead with an unchanged reply once the observer returns.
    frame, _, _, _, event = wired
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    replies = []
    def waiting_hook(*args):
        entered.set()
        release.wait(2)
    monkeypatch.setattr(frame, "hook", waiting_hook)
    def call():
        try:
            replies.append(hook.on_pretool(dict(event, tool_name="Bash", tool_input={"command": "true"})))
        finally:
            finished.set()
    worker = threading.Thread(target=call)
    worker.start()
    try:
        assert entered.wait(1), "control: observer reached the simulated contended record"
    finally:
        release.set()
        worker.join(3)
    assert finished.is_set() and replies == [{}]
