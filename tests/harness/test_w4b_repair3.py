# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""W4R3: late observations preserve the accepted task and prompt dispatch."""
import builtins
from contextlib import nullcontext
import hashlib

import pytest

from g6.core.ledger import digest
from g6.harness import completion_hook as hook, completion_loop as loop, session_frame as sf
from g6.harness.workflow import record, session_store
from tests.harness.test_hook_frame import wired, memory_writer, typed, assert_entry_pair  # noqa: F401


@pytest.mark.parametrize("retarget", [False, True], ids=["same_task", "new_task"])
def test_accepted_prompt_survives_prior_task_finish_and_late_event(tmp_path, monkeypatch, retarget):
    """An old-task reservation must not undo acceptance or exact-task MCP recovery."""
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setenv("G6_WORKFLOW_VIEW", "off")
    project = digest("repair3 fixture project")
    monkeypatch.setattr(sf.adapters, "identities", lambda repo, task: (project, digest(task)))
    session = tmp_path / "hook-session"
    session.mkdir()
    (session / "task.json").write_text("{}", encoding="utf-8")
    stored = dict(repo=str(tmp_path), task="prior task", base="fixture-base")
    accepted = "accepted task" if retarget else "prior task"
    monkeypatch.setattr(hook, "folder", lambda *args: session)
    monkeypatch.setattr(hook, "_one_prompt", lambda *args: nullcontext())
    monkeypatch.setattr(hook, "_task", lambda *args: dict(stored))
    monkeypatch.setattr(hook, "_here", lambda *args: (tmp_path, "fixture-base"))
    monkeypatch.setattr(hook, "_hint", lambda *args: "")
    monkeypatch.setattr(loop, "_load", lambda *args: {"done": True})
    monkeypatch.setattr(loop, "_patch_now", lambda *args: digest("checkpoint"))
    # This lane keeps frame/index/event storage real; installation hashing is unrelated.
    monkeypatch.setattr(sf.Frame, "snapshot", lambda *args: None)

    def rearm(*args):
        stored["task"] = accepted
        return True

    monkeypatch.setattr(hook, "_again", rearm)
    event = dict(session_id="repair3-session", cwd=str(tmp_path), prompt=accepted)
    assert hook.on_prompt(event) == {}
    held = record.ProjectRecord(project)
    sid = hashlib.sha256(event["session_id"].encode()).hexdigest()
    events = list(held.events())
    assert_entry_pair(events, "prompt")
    start, finish = typed(events, "entry_started")[0], typed(events, "entry_finished")[0]
    assert start.task == finish.task == digest("prior task")
    assert any(e.kind == "state_bound" and e.task == digest(accepted) for e in events)
    assert session_store.load_session(held, sid, digest(accepted))["current_task"] == digest(accepted)
    recovered = sf.bound(tmp_path, accepted)
    assert recovered is not None and recovered.task == accepted

    # A later callback still writes under its original task, including a full entry pair.
    prior = sf.bind(event["session_id"], tmp_path, "prior task", "fixture-base",
                    client="claude_code", phase="repair", attachments=())
    assert prior is not None
    with prior.entry("job_poll", digest("poll"), digest("args")):
        pass
    events = sorted(held.events(), key=lambda e: e.data.get("seq", -1))
    typed_events = [e for e in events if "seq" in e.data]
    assert [e.data["seq"] for e in typed_events] == list(range(len(typed_events)))
    late_start, late_finish = typed(events, "entry_started")[-1], typed(events, "entry_finished")[-1]
    assert late_start.task == late_finish.task == digest("prior task")
    assert late_finish.data["start_event"] == late_start.event_id
    assert late_finish.data["status"] == "completed"
    index = session_store.load_session(held, sid, digest(accepted))
    assert index["next_seq"] == len(typed_events)
    assert index["current_task"] == digest(accepted)
    assert sf.bound(tmp_path, accepted) is not None
    if retarget:
        assert sf.bound(tmp_path, "prior task") is None
    assert sf.current() is None


@pytest.mark.parametrize("fail_import", [False, True], ids=["control", "observer_import_failure"])
def test_late_observer_import_keeps_prompt_reply_and_started_pair(wired, monkeypatch, fail_import):
    """Moving the combined observer import outside its guard must fail this lane."""
    frame, events, _, _, event = wired
    original = builtins.__import__
    seen, dispatched = [], []

    def importing(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "g6.harness" and set(fromlist or ()) == {"completion_loop", "session_frame"}:
            seen.append("observer")
            if fail_import:
                raise ImportError("synthetic unavailable checkpoint observer")
        return original(name, globals, locals, fromlist, level)

    def prepare(*args):
        dispatched.append(True)
        assert sf.current() is frame
        assert not typed(events, "entry_finished")
        return "unchanged scout context"

    # PROPOSED LEAD NOTE 2026-12-06: bc07b0fe adds the one-time review-consent notice to the first prompt's reply when
    # model calls are on (as on CI, where G6_DISABLE_LLM is unset); this test is about the observer import, so the
    # notice is stood in for, as the wired fixture stands in for the older task hint (completion_hook._hint).
    from g6.harness import completion_defaults
    monkeypatch.setattr(completion_defaults, "prompt_notice", lambda *args: "")
    monkeypatch.setattr(builtins, "__import__", importing)
    monkeypatch.setattr(loop, "prepare", prepare)
    assert hook.on_prompt(event) == {"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit", "additionalContext": "unchanged scout context"}}
    assert seen == ["observer"] and dispatched == [True]
    assert_entry_pair(events, "prompt")
    if fail_import:
        assert [e.kind for e in events] == ["hook_observed", "entry_started", "entry_finished"]
    else:
        assert len(typed(events, "session_open")) == len(typed(events, "state_bound")) == 1
        assert [e.data["moment"] for e in typed(events, "protected_snapshot")] == ["before"]
    assert sf.current() is None
