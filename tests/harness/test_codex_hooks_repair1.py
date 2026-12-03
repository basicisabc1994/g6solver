# SPDX-License-Identifier: Apache-2.0
"""Repair 1: both task joins, saved reports, failure diagnostics and attribution."""
import io
import json
import sys
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as cloud
from g6.harness import codex_hooks as codex, completion_hook as hook, completion_loop as loop
from g6.harness.workflow import adapters, record, view
from g6.mcp import workflow
from tests.harness import test_completion_stop_default_review as defaults

repo, no_model, reviewed = defaults.repo, defaults.no_model, defaults.reviewed


def run(module, monkeypatch, capsys, name, event):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps(event).encode()), encoding="utf-8"))
    code = module.main([name])
    out, err = capsys.readouterr()
    assert code == 0
    return json.loads(out) if out.strip() else {}, err


@pytest.mark.parametrize("module", [codex, hook], ids=["codex", "claude"])
@pytest.mark.parametrize("changed_first", [True, False], ids=["again", "idle-prompt"])
def test_blank_earlier_task_is_not_joined(module, changed_first, repo, reviewed, no_model, monkeypatch, capsys):
    if changed_first:
        defaults.edit(repo)
    first, _ = run(module, monkeypatch, capsys, "stop", defaults.stop(repo))
    assert (loop.NO_TASK if changed_first else loop.NOTHING_CHANGED) in first["systemMessage"]
    run(module, monkeypatch, capsys, "prompt", defaults.prompt(repo))
    defaults.edit(repo)
    run(module, monkeypatch, capsys, "stop", defaults.stop(repo))
    assert len(reviewed) == 1 and reviewed[0][1]["task"] == "fix the parser"


def test_report_sentence_requires_a_saved_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    monkeypatch.setattr(hook, "on_stop", lambda *a, **k: {"systemMessage": "G6 ran."})
    monkeypatch.setattr(hook, "_task", lambda *a: {"base": "base", "run": 0})
    event = defaults.stop(tmp_path)
    result, _ = run(codex, monkeypatch, capsys, "stop", event)
    assert result == {"systemMessage": "G6 ran."}
    path = hook.current("codex:s1", {"base": "base", "run": 0}) / "report.md"
    path.parent.mkdir(parents=True)
    path.write_text("A saved review", encoding="utf-8")
    result, _ = run(codex, monkeypatch, capsys, "stop", event)
    assert str(path) in result["systemMessage"]
    path.unlink()
    result, _ = run(codex, monkeypatch, capsys, "stop", event)
    assert result == {"systemMessage": "G6 ran."}


def test_failure_has_one_private_diagnostic_and_a_step(tmp_path, monkeypatch, capsys):
    def broken(*a, **k):
        raise RuntimeError("PRIVATE")
    monkeypatch.setattr(hook, "on_stop", broken)
    result, err = run(codex, monkeypatch, capsys, "stop", defaults.stop(tmp_path))
    assert err == "G6's Codex hook step did not finish: RuntimeError\n"
    assert codex.STEP in result["reason"] and "PRIVATE" not in json.dumps(result) + err


@pytest.mark.parametrize("name,expected", [("claude-code", "claude"), ("someone", None)])
def test_review_client_comes_from_the_declaration_at_finishing(repo, monkeypatch, name, expected):
    from g6.mcp.cloud_consent import client_provider
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setenv("G6_WORKFLOW_VIEW", "off")
    context = SimpleNamespace(session=SimpleNamespace(client_params=SimpleNamespace(
        clientInfo=SimpleNamespace(name=name))))
    with cloud.collect_sources() as capture:
        capture.client = client_provider(context), "fixture"
        done = workflow.finishing(lambda reply, job: reply, str(repo), "fix the parser")
    # Completion runs after the request context has gone; the declaration must be captured above.
    done({"assessment": {"report": "A review"}}, "fixture-job")
    project, task = adapters.identities(repo, "fix the parser")
    finished = [e for e in record.ProjectRecord(project).events(task=task) if e.kind == "review_finished"]
    assert len(finished) == 1 and finished[0].data.get("client") == expected


@pytest.mark.parametrize("module,provider", [(codex, "openai:codex"), (hook, "anthropic:claude_code")])
def test_stop_view_uses_its_client_provider(repo, monkeypatch, capsys, module, provider):
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setenv("G6_WORKFLOW_VIEW", "full")
    monkeypatch.setattr(loop, "advance", lambda *a, **k: loop.Step(loop.STOP, "A review"))
    found = []
    def appended(repo, task, text, **kw):
        found.append(kw["provider"])
        return text
    monkeypatch.setattr(view, "appended", appended)
    run(module, monkeypatch, capsys, "prompt", defaults.prompt(repo))
    run(module, monkeypatch, capsys, "stop", defaults.stop(repo))
    assert found == [provider]


def test_observe_loop_unchecked_records_codex(repo, monkeypatch, tmp_path):
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    with adapters.hook_client("codex"), adapters.hook_observation():
        adapters.observe_loop(repo, "fix the parser", tmp_path / "loop", {}, loop.Step(loop.STOP), at=record.now())
    project, task = adapters.identities(repo, "fix the parser")
    unchecked = [e for e in record.ProjectRecord(project).events(task=task) if e.kind == "turn_unchecked"]
    assert len(unchecked) == 1 and unchecked[0].data["client"] == "codex"
