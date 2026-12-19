# SPDX-License-Identifier: Apache-2.0
"""Annotation damage with an expired opening must preserve measured evidence on every surface."""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from g6.harness import patch_report
from g6.harness.workflow import adapters, evidence, lifecycle, policy
from g6.harness.workflow import record as rec

PROJECT, TASK = "1" * 64, "2" * 64


@pytest.mark.parametrize("damaged", [False, True])
def test_annotations_do_not_erase_observations(tmp_path, monkeypatch, damaged):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv(policy.RECORD_ENV, "on")
    monkeypatch.setattr(adapters, "identities", lambda *_: (PROJECT, TASK))
    monkeypatch.setattr(adapters, "project_id", lambda *_: PROJECT)
    record = rec.ProjectRecord(PROJECT)
    run = record.start_run(TASK, "review_job", "job", baseline_sha256="",
                           at=rec.format_time(datetime.now(UTC) - timedelta(days=300)),
                           extra={"reason": "PRIVATE_EXPIRED_OPENING"})
    finished = rec.Event(project=PROJECT, task=TASK, run=run, kind="review_finished",
                         event_id=rec.event_id(run, "review_finished", "finished"), at=rec.now(),
                         provenance="host_observed", sources=(rec.workflow_source(PROJECT),),
                         baseline_sha256="", artifact_sha256="",
                         data={"outcome": "supported_within_scope", "checks_run": 1, "stated_checks": 1,
                               "model_calls": 0, "review_seconds": 0.25})
    record.append(finished)
    record.annotate(replace(finished, kind="annotation", event_id=rec.event_id(run, "annotation", "note"),
                            provenance="attributed_label",
                            data={"target": finished.event_id, "note": "a label", "by": "Fixture"}))
    if damaged:
        record.annotation_chain(TASK).path.write_text("not JSON\n", encoding="utf-8")
    held = evidence.read("fixture", "task", origin_kind="review_job", origin_id="job")
    assert held["selected_run"] == run
    assert finished.to_body() in evidence.matched(held)
    assert patch_report.card({"workflow_evidence": held})["checked"]["runs"]
    assert ("annotations" in held.get("missing", [])) is damaged
    assert adapters.observe_project("fixture", "inspection", "inspection", at=rec.now()) == ""
    assert any(e.kind == "inspection" for e in record.events(task=TASK))
    path = lifecycle.export(PROJECT)
    inspection = json.loads(path.read_text(encoding="utf-8"))
    assert inspection["tasks"][0]["runs"][0]["observed"][0]["event_id"] == finished.event_id
    assert ("annotations" in inspection["tasks"][0].get("missing", [])) is damaged
    text = path.with_name(policy.RECORD_MD).read_text(encoding="utf-8")
    assert "1 finished MCP review calls" in text
    assert ("Annotations could not be read" in text) is damaged
    assert "PRIVATE_EXPIRED_OPENING" not in json.dumps(held) + json.dumps(inspection) + text
    if damaged:
        with pytest.raises(rec.RecordUnreadable):
            record.annotations(TASK)
    record.run_chain(TASK, run).path.write_text("not JSON\n", encoding="utf-8")
    assert evidence.read("fixture", "task")["status"] == "unavailable"
    with pytest.raises(rec.RecordUnreadable):
        lifecycle.export(PROJECT)
