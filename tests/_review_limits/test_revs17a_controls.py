# SPDX-License-Identifier: Apache-2.0
"""revs17a controls: probes that pass on the commit under review, so a broken fixture cannot pass for a finding."""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

from revs17a_kit import PROJECT, TASK, TASK_TEXT, ago, event, make_repo

from g6.harness import question_store as qs
from g6.harness.workflow import adapters, feedback, policy, view
from g6.harness.workflow import manifest as mf
from g6.harness.workflow import record as rec


@pytest.mark.parametrize("value", [None, "", "off", "0", "OFF", "On", " on"])
def test_record_off_a_tool_call_is_not_recorded(home, tmp_path, monkeypatch, value):
    if value is not None:
        monkeypatch.setenv(policy.RECORD_ENV, value)
    repo = make_repo(tmp_path / "repo")
    why = adapters.observe_call(repo, TASK_TEXT, "g6_review_patch", "r1", "0" * 64, started_at=ago(), seconds=0.1)
    if value is None:
        # LEAD NOTE 2026-12-02 (ruling WF-1): unset is not "off". The owner ruled on 2026-11-25 that the workflow
        # record is on by default (policy.ON_BY_DEFAULT), so with the variable unset the call is recorded.
        assert why == "" and (home / "workflow").exists()
        return
    assert why and not (home / "workflow").exists()
    assert view.level() == "off" and view.build(PROJECT, TASK, provider="openai:codex") == {}


def test_record_on_a_tool_call_is_recorded_once(on, tmp_path):
    repo = make_repo(tmp_path / "repo")
    for _ in range(2):
        assert adapters.observe_call(repo, TASK_TEXT, "g6_review_patch", "r1", "0" * 64, started_at=ago(),
                                     seconds=0.1) == ""
    project, task = adapters.identities(repo, TASK_TEXT)
    assert [e.kind for e in rec.ProjectRecord(project).events(task=task)] == ["run_started", "tool_call"]


def test_ungranted_view_is_the_same_notice_whatever_the_record_holds(on):
    empty = view.build(PROJECT, TASK, provider="openai:codex", request="a")
    record = rec.ProjectRecord(PROJECT)
    run = record.start_run(TASK, "tool_calls", "calls", baseline_sha256="", at=ago(seconds=9))
    record.append(event(run, "tool_call", "x:1", at=ago(seconds=5), data={"tool": "x"}))
    held = view.build(PROJECT, TASK, provider="openai:codex", request="a")
    assert empty == held == {"level": "narrow", "withheld": True, "policy_version": policy.POLICY_VERSION}
    assert view.build(PROJECT, TASK, provider=None) == empty
    assert view.block(held) == [view.WITHHELD]


def test_level_cannot_be_raised_from_the_environment(on, monkeypatch):
    for asked in ("suggestions", "diagnosis", "SUGGESTIONS", "x"):
        monkeypatch.setenv(view.VIEW_ENV, asked)
        assert view.level() == "narrow" == view.ADMITTED_LEVEL
    monkeypatch.setenv(view.VIEW_ENV, "off")
    assert view.level() == "off"


def test_feedback_question_is_not_admitted_at_the_narrow_level(on, monkeypatch):
    monkeypatch.setenv(feedback.OPT_IN_ENV, "on")
    state = qs.State(default=qs.default_budget()[0], budget_note=qs.default_budget()[1])
    ok, why = feedback.may_invite(PROJECT, TASK, questions=state, report_reached=True, dialog=True,
                                  now=datetime.now(UTC))
    assert ok is False and "not switched on" in why


def test_suggestion_decide_refuses_at_the_narrow_level(on, tmp_path):
    pytest.importorskip("fastmcp")
    from g6.mcp import workflow

    repo = make_repo(tmp_path / "repo")
    reply = asyncio.run(workflow.decide(str(repo), TASK_TEXT, "0" * 64, None))
    assert reply.get("ok") is False and "G6_E_WORKFLOW_NOT_ADMITTED" in str(reply)
    assert not (on / "workflow").exists()


def test_committed_decisions_admit_only_the_narrow_level():
    import json
    from pathlib import Path

    folder = Path(__file__).resolve().parents[2] / "validation" / "workflow_value"
    decisions = json.loads((folder / "decisions.json").read_text(encoding="utf-8"))
    assert mf.admitted_level(decisions) == view.ADMITTED_LEVEL == "narrow"
