"""Review 3 candidates, not certified findings: pytest is sandbox-limited here.

These tests are left untracked for a permitted rerun. No host or model is used.
"""
import builtins
from contextlib import nullcontext
import hashlib

import pytest

from g6.core.ledger import digest
from g6.harness import completion_hook as hook, completion_loop as loop, session_frame as sf
from g6.harness.workflow import record, typed_writer
from tests.harness.test_hook_frame import wired, typed, memory_writer  # noqa: F401


@pytest.mark.parametrize("fail_import", [False, True], ids=["control", "observer_import_failure"])
def test_prompt_checkpoint_observer_import_preserves_reply(wired, monkeypatch, fail_import):
    """Only the observer's later combined import fails; initial binding still works."""
    _, events, _, _, event = wired
    original = builtins.__import__
    seen = []

    def importing(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "g6.harness" and set(fromlist or ()) == {"completion_loop", "session_frame"}:
            seen.append("checkpoint-observer")
            if fail_import:
                raise ImportError("synthetic checkpoint observer unavailable")
        return original(name, globals, locals, fromlist, level)

    dispatched = []
    monkeypatch.setattr(builtins, "__import__", importing)
    monkeypatch.setattr(loop, "prepare", lambda *args: dispatched.append(True) or "unchanged context")
    assert hook.on_prompt(event) == {"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit", "additionalContext": "unchanged context"}}
    assert seen == ["checkpoint-observer"]
    assert dispatched == [True]
    starts, finishes = typed(events, "entry_started"), typed(events, "entry_finished")
    assert len(starts) == len(finishes) == 1
    assert finishes[0].data["start_event"] == starts[0].event_id
    assert sf.current() is None


@pytest.mark.parametrize("retarget", [False, True], ids=["control_same_task", "accepted_new_task"])
def test_rearmed_prompt_leaves_index_on_accepted_task(tmp_path, monkeypatch, retarget):
    """Real frame/writer/index: finishing the early entry must not undo task binding.

    Identity lookup and loop dispatch are synthetic; all session index reservations,
    event appends, binding recovery and entry scopes use production implementations.
    """
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setenv("G6_WORKFLOW_VIEW", "off")
    project = digest("fixture project")
    monkeypatch.setattr(sf.adapters, "identities", lambda repo, task: (project, digest(task)))
    session = tmp_path / "hook-session"
    session.mkdir()
    (session / "task.json").write_text("{}", encoding="utf-8")
    stored = dict(repo=str(tmp_path), task="prior task", base="fixture-base")
    accepted = "next task" if retarget else stored["task"]
    monkeypatch.setattr(hook, "folder", lambda *args: session)
    monkeypatch.setattr(hook, "_one_prompt", lambda *args: nullcontext())
    monkeypatch.setattr(hook, "_task", lambda *args: dict(stored))
    monkeypatch.setattr(hook, "_here", lambda *args: (tmp_path, "fixture-base"))
    monkeypatch.setattr(hook, "_hint", lambda *args: "")
    monkeypatch.setattr(loop, "_load", lambda *args, **_: {"done": True})
    monkeypatch.setattr(loop, "_patch_now", lambda *args: digest("checkpoint"))
    # Skip installation hashing: this candidate concerns task/index attribution only.
    monkeypatch.setattr(sf.Frame, "snapshot", lambda *args: None)

    def rearm(*args):
        stored["task"] = accepted
        return True

    monkeypatch.setattr(hook, "_again", rearm)
    event = dict(session_id="fixture-session", cwd=str(tmp_path), prompt=accepted)
    assert hook.on_prompt(event) == {}
    held = record.ProjectRecord(project)
    sid = hashlib.sha256(event["session_id"].encode()).hexdigest()
    events = held.events(task=digest(accepted))
    assert any(e.kind == "state_bound" for e in events), "control: accepted task was bound"
    assert typed_writer.load_session(held, sid, digest(accepted))["current_task"] == digest(accepted)
    assert sf.bound(tmp_path, accepted) is not None
