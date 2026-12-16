# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Offline hook observations: real frame and typed writer, dispatch replaced at its seam."""
from contextlib import nullcontext
import asyncio
import builtins
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import completion_defaults, completion_hook as hook, completion_loop as loop, session_frame as sf
from g6.harness.protected_inventory import ManifestEntry, ProtectedManifest
from g6.harness.workflow_boundary import EventBoundary
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401

H = "a" * 64


def test_unbound_mcp_lookup_is_nonfatal_with_record_off(monkeypatch):
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    assert sf.bound(Path("unbound"), "task") is None


@pytest.fixture
def wired(memory_writer, monkeypatch, tmp_path):
    from g6.harness.workflow import session_store

    held, events, state, _ = memory_writer
    monkeypatch.setattr(session_store, "bind_current_task", lambda held, sid, task: state.update(current_task=task))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setenv("G6_WORKFLOW_VIEW", "off")
    monkeypatch.setattr(sf.Frame, "_restore", lambda self: None)
    monkeypatch.setattr(sf.Frame, "_persist", lambda self: None)
    monkeypatch.setattr(sf.Frame, "_save_inventory", lambda *args: None)
    frame = sf.Frame(EventBoundary(held, H, "c" * 32, "b" * 64, "repair"), tmp_path, "task",
                     client="claude_code", attachments=())
    manifests = [ProtectedManifest(H, (ManifestEntry("g6/pinned.py", 33188, 1, H),), "complete", ())]
    monkeypatch.setattr(frame, "_scan", lambda: manifests[-1])
    monkeypatch.setattr(sf, "bind", lambda *args, **kwargs: frame)
    monkeypatch.setattr(hook, "folder", lambda session: tmp_path)
    monkeypatch.setattr(hook, "_one_prompt", lambda session: nullcontext())
    asked = dict(repo=str(tmp_path), task="task", base="base")
    monkeypatch.setattr(hook, "_here", lambda cwd: (tmp_path, "base"))
    monkeypatch.setattr(hook, "_record", lambda *args: asked)
    monkeypatch.setattr(hook, "_task", lambda *args: asked)
    monkeypatch.setattr(hook, "_hint", lambda *args: "")
    # The one-time review-sharing notice (completion_defaults.prompt_notice, bc07b0fe) is a hint like the one above. It
    # is silent where G6_DISABLE_LLM is set, which CI does not set: stand it in so the reply is the frame's alone.
    monkeypatch.setattr(completion_defaults, "prompt_notice", lambda *args: "")
    monkeypatch.setattr(loop, "prepare", lambda *args: "")
    monkeypatch.setattr(loop, "_patch_now", lambda *args: H)
    calls = []

    def dispatch(*args, **kwargs):
        calls.append(sf.current())
        return loop.Step(loop.STOP, "REPORT")

    monkeypatch.setattr(loop, "advance", dispatch)
    # Exercise a new instruction: lim-stop deliberately skips joins for an exact retry.
    return frame, events, manifests, calls, dict(session_id="host-session", cwd=str(tmp_path), prompt="next instruction")


def typed(events, kind):
    return [e for e in events if e.kind == kind]


def test_prompt_then_stop_records_order_and_binds_dispatch(wired):
    frame, events, _, calls, event = wired
    assert hook.on_prompt(event) == {}
    assert hook.on_stop({**event, "stop_hook_active": True}) == {"systemMessage": "REPORT"}
    kinds = [e.kind for e in events]
    required = ["hook_observed", "session_open", "state_bound", "protected_snapshot",
                "hook_observed", "entry_started", "entry_finished", "protected_snapshot"]
    cursor = iter(kinds)
    assert all(any(k == want for k in cursor) for want in required), kinds
    assert len(typed(events, "session_open")) == 1
    assert len(typed(events, "hook_observed")) == 2
    assert typed(events, "hook_observed")[-1].data["stop_hook_active"] is True
    assert [e.data["moment"] for e in typed(events, "protected_snapshot")] == ["before", "after"]
    assert calls == [frame] and sf.current() is None
    assert [e.data["seq"] for e in events] == list(range(len(events)))


def test_breach_holds_learning_without_changing_review(wired):
    frame, events, manifests, _, event = wired
    hook.on_prompt(event)
    manifests.append(ProtectedManifest(H, (), "complete", ()))
    assert hook.on_stop(event) == {"systemMessage": "REPORT"}
    assert len(typed(events, "protected_breach")) == 1
    assert frame.learning_allowed() is False


def test_stop_continuation_keeps_turn_open_and_records_each_new_checkpoint(wired, monkeypatch):
    frame, events, _, _, event = wired
    from g6.workforce import repo_tests

    monkeypatch.setattr(repo_tests, "change", lambda *args: SimpleNamespace(files=("task.py",)))
    hook.on_prompt(event)
    monkeypatch.setattr(loop, "_patch_now", lambda *args: "d" * 64)
    monkeypatch.setattr(loop, "advance", lambda *args, **kwargs: loop.Step(loop.CONTINUE, "repair"))
    assert hook.on_stop(event) == {"decision": "block", "reason": "repair"}
    assert len(typed(events, "edit_observed")) == 1
    assert not typed(events, "turn_close")
    monkeypatch.setattr(loop, "_patch_now", lambda *args: "e" * 64)
    monkeypatch.setattr(loop, "advance", lambda *args, **kwargs: loop.Step(loop.STOP, "REPORT"))
    assert hook.on_stop(event) == {"systemMessage": "REPORT"}
    assert len(typed(events, "edit_observed")) == 2
    assert typed(events, "edit_observed")[-1].data["before_sha256"] == "d" * 64
    assert len(typed(events, "turn_close")) == 1
    assert frame.learning_allowed() is True


@pytest.mark.parametrize("failure", ["bind", "hook", "open", "bind_state", "snapshot", "entry"])
def test_observer_failure_preserves_output(wired, monkeypatch, failure):
    frame, _, _, _, event = wired

    def broken(*args, **kwargs):
        raise OSError("synthetic record damage or unwritable folder")

    monkeypatch.setattr(sf if failure == "bind" else frame, failure, broken)
    assert hook.on_prompt(event) == {}
    assert hook.on_stop(event) == {"systemMessage": "REPORT"}


def test_record_off_leaves_dispatch_and_output_unchanged(wired, monkeypatch):
    _, events, _, calls, event = wired
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    assert hook.on_prompt(event) == {}
    assert hook.on_stop(event) == {"systemMessage": "REPORT"}
    assert calls == [None] and events == []


def test_interrupted_stop_finishes_cancelled_without_complete_end(wired, monkeypatch):
    _, events, _, _, event = wired
    hook.on_prompt(event)

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(loop, "advance", interrupted)
    with pytest.raises(KeyboardInterrupt):
        hook.on_stop(event)
    assert typed(events, "entry_finished")[-1].data["status"] == "cancelled"
    assert not any(e.data.get("inventories_complete") or e.data.get("meter_complete") for e in events)
    assert typed(events, "protected_snapshot")[-1].data["moment"] == "after"


def test_outside_repository_never_binds(wired, monkeypatch):
    _, events, _, _, event = wired
    monkeypatch.setattr(hook, "_here", lambda cwd: None)
    monkeypatch.setattr(hook, "_record", lambda *args: None)
    assert hook.on_prompt(event) == {}
    assert events == []


def test_mcp_matching_is_explicit_and_ambiguous_session_is_missing(memory_writer, monkeypatch, tmp_path):
    held, events, _, _ = memory_writer
    monkeypatch.setattr(sf.adapters, "identities", lambda *args: (H, H))
    monkeypatch.setattr(sf.record, "ProjectRecord", lambda *args: held)
    held.events = lambda **kwargs: tuple(events)
    monkeypatch.setattr(sf.Frame, "_restore", lambda self: None)
    assert sf.bound(tmp_path, "task") is None
    frame = sf.Frame(EventBoundary(held, H, "c" * 32, "b" * 64, "repair"), tmp_path, "task", attachments=())
    frame.open()
    frame.bind_state(H, digest("base"), H, "new")
    monkeypatch.setattr(sf.typed_writer, "load_session", lambda *args: dict(current_task=H, closed=False, next_seq=999))
    found = sf.bound(tmp_path, "task")
    assert found is not None and found.session_id == frame.session_id
    events.append(SimpleNamespace(kind="state_bound", run="d" * 32,
                                  data=dict(w_version=1, session_id="d" * 64, seq=0, phase="repair")))
    assert sf.bound(tmp_path, "task") is None


def test_mcp_entry_is_before_dispatch_and_poll_stays_poll(wired, monkeypatch):
    from g6.mcp import workflow
    frame, events, _, _, _ = wired
    monkeypatch.setattr(sf.adapters, "identities", lambda *args: (H, H))
    monkeypatch.setattr(sf, "bound", lambda *args: frame)
    with workflow._frame_entry(str(frame.repo), frame.task, "job_poll", {"job_id": "opaque"}):
        assert typed(events, "entry_started")[-1].data["entry"] == "job_poll"
        assert sf.current() is frame
    assert len(typed(events, "entry_finished")) == 1
    assert typed(events, "review_invoked") == []


def assert_entry_pair(events, entry, status="completed"):
    starts, finishes = typed(events, "entry_started"), typed(events, "entry_finished")
    assert [e.data["entry"] for e in starts] == [entry]
    assert len(finishes) == 1
    assert finishes[0].data["start_event"] == starts[0].event_id
    assert finishes[0].data["status"] == status
    assert finishes[0].data["invocation_id"] == starts[0].data["invocation_id"]
    assert starts[0].data["seq"] < finishes[0].data["seq"]


@pytest.mark.parametrize("operation", ["rearm", "retain", "record"])
@pytest.mark.parametrize("failure,status", [(None, "completed"), (RuntimeError, "error"),
                                           (TimeoutError, "timeout")])
def test_prompt_entry_surrounds_task_writes(wired, monkeypatch, operation, failure, status):
    """W4R2-1: task writes and rearming belong to the prompt's single entry."""
    frame, events, _, _, event = wired
    if operation != "record":
        (frame.repo / "task.json").write_text("{}", encoding="utf-8")
        monkeypatch.setattr(loop, "_load", lambda *args, **_: {"done": True} if operation == "rearm" else {})
    calls = []

    def dispatch(*args, **kwargs):
        calls.append(operation)
        assert [e.data["event"] for e in typed(events, "hook_observed")] == ["prompt"]
        assert [e.data["entry"] for e in typed(events, "entry_started")] == ["prompt"]
        assert not typed(events, "entry_finished")
        if failure:
            raise failure("synthetic task write failure")
        return dict(repo=str(frame.repo), task="task", base="base") if operation == "record" else True

    if operation == "rearm":
        monkeypatch.setattr(hook, "_again", dispatch)
    elif operation == "retain":
        retained = hook.cloud.write_retained

        def task_write(path, body):
            # The join also retains its input receipt; intercept the task write.
            if path.name == "task.json":
                return dispatch(path, body)
            return retained(path, body)

        monkeypatch.setattr(hook.cloud, "write_retained", task_write)
    else:
        monkeypatch.setattr(hook, "_record", dispatch)
    if failure:
        with pytest.raises(failure, match="synthetic task write failure"):
            hook.on_prompt(event)
    else:
        assert hook.on_prompt(event) == {}
    assert calls == [operation]
    assert_entry_pair(events, "prompt", status)
    assert sf.current() is None


def test_prompt_entry_surrounds_prepare_and_preserves_context(wired, monkeypatch):
    """Moving the prompt start after prepare, or dropping its finally, must fail."""
    frame, events, _, _, event = wired

    def dispatch(*args):
        assert [e.data["entry"] for e in typed(events, "entry_started")] == ["prompt"]
        assert not typed(events, "entry_finished")
        assert sf.current() is frame
        return "scout context"

    monkeypatch.setattr(loop, "prepare", dispatch)
    assert hook.on_prompt(event) == {"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit", "additionalContext": "scout context"}}
    assert_entry_pair(events, "prompt")
    assert sf.current() is None


@pytest.mark.parametrize("failure,status", [(RuntimeError, "error"), (TimeoutError, "timeout"),
                                           (KeyboardInterrupt, "cancelled")])
def test_prompt_entry_finishes_with_dispatch_status(wired, monkeypatch, failure, status):
    """Swallowing a dispatch failure or finishing it as completed must fail."""
    _, events, _, _, event = wired

    def dispatch(*args):
        raise failure("synthetic dispatch failure")

    monkeypatch.setattr(loop, "prepare", dispatch)
    with pytest.raises(failure):
        hook.on_prompt(event)
    assert_entry_pair(events, "prompt", status)
    assert sf.current() is None


@pytest.mark.parametrize("rearmed", [False, True])
def test_existing_prompt_has_exactly_one_entry(wired, monkeypatch, rearmed):
    """An early return for an existing or rearmed task must still finish its entry."""
    frame, events, _, _, event = wired
    (frame.repo / "task.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(loop, "_load", lambda *args, **_: {"done": rearmed})
    monkeypatch.setattr(hook, "_again", lambda *args: True)
    assert hook.on_prompt(event) == {}
    assert_entry_pair(events, "prompt")


def test_rearmed_prompt_observer_binding_failure_preserves_reply(wired, monkeypatch):
    """The optional reread after rearming must not become a required dispatch read."""
    frame, events, _, _, event = wired
    (frame.repo / "task.json").write_text("{}", encoding="utf-8")
    first = hook._task(frame.repo)
    # Join recovery and dispatch read first; both optional observer reads fail.
    reads = iter((first, first, None, None))

    def task(*args):
        value = next(reads)
        if value is None:
            raise OSError("synthetic unavailable observer binding")
        return value

    monkeypatch.setattr(hook, "_task", task)
    monkeypatch.setattr(loop, "_load", lambda *args, **_: {"done": True})
    monkeypatch.setattr(hook, "_again", lambda *args: True)
    monkeypatch.setattr(hook, "_hint", lambda *args: "existing hint")
    assert hook.on_prompt(event) == {"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit", "additionalContext": "existing hint"}}
    assert not events


def test_rearmed_prompt_observer_failure_closes_started_entry(wired, monkeypatch):
    """A failed accepted-task reread must leave an already-started pair complete."""
    frame, events, _, _, event = wired
    (frame.repo / "task.json").write_text("{}", encoding="utf-8")
    first = hook._task(frame.repo)
    # Join recovery precedes dispatch, entry observation and the accepted-task reread.
    reads = iter((first, first, first, None))

    def task(*args):
        value = next(reads)
        if value is None:
            raise OSError("synthetic unavailable observer binding")
        return value

    monkeypatch.setattr(hook, "_task", task)
    monkeypatch.setattr(loop, "_load", lambda *args, **_: {"done": True})
    dispatched = []
    monkeypatch.setattr(hook, "_again", lambda *args: dispatched.append(True) or True)
    monkeypatch.setattr(hook, "_hint", lambda *args: "existing hint")
    assert hook.on_prompt(event) == {"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit", "additionalContext": "existing hint"}}
    assert dispatched == [True]
    assert [e.data["event"] for e in typed(events, "hook_observed")] == ["prompt"]
    assert_entry_pair(events, "prompt")
    assert not typed(events, "session_open")
    assert not typed(events, "protected_snapshot")
    assert sf.current() is None


@pytest.mark.parametrize("prompt", ["", " \t\n "])
def test_blank_prompt_observes_entry_without_opening_session(wired, monkeypatch, prompt):
    """Returning before observing blank prompts, or opening a session for them, must fail."""
    _, events, _, _, event = wired

    def unexpected(*args):
        pytest.fail("a blank prompt must not prepare or record a task")

    monkeypatch.setattr(loop, "prepare", unexpected)
    monkeypatch.setattr(hook, "_record", unexpected)
    assert hook.on_prompt({**event, "prompt": prompt}) == {}
    assert [e.data["event"] for e in typed(events, "hook_observed")] == ["prompt"]
    assert_entry_pair(events, "prompt")
    assert not typed(events, "session_open")
    assert not typed(events, "protected_snapshot")


@pytest.mark.parametrize("stage,entry", [("pre", "pre_tool"), ("post", "post_tool")])
def test_tool_entry_surrounds_observation(wired, monkeypatch, stage, entry):
    """Omitting either tool pair or starting it after classification must fail."""
    from g6.harness.protected_inventory import ProtectedInventory
    from g6.self_training.merge_gate import ProtectedSet

    frame, events, _, _, event = wired
    inventory = ProtectedInventory(frame.repo, ProtectedSet(("g6/*",), ("g6/pinned.py",), complete=True),
                                   (), "outside", ("g6/pinned.py",), "complete")

    def scan():
        assert [e.data["entry"] for e in typed(events, "entry_started")] == [entry]
        assert not typed(events, "entry_finished")
        assert sf.current() is frame
        return inventory

    monkeypatch.setattr(frame, "tool_inventory", scan)
    payload = dict(event, tool_name="Write", tool_input={"file_path": "task.py", "content": "new"},
                   tool_use_id="native-id")
    assert (hook.on_pretool(payload) if stage == "pre" else hook.on_tool(payload)) == {}
    assert len(typed(events, "protected_tool")) == 1
    assert typed(events, "protected_tool")[0].data["decision"] == "allow"
    assert_entry_pair(events, entry)
    assert sf.current() is None


def test_post_tool_entry_surrounds_existing_repair_advice(wired, monkeypatch):
    """Ending the post-tool entry before its existing advice dispatch must fail."""
    _, events, _, _, event = wired
    monkeypatch.setattr(hook, "tool_matcher", lambda: "synthetic_tool")

    def advice(name, repair):
        assert [e.data["entry"] for e in typed(events, "entry_started")] == ["post_tool"]
        assert not typed(events, "entry_finished")
        return "existing repair advice"

    monkeypatch.setattr(hook, "repair_line", advice)
    assert hook.on_tool(dict(event, tool_name="synthetic_tool", tool_response={
        "repair": {"code": "G6_E_INPUT_VALIDATION", "by": "agent"}})) == {
            "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "existing repair advice"}}
    assert_entry_pair(events, "post_tool")


@pytest.mark.parametrize("stage,entry", [("pre", "pre_tool"), ("post", "post_tool")])
def test_interrupted_tool_entry_finishes_cancelled(wired, monkeypatch, stage, entry):
    """Losing a tool entry's finally during cancellation must fail."""
    frame, events, _, _, event = wired

    def interrupted():
        raise KeyboardInterrupt

    monkeypatch.setattr(frame, "tool_inventory", interrupted)
    payload = dict(event, tool_name="Write", tool_input={"file_path": "task.py", "content": "new"})
    with pytest.raises(KeyboardInterrupt):
        (hook.on_pretool if stage == "pre" else hook.on_tool)(payload)
    assert_entry_pair(events, entry, "cancelled")
    assert sf.current() is None


@pytest.mark.parametrize("entry", ["prompt", "pre_tool", "post_tool"])
def test_monitor_off_preserves_hook_pairs_only(wired, monkeypatch, entry):
    """Treating the protected-monitor switch as a general-record switch must fail."""
    _, events, _, _, event = wired
    monkeypatch.setenv("G6_PROTECTED_MONITOR", "off")
    call = {"prompt": hook.on_prompt, "pre_tool": hook.on_pretool, "post_tool": hook.on_tool}[entry]
    assert call(dict(event, tool_name="Bash", tool_input={"command": "true"})) == {}
    assert [e.data["event"] for e in typed(events, "hook_observed")] == [entry]
    assert_entry_pair(events, entry)
    assert not any(e.kind in ("protected_tool", "protected_snapshot", "protected_breach") for e in events)


@pytest.mark.parametrize("entry", ["prompt", "pre_tool", "post_tool"])
def test_record_off_disables_hook_pairs(wired, monkeypatch, entry):
    """The record-off control must still disable general observation."""
    _, events, _, _, event = wired
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    call = {"prompt": hook.on_prompt, "pre_tool": hook.on_pretool, "post_tool": hook.on_tool}[entry]
    assert call(dict(event, tool_name="Bash", tool_input={"command": "true"})) == {}
    assert not events


@pytest.mark.parametrize("entry", ["prompt", "stop", "mcp"])
@pytest.mark.parametrize("failure", ["import", "build"])
def test_optional_frame_unavailable_preserves_dispatch(wired, monkeypatch, entry, failure):
    """Observer import/build failures must leave dispatch, reply and record unchanged."""
    from g6.mcp import workflow

    frame, events, _, calls, event = wired
    original = builtins.__import__

    def importing(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "g6.harness" and "session_frame" in (fromlist or ()):
            raise ImportError("synthetic unavailable frame")
        return original(name, globals, locals, fromlist, level)

    def broken(*args, **kwargs):
        raise OSError("synthetic unavailable frame")

    if failure == "import":
        monkeypatch.setattr(builtins, "__import__", importing)
    else:
        monkeypatch.setattr(sf, "bind", broken)
        monkeypatch.setattr(sf, "bound", broken)
    if entry == "mcp":
        dispatched = []
        with workflow._frame_entry(str(frame.repo), frame.task, "tool_review_patch", {}):
            dispatched.append("review")
            assert sf.current() is None
        assert dispatched == ["review"]
    elif entry == "stop":
        assert hook.on_stop(event) == {"systemMessage": "REPORT"}
        assert calls == [None]
    else:
        monkeypatch.setattr(loop, "prepare", lambda *args: "unchanged context")
        assert hook.on_prompt(event) == {"hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit", "additionalContext": "unchanged context"}}
    assert not events


def test_repair_rebinds_checkpoint_with_previous_state_as_parent(wired, monkeypatch):
    """Updating turn observations without refreshing the repair binding must fail."""
    _, events, _, _, event = wired
    hook.on_prompt(event)
    previous = typed(events, "state_bound")[-1]
    monkeypatch.setattr(loop, "_patch_now", lambda *args: "d" * 64)
    monkeypatch.setattr(loop, "advance", lambda *args, **kwargs: loop.Step(loop.CONTINUE, "repair"))
    assert hook.on_stop(event) == {"decision": "block", "reason": "repair"}
    states = typed(events, "state_bound")
    assert len(states) == 2
    assert states[-1].data["checkpoint_sha256"] == "d" * 64
    assert states[-1].data["parent_state_event"] == previous.event_id
    assert states[-1].data["step_index"] == 1
    assert states[-1].data["status"] == "resumed"
    monkeypatch.setattr(loop, "advance", lambda *args, **kwargs: loop.Step(loop.STOP, "REPORT"))
    assert hook.on_stop(event) == {"systemMessage": "REPORT"}
    assert len(typed(events, "state_bound")) == 2


@pytest.mark.parametrize("repeats", [1, 2])
def test_unbound_stop_has_after_snapshot_with_missing_baseline(wired, repeats):
    """Dropping the unbound after snapshot or fabricating before/open must fail."""
    frame, events, _, _, event = wired
    for _ in range(repeats):
        assert hook.on_stop(event) == {"systemMessage": "REPORT"}
    snapshots = typed(events, "protected_snapshot")
    assert [e.data["moment"] for e in snapshots] == ["after"] * repeats
    assert all("previous_event" not in e.data and "previous_event" in e.missing for e in snapshots)
    assert not typed(events, "session_open")
    assert not typed(events, "state_bound")
    assert not typed(events, "protected_breach")
    assert frame.learning_allowed() is False


def test_mcp_observer_import_failure_preserves_middleware_and_finisher(wired, monkeypatch):
    """Guarding only _frame_entry leaves its middleware/finisher callers vulnerable."""
    from g6.mcp import workflow

    frame, events, _, _, _ = wired
    middleware = []
    workflow.install(SimpleNamespace(add_middleware=middleware.append))
    context = SimpleNamespace(message=SimpleNamespace(name="g6_review_patch",
        arguments={"repo": str(frame.repo), "task": frame.task}))
    monkeypatch.setattr(workflow.adapters, "observe_call", lambda *args, **kwargs: "")
    original = builtins.__import__

    def importing(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "g6.harness" and "session_frame" in (fromlist or ()):
            raise ImportError("synthetic unavailable frame")
        return original(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", importing)
    reply = {"ok": False, "unchanged": "synthetic refusal"}

    async def dispatch(given):
        assert given is context
        return workflow.finishing(lambda result, job_id: result, str(frame.repo), frame.task)(reply, "job-1")

    assert asyncio.run(middleware[0].on_call_tool(context, dispatch)) is reply
    assert not events
