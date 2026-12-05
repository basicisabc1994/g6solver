# SPDX-License-Identifier: Apache-2.0
"""Group 4 (workflow record) reached the way a person reaches it: the Stop hook and the MCP export tool."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from g6.harness.workflow import adapters, policy
from g6.harness.workflow import record as rec
from g6.harness.workflow.friction import friction
from tests.workflow.kit import call, make_repo

TASK_TEXT = "keep the widget count stable across restarts"


def _ago(days: int) -> str:
    return rec.format_time(datetime.now(UTC) - timedelta(days=days))


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6-home"))
    monkeypatch.setenv(policy.RECORD_ENV, "on")
    return make_repo(tmp_path / "repo")


def test_stop_hook_records_one_returned_report_and_no_ended_replay(repo, monkeypatch):
    """s17a#4/#5/#6 through the real Stop entry: one report event per returned report, an unclocked span stays
    missing, and an ended replay in a new hook process adds nothing."""
    from g6.harness import completion_hook as hook
    from g6.harness import completion_loop as loop

    event = {"session_id": "wfrec-stop", "cwd": str(repo)}
    hook.on_prompt({**event, "hook_event_name": "UserPromptSubmit", "prompt": TASK_TEXT})
    asked = hook._task(hook.folder("wfrec-stop"))
    project, task = adapters.identities(asked["repo"], asked["task"])
    record = rec.ProjectRecord(project)

    def stop(step):
        monkeypatch.setattr(loop, "advance", lambda *args, **kw: step)
        return hook.on_stop({**event, "hook_event_name": "Stop", "stop_hook_active": False})

    reply = stop(loop.Step(loop.STOP, "the whole review report", ending="clean"))
    assert "the whole review report" in reply.get("systemMessage", "")
    reports = [e for e in record.events(task=task) if e.kind == "report_returned"]
    assert len(reports) == 1
    loop_run = reports[0].run      # the loop session's run; the session-frame observer keeps its own run
    first = record.events(task=task, run=loop_run)
    assert "run_seconds" in reports[0].missing and "run_seconds" not in reports[0].data
    assert any(e.kind == "loop_ended" for e in first)
    cost = friction(first)
    assert cost.wall_seconds is None and "wall_seconds" in cost.missing          # never a measured 0.0
    assert cost.provider_calls is None and "provider_calls" in cost.missing    # never an invented zero

    # The same report again in the same hook process: still one report event.
    stop(loop.Step(loop.STOP, "the whole review report", ending="clean"))
    assert record.events(task=task, run=loop_run) == first

    # A later turn end in a new hook process replays the ended session: nothing new, no resume.
    monkeypatch.setattr(adapters, "PROCESS", "f" * 32)
    adapters._started.clear()
    stop(loop.Step(loop.STOP, note=loop.ALREADY_ENDED, ending="clean"))
    assert record.events(task=task, run=loop_run) == first
    assert len([e for e in record.events(task=task) if e.kind == "report_returned"]) == 1


def test_stop_hook_without_a_report_records_no_report_event(repo, monkeypatch):
    """Control for s17a#6: a stop that returned no report (nothing changed) writes no report_returned."""
    from g6.harness import completion_hook as hook
    from g6.harness import completion_loop as loop

    event = {"session_id": "wfrec-none", "cwd": str(repo)}
    hook.on_prompt({**event, "hook_event_name": "UserPromptSubmit", "prompt": TASK_TEXT})
    asked = hook._task(hook.folder("wfrec-none"))
    project, task = adapters.identities(asked["repo"], asked["task"])
    monkeypatch.setattr(loop, "advance", lambda *args, **kw: loop.Step(
        loop.STOP, code=loop.NO_PYTHON, note=loop.NOTHING_CHANGED, ending="untested"))
    hook.on_stop({**event, "hook_event_name": "Stop", "stop_hook_active": False})
    kinds = [e.kind for e in rec.ProjectRecord(project).events(task=task)]
    assert "turn_unchecked" in kinds and "report_returned" not in kinds


@pytest.mark.parametrize("damaged", [False, True])
def test_mcp_export_skips_expired_entries_of_a_file_still_in_use(repo, accepted_cloud_dialog, damaged):
    """s17a#3 through g6_workflow_export: an entry past its period in an active run file is not exported,
    while the fresh entry of the same file is; damaged annotations (R3-C1) do not erase it."""
    from g6.mcp import build_server

    accepted_cloud_dialog(rec.workflow_source(rec.project_id(repo)), "openai:codex", text="workflow record")
    project, task = adapters.identities(repo, TASK_TEXT)
    record = rec.ProjectRecord(project)
    run = record.start_run(task, "tool_calls", "calls", baseline_sha256="", at=_ago(300),
                           extra={"reason": "PRIVATE_EXPIRED_OPENING"})

    def call_event(native, days, tool):
        return rec.Event(project=project, task=task, run=run, kind="tool_call",
                         event_id=rec.event_id(run, "tool_call", native), at=_ago(days),
                         provenance="host_observed", sources=(rec.workflow_source(project),),
                         baseline_sha256="", artifact_sha256="", data={"tool": tool, "args_sha256": "b" * 64,
                                                                       "seconds": 0.5})

    old, fresh = call_event("old", 200, "PRIVATE_EXPIRED_BODY"), call_event("fresh", 0, "fresh_tool")
    assert record.append(old) and record.append(fresh)
    assert record.run_chain(task, run).path.is_file()
    if damaged:
        record.annotation_chain(task).path.write_text("not JSON\n", encoding="utf-8")

    reply = call(build_server(), "g6_workflow_export", {"repo": str(repo)})
    assert reply["ok"] is True, reply
    result = reply["result"]
    assert result["status"] == "written" and result["events"] == 1 and result["runs"] == 1, result
    inspection = Path(result["file"])
    body = json.loads(inspection.read_text(encoding="utf-8"))
    observed = [row["event_id"] for t in body["tasks"] for r in t["runs"] for row in r["observed"]]
    assert observed == [fresh.event_id]
    assert body["tasks"][0].get("missing") == (["annotations"] if damaged else None)
    text = inspection.read_text(encoding="utf-8") + inspection.with_name(policy.RECORD_MD).read_text(encoding="utf-8")
    assert "PRIVATE_EXPIRED_BODY" not in text and "PRIVATE_EXPIRED_OPENING" not in text
    assert record.run_chain(task, run).path.is_file()    # the file in use stays whole on disk under policy v6
