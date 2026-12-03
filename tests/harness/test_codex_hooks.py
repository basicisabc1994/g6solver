# SPDX-License-Identifier: Apache-2.0
"""Offline Codex captures, using the same hook functions and stop rules as Claude."""
from __future__ import annotations

import importlib
import io
import json
import sys
from pathlib import Path

import pytest

from g6.harness import completion_hook as claude, completion_loop as loop
from g6.harness.workflow import adapters, record
from tests.harness import test_completion_stop_default_review as default_review
from tests.harness.test_completion_stop_default_review import edit, prompt, stop, REPORT
from tests.workflow.kit import loop_state

repo, no_model, reviewed = default_review.repo, default_review.no_model, default_review.reviewed


@pytest.fixture
def codex():
    return importlib.import_module("g6.harness.codex_hooks")


def invoke(module, monkeypatch, capsys, command, event):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps(event).encode("utf-8"))))
    code = module.main([command])
    output = capsys.readouterr()
    return code, json.loads(output.out), output.err


@pytest.mark.parametrize("step", [
    loop.Step(loop.CONTINUE, "repair this: é"),
    loop.Step(loop.STOP),
    loop.Step(loop.STOP, "THE REPORT"),
    loop.Step(loop.WAIT, loop.ALREADY_RUNNING, loop.BUSY),
    loop.Step(loop.STOP, note="WHAT DID NOT RUN, AND WHY"),
    loop.Step(loop.STOP, "THE REPORT", note="A LINE"),
])
@pytest.mark.parametrize("words", [None, "", "The task asks for this.", "Can the person decide?"])
def test_recorded_stop_matches_claude_decision_and_message(codex, repo, monkeypatch, capsys, step, words):
    edit(repo)
    monkeypatch.setattr(loop, "advance", lambda *a, **k: step)
    monkeypatch.setenv("G6_WORKFLOW_VIEW", "off")
    event = {**stop(repo), "last_assistant_message": words}
    expected = claude.on_stop(event)
    code, got, _ = invoke(codex, monkeypatch, capsys, "stop", event)
    assert code == 0
    if expected.get("decision") == "block":
        assert got == expected
    elif expected.get("systemMessage"):
        assert got["systemMessage"].startswith(expected["systemMessage"])
        assert "report.md" not in got["systemMessage"]  # R-A4: the stub saved no report.
    else:
        assert got == {}


@pytest.mark.parametrize("line", ["", "G6_LLM_PROVIDER=openai\n", "G6_LOOP_MODE=scouts\n"])
def test_codex_runs_default_review_for_the_existing_settings(codex, repo, no_model, reviewed, monkeypatch, capsys, line):
    # Settings are synthetic fixture data, never the person's settings.
    from g6.core import keys
    settings = dict(row.split("=", 1) for row in line.splitlines())
    monkeypatch.setattr(keys, "read", lambda: {"G6_HINTS": "off", **settings})
    invoke(codex, monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    _, got, _ = invoke(codex, monkeypatch, capsys, "stop", {**stop(repo), "last_assistant_message": "Done."})
    assert REPORT in got["systemMessage"] and len(reviewed) == 1 and no_model == []
    # LEAD NOTE 2026-12-04 (rc-0.4.0 merge of wiring wave 1): the Stop note now reads "The patch review ran", as the
    # default review may ask the default model for proposals; wave 1 changed its own Stop tests the same way.
    assert "patch review ran" in got["systemMessage"]


def test_prompt_uses_shared_prepare_and_codex_context(codex, repo, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(loop, "prepare", lambda *a: calls.append(a) or "SCOUT CONTEXT")
    _, got, _ = invoke(codex, monkeypatch, capsys, "prompt", prompt(repo))
    assert got == {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                          "additionalContext": "SCOUT CONTEXT"}} and len(calls) == 1


def test_no_g6_call_records_codex_turn_unchecked(codex, repo, monkeypatch, capsys):
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    invoke(codex, monkeypatch, capsys, "prompt", prompt(repo))
    invoke(codex, monkeypatch, capsys, "stop", stop(repo))
    project, task = adapters.identities(repo, "fix the parser")
    events = record.ProjectRecord(project).events(task=task)
    unchecked = [e for e in events if e.kind == "turn_unchecked"]
    assert len(unchecked) == 1 and unchecked[0].data["client"] == "codex"


def test_review_finished_and_loop_ended_include_client(codex, repo, monkeypatch, capsys):
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setenv("G6_WORKFLOW_VIEW", "off")
    invoke(codex, monkeypatch, capsys, "prompt", prompt(repo))

    def advance(root, task, base, session, **kwargs):
        adapters.observe_review(root, task, "job", {}, started_at=record.now(), finished_at=record.now())
        adapters.observe_loop(root, task, session, loop_state(1), loop.Step(loop.STOP), at=record.now())
        return loop.Step(loop.STOP, "REPORT")

    monkeypatch.setattr(loop, "advance", advance)
    invoke(codex, monkeypatch, capsys, "stop", stop(repo))
    project, task = adapters.identities(repo, "fix the parser")
    events = record.ProjectRecord(project).events(task=task)
    for kind in ("review_finished", "loop_ended"):
        assert next(e for e in events if e.kind == kind).data["client"] == "codex"


def test_active_stop_uses_existing_unchanged_patch_rule(codex, repo, monkeypatch, capsys):
    from tests.core.test_mcp_review_loop import Rig, reviewer
    (repo.parent / "rig").mkdir()
    rig = Rig(repo.parent / "rig", monkeypatch)
    rig.approve(reviewer("one"))
    rig.edit()
    invoke(codex, monkeypatch, capsys, "prompt", prompt(rig.repo))
    first = invoke(codex, monkeypatch, capsys, "stop", stop(rig.repo))[1]
    assert first["decision"] == "block"
    second = invoke(codex, monkeypatch, capsys, "stop", {
        **stop(rig.repo), "stop_hook_active": True, "last_assistant_message": "The task asks for this."})[1]
    assert "the agent left the code as it was" in second["systemMessage"]


@pytest.mark.parametrize("raw", [b"not json", b"[]", b"{}"])
def test_refusal_is_json_and_never_raw_input(codex, monkeypatch, capsys, raw):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(raw)))
    assert codex.main(["stop"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got == {"continue": False, "decision": "block", "reason": codex.INVALID_MESSAGE}


def test_child_outputs_json_without_running_hooks(codex, monkeypatch, capsys):
    monkeypatch.setenv(claude.CHILD, "1")
    assert codex.main(["stop"]) == 0
    assert json.loads(capsys.readouterr().out) == {}


@pytest.mark.parametrize("result", [{}, {"decision": "block", "reason": "Repair this: é"},
                                    {"systemMessage": "The model-free review ran."}])
def test_documented_output_shapes_without_filesystem(codex, monkeypatch, capsys, result):
    calls = []
    monkeypatch.setattr(claude, "on_stop", lambda event, **kw: calls.append((event, kw)) or result)
    monkeypatch.setattr(codex, "_record_ruling", lambda *a: None)
    event = {"session_id": "capture", "cwd": "/project", "hook_event_name": "Stop", "stop_hook_active": True,
             "last_assistant_message": "The task asks for this."}
    code, got, err = invoke(codex, monkeypatch, capsys, "stop", event)
    assert code == 0 and not err
    assert calls[0][0]["stop_hook_active"] is True and calls[0][1] == {"client": "codex", "provider": "openai:codex"}
    if "systemMessage" in result:
        assert set(got) == {"systemMessage"} and got["systemMessage"].startswith(result["systemMessage"])
        assert "report.md" not in got["systemMessage"]  # R-A4: the stub saved no report.
    else:
        assert got == result


@pytest.mark.parametrize("error", [RuntimeError, ValueError, TypeError, KeyError])
def test_hook_exception_refuses_as_json_without_exception_text(codex, monkeypatch, capsys, error):
    def broken(*a, **k):
        raise error("PRIVATE PATH")
    monkeypatch.setattr(claude, "on_stop", broken)
    event = {"session_id": "capture", "cwd": "/project", "hook_event_name": "Stop", "stop_hook_active": False}
    _, got, _ = invoke(codex, monkeypatch, capsys, "stop", event)
    assert got["continue"] is False and codex.FAILED in got["reason"] and "PRIVATE" not in str(got)


def test_prompt_conversion_uses_only_documented_field(codex):
    assert codex.translate("prompt", {"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit", "additionalContext": "The task's hint"}}) == {
            "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "The task's hint"}}


@pytest.mark.parametrize("valid", [False, True])
def test_prompt_failures_use_context_without_inventing_stop_fields(codex, monkeypatch, capsys, valid):
    def broken(*a, **k):
        raise RuntimeError("PRIVATE PATH")
    monkeypatch.setattr(claude, "on_prompt", broken)
    event = {"session_id": "capture", "cwd": "/project", "hook_event_name": "UserPromptSubmit", "prompt": "fix parser"}
    _, got, _ = invoke(codex, monkeypatch, capsys, "prompt", event if valid else {})
    assert set(got) == {"hookSpecificOutput"}
    assert got["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    assert (codex.FAILED if valid else codex.INVALID) in got["hookSpecificOutput"]["additionalContext"]
    assert "PRIVATE" not in str(got)


def test_configuration_uses_command_strings_safe_python_and_no_stop_matcher(codex):
    config = codex.configuration()["hooks"]
    for event in ("Stop", "UserPromptSubmit"):
        [entry] = config[event]
        assert "matcher" not in entry
        [handler] = entry["hooks"]
        assert handler["type"] == "command" and "-P -m g6.harness.codex_hooks" in handler["command"]
        assert "args" not in handler
    assert "codex exec" in codex.TRUST and "unknown" in codex.TRUST
    assert "run under codex exec" in codex.TRUST and "without any message" in codex.TRUST


def test_missing_transcript_never_opens_a_relative_file(monkeypatch):
    def unexpected_read(*a, **k):
        pytest.fail("an absent transcript must not open a project file named None")
    monkeypatch.setattr(Path, "read_text", unexpected_read)
    assert claude._lines(None) == []


def test_client_attribution_does_not_expand_claudes_turn_observation(monkeypatch):
    seen = []
    def step(*a, **k):
        seen.append((adapters._HOOK.get(), adapters._CLIENT.get()))
        with adapters.hook_observation():
            seen.append((adapters._HOOK.get(), adapters._CLIENT.get()))
        return {"systemMessage": "REPORT"}
    monkeypatch.setattr(claude, "_on_stop", step)
    assert claude.on_stop({}, client="codex", provider="openai:codex") == {"systemMessage": "REPORT"}
    assert seen == [(False, "codex"), (True, "codex")]
    assert adapters._HOOK.get() is False and adapters._CLIENT.get() == ""


def test_unsupported_output_refusal_is_recorded(codex, repo, monkeypatch, capsys):
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    invoke(codex, monkeypatch, capsys, "prompt", prompt(repo))
    monkeypatch.setattr(claude, "on_stop", lambda *a, **k: {"unsupported": "shape"})
    invoke(codex, monkeypatch, capsys, "stop", stop(repo))
    project, task = adapters.identities(repo, "fix the parser")
    events = record.ProjectRecord(project).events(task=task)
    assert any(e.data.get("code") == codex.OUTPUT_UNSUPPORTED for e in events)


def test_passing_report_names_the_shared_saved_report(codex, monkeypatch, capsys, tmp_path):
    # R-A4: name an existing report only.
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    monkeypatch.setattr(claude, "on_stop", lambda *a, **k: {"systemMessage": "G6 ran the checks."})
    monkeypatch.setattr(claude, "_task", lambda _: {"base": "base", "run": 0})
    event = {"session_id": "capture", "cwd": "/project", "hook_event_name": "Stop", "stop_hook_active": False}
    path = claude.current("codex:capture", {"base": "base", "run": 0}) / "report.md"
    path.parent.mkdir(parents=True)
    path.write_text("G6 ran the checks.", encoding="utf-8")
    _, got, _ = invoke(codex, monkeypatch, capsys, "stop", event)
    assert set(got) == {"systemMessage"}
    assert str(path) in got["systemMessage"]
    path.unlink()
    _, got, _ = invoke(codex, monkeypatch, capsys, "stop", event)
    assert "report.md" not in got["systemMessage"]
