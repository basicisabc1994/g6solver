# ruff: noqa: F811
"""W4b review 4 candidates and controls; no product finding without a runtime red.

All durable test state is below tmp_path. No clients, models or network are used.
"""
from contextlib import contextmanager
import hashlib
import json
import threading

import pytest

from g6.core.ledger import digest
from g6.harness import completion_hook as hook, completion_loop as loop, session_frame as sf
from g6.harness.workflow import record, session_store
from tests.harness.test_hook_frame import wired, typed, memory_writer, assert_entry_pair  # noqa: F401


@pytest.fixture
def disk_hooks(tmp_path, monkeypatch):
    """Real frame, writer, index and prompt mutex; synthetic task/loop IO seams."""
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setenv("G6_WORKFLOW_VIEW", "off")
    project = digest("review4 synthetic project")
    monkeypatch.setattr(sf.adapters, "identities", lambda repo, task: (project, digest(task)))
    session = tmp_path / "hook-session"
    session.mkdir()
    known = session / "task.json"
    monkeypatch.setattr(hook, "folder", lambda *args: session)
    monkeypatch.setattr(hook, "_task", lambda *args: json.loads(known.read_text(encoding="utf-8")))
    monkeypatch.setattr(hook, "_here", lambda *args: (tmp_path, "fixture-base"))
    monkeypatch.setattr(hook, "_hint", lambda *args: "")
    monkeypatch.setattr(hook.cloud, "write_retained", lambda path, body: path.write_bytes(body))
    monkeypatch.setattr(loop, "_load", lambda *args, **_: {"done": True})
    monkeypatch.setattr(loop, "prepare", lambda *args: "")
    monkeypatch.setattr(loop, "_patch_now", lambda *args: digest("checkpoint"))
    # No installation discovery or hashing is needed to test task/index attribution.
    monkeypatch.setattr(sf.Frame, "snapshot", lambda *args: None)

    def rearm(event, asked, state, task):
        known.write_text(json.dumps({**asked, "task": task}), encoding="utf-8")
        return True

    monkeypatch.setattr(hook, "_again", rearm)
    event = dict(session_id="review4-session", cwd=str(tmp_path), prompt="first task")
    held = record.ProjectRecord(project)
    sid = hashlib.sha256(event["session_id"].encode()).hexdigest()
    return held, sid, event, known


# LEAD NOTE 2026-12-02 (W4b loop closed at review 4, the last): the three reproduced nodes below are known limits
# review-w4b4#1..3 in docs/releases/KNOWN_LIMITS.md (none must-close: attribution in the record, or an internal error
# instead of a validation code). They stay strict xfail so a later fix shows as XPASS; their controls still pass.
W4B4_1 = pytest.mark.xfail(strict=True, reason="known limit review-w4b4#1: overlapping prompt hooks")
W4B4_2 = pytest.mark.xfail(strict=True, reason="known limit review-w4b4#2: Stop-only repair binds the task")
W4B4_3 = pytest.mark.xfail(strict=True, reason="known limit review-w4b4#3: observer raises before validation")


@pytest.mark.parametrize("retarget", [False, True], ids=["same_task_control", "different_task"])
@pytest.mark.parametrize("interleaved", [False, True], ids=["serial_control", "older_binds_last"])
def test_accepted_prompt_order_matches_current_index(disk_hooks, monkeypatch, retarget, interleaved, request):
    if retarget and interleaved:
        request.applymarker(W4B4_1)
    """Pause older prompt after the real mutex releases, then accept a newer prompt.

    The newer retained task must stay recoverable after the older scope completes.
    Neither writer/index locking nor frame entry/binding is substituted.
    """
    held, sid, first, known = disk_hooks
    second = {**first, "prompt": "second task" if retarget else first["prompt"]}
    if not interleaved:
        assert hook.on_prompt(first) == hook.on_prompt(second) == {}
    else:
        released, newer_done = threading.Event(), threading.Event()
        original = hook._one_prompt
        errors, replies = [], []

        @contextmanager
        def staged(session):
            with original(session):
                yield
            if threading.current_thread().name == "review4-older":
                released.set()
                if not newer_done.wait(10):
                    raise TimeoutError("synthetic scheduling barrier expired")

        monkeypatch.setattr(hook, "_one_prompt", staged)

        def older():
            try:
                replies.append(hook.on_prompt(first))
            except BaseException as exc:
                errors.append(exc)

        worker = threading.Thread(target=older, name="review4-older")
        worker.start()
        try:
            assert released.wait(10), "control: older prompt released the real prompt mutex"
            assert hook.on_prompt(second) == {}
        finally:
            newer_done.set()
            worker.join(15)
        assert not worker.is_alive(), "test worker must finish before leaving tmp_path"
        assert not errors, repr(errors)
        assert replies == [{}]
    accepted = json.loads(known.read_text(encoding="utf-8"))["task"]
    assert accepted == second["prompt"]
    events = list(held.events())
    starts, finishes = typed(events, "entry_started"), typed(events, "entry_finished")
    assert len(starts) == len(finishes) == 2
    assert {e.data["start_event"] for e in finishes} == {e.event_id for e in starts}
    seqs = sorted(e.data["seq"] for e in events if "seq" in e.data)
    assert seqs == list(range(len(seqs)))
    assert session_store.load_session(held, sid, digest(accepted))["current_task"] == digest(accepted)
    recovered = sf.bound(first["cwd"], accepted)
    assert recovered is not None and recovered.task == accepted
    if retarget:
        assert sf.bound(first["cwd"], first["prompt"]) is None
    assert sf.current() is None


@pytest.mark.parametrize("prompt_first", [pytest.param(False, id="no_accepted_prompt", marks=W4B4_2),
                                          pytest.param(True, id="accepted_prompt_control")])
def test_stop_repair_without_prompt_does_not_create_mcp_binding(disk_hooks, monkeypatch, prompt_first):
    """No-prompt Stop may observe a repair, but is not prompt acceptance (W4R3-1)."""
    held, sid, event, _ = disk_hooks
    if prompt_first:
        assert hook.on_prompt(event) == {}
    else:
        monkeypatch.setattr(hook, "_prompts", lambda *args: event["prompt"])
    monkeypatch.setattr(hook, "_stop_bound", lambda *args, **kwargs: {"decision": "block", "reason": "repair"})
    assert hook.on_stop(event) == {"decision": "block", "reason": "repair"}
    events = list(held.events())
    assert typed(events, "state_bound"), "control: repair checkpoint was observed"
    assert len(typed(events, "session_open")) == int(prompt_first)
    recovered = sf.bound(event["cwd"], event["prompt"])
    if prompt_first:
        assert recovered is not None and recovered.task == event["prompt"]
    else:
        assert recovered is None, "Stop-only repair must not invent an accepted-prompt MCP binding"


@pytest.mark.parametrize("failure", [None, OSError, TimeoutError], ids=["control", "setup_error", "setup_timeout"])
def test_prompt_index_observer_setup_failure_preserves_pair_and_reply(wired, monkeypatch, failure):
    """Extend W4R3-2 from import failures to the new index-binding setup seam."""
    frame, events, _, _, event = wired
    calls = []

    def binding(*args):
        calls.append("bind")
        if failure is not None:
            raise failure("synthetic index observer failure")

    monkeypatch.setattr(session_store, "bind_current_task", binding)
    monkeypatch.setattr(loop, "prepare", lambda *args: calls.append("prepare") or "unchanged context")
    assert hook.on_prompt(event) == {"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit", "additionalContext": "unchanged context"}}
    assert calls == ["bind", "prepare"]
    assert_entry_pair(events, "prompt")
    if failure is not None:
        assert [e.kind for e in events] == ["hook_observed", "entry_started", "entry_finished"]
    assert sf.current() is None


@pytest.mark.parametrize("failure", [None, RuntimeError, TimeoutError], ids=["control", "reply_error", "reply_timeout"])
def test_failure_after_prompt_acceptance_preserves_binding(disk_hooks, monkeypatch, failure):
    """An accepted prompt stays current when its later context rendering fails."""
    held, sid, event, _ = disk_hooks
    if failure is not None:
        def broken(*args, **_):
            raise failure("synthetic reply failure after acceptance")
        monkeypatch.setattr(hook, "_context", broken)
        with pytest.raises(failure, match="synthetic reply failure after acceptance"):
            hook.on_prompt(event)
    else:
        assert hook.on_prompt(event) == {}
    events = list(held.events())
    assert_entry_pair(events, "prompt", "timeout" if failure is TimeoutError else "error" if failure else "completed")
    assert session_store.load_session(held, sid, digest(event["prompt"]))["current_task"] == digest(event["prompt"])
    # bound constructs a fresh Frame and rereads persisted index/events (restart seam).
    recovered = sf.bound(event["cwd"], event["prompt"])
    assert recovered is not None and recovered.task == event["prompt"]
    assert sf.current() is None

@pytest.mark.parametrize("job_id", [pytest.param("unknown-job", id="string_control"),
                                    pytest.param(["malformed-job"], id="invalid_job_id_list", marks=W4B4_3)])
def test_poll_observer_preserves_dispatch_validation_reply(monkeypatch, job_id):
    """Optional poll lookup must not preempt the MCP tool's own argument validation."""
    import asyncio
    from types import SimpleNamespace
    from g6.mcp import workflow

    middleware = []
    workflow.install(SimpleNamespace(add_middleware=middleware.append))
    context = SimpleNamespace(message=SimpleNamespace(
        name="metaharness_job", arguments={"job_id": job_id}))
    expected = {"ok": False, "validation": "synthetic existing tool refusal"}
    dispatched = []

    async def validate(given):
        assert given is context
        dispatched.append(True)
        return expected

    assert asyncio.run(middleware[0].on_call_tool(context, validate)) is expected
    assert dispatched == [True]
