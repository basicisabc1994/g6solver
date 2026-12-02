# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Offline hook observations: real frame and typed writer, dispatch replaced at its seam."""
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import completion_hook as hook, completion_loop as loop, session_frame as sf
from g6.harness.protected_inventory import ManifestEntry, ProtectedManifest
from g6.harness.workflow_boundary import EventBoundary
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401

H = "a" * 64


def test_unbound_mcp_lookup_is_nonfatal_with_record_off(monkeypatch):
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    assert sf.bound(Path("unbound"), "task") is None


@pytest.fixture
def wired(memory_writer, monkeypatch, tmp_path):
    held, events, _, _ = memory_writer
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
    monkeypatch.setattr(loop, "prepare", lambda *args: "")
    monkeypatch.setattr(loop, "_patch_now", lambda *args: H)
    calls = []

    def dispatch(*args, **kwargs):
        calls.append(sf.current())
        return loop.Step(loop.STOP, "REPORT")

    monkeypatch.setattr(loop, "advance", dispatch)
    return frame, events, manifests, calls, dict(session_id="host-session", cwd=str(tmp_path), prompt="task")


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
