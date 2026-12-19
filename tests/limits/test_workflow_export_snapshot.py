# SPDX-License-Identifier: Apache-2.0
"""The export reply describes the written snapshot even if another writer adds an event."""
from __future__ import annotations

import json

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow import record as rec
from tests.workflow.kit import PROJECT, TASK, event, started


def test_export_reply_uses_written_snapshot(tmp_path, monkeypatch):
    from g6.mcp import workflow

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv(policy.RECORD_ENV, "on")
    record = rec.ProjectRecord(PROJECT)
    run = started(record)
    monkeypatch.setattr(workflow, "_project", lambda _: PROJECT)
    monkeypatch.setattr(workflow, "_self_changes", lambda _: [])
    monkeypatch.setattr(workflow.adapters, "observe_project", lambda *a, **kw: "")
    original = lifecycle.export

    def export_then_write(*args, **kwargs):
        path = original(*args, **kwargs)
        late_run = record.start_run(TASK, "review_job", "late", baseline_sha256="", at=rec.now())
        record.append(event(late_run, "review_finished", data={"checks_run": 1}))
        return path

    monkeypatch.setattr(lifecycle, "export", export_then_write)
    result = workflow.export("fixture")["result"]
    body = json.loads((record.root / policy.INSPECTION).read_text(encoding="utf-8"))
    assert result["status"] == "written"
    assert result["runs"] == 1 and body["tasks"][0]["runs"][0]["run"] == run
    assert result["events"] == sum(len(run["observed"]) for task in body["tasks"] for run in task["runs"])
    assert result["counts"]["review_calls"] == 0
