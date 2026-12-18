# SPDX-License-Identifier: Apache-2.0
"""Repair 2: independent measurements, retained run shells and correction replay."""
from __future__ import annotations

import json
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from g6.harness.workflow import adapters, lifecycle, policy, view
from g6.harness.workflow import record as rec
from g6.harness.workflow.decisions import Decisions
from g6.harness.workflow.feedback import FeedbackStore
from g6.harness.workflow.friction import friction

PROJECT, TASK = "1" * 64, "2" * 64


def stamp(days=0):
    return rec.format_time(datetime.now(UTC) - timedelta(days=days))


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv(policy.RECORD_ENV, "on")
    monkeypatch.setattr(adapters, "project_id", lambda _: PROJECT)
    return rec.ProjectRecord(PROJECT)


def begin(record, origin="review", *, days=0):
    return record.start_run(TASK, "review_job", origin, baseline_sha256="", at=stamp(days))


def row(run, kind, *, days=0, **data):
    return rec.Event(project=PROJECT, task=TASK, run=run, kind=kind, event_id=rec.event_id(run, kind, "fixture"),
                     at=stamp(days), provenance="host_observed", sources=(rec.workflow_source(PROJECT),),
                     baseline_sha256="", artifact_sha256="", data=data)


def noted(record, *, days=300):
    run = begin(record, days=days)
    call = row(run, "tool_call", days=days, seconds=0.25, args_sha256="a" * 64)
    record.append(call)
    note = replace(row(run, "annotation", target=call.event_id, note="retained correction", by="Fixture"),
                   provenance="attributed_label")
    record.annotate(note)
    return run, call, note


@pytest.mark.parametrize("damaged", [False, True])
def test_annotation_availability_is_separate_from_measured_events(record, monkeypatch, damaged):
    _, call, _ = noted(record, days=0)
    if damaged:
        record.annotation_chain(TASK).path.write_text("not JSON\n", encoding="utf-8")
    monkeypatch.setattr(view, "level", lambda: "narrow")
    monkeypatch.setattr(view, "shared", lambda *_: True)
    built = view.build(PROJECT, TASK, provider="openai:codex")
    assert built["friction"]["tool_calls"] == 1
    assert built["friction"]["active_g6_seconds"] == 0.25
    assert ("annotations" in built["missing"]) is damaged
    assert call in record.events(task=TASK)


@pytest.mark.parametrize("storage", ["present", "empty", "absent"])
def test_retained_note_has_the_same_shell_in_both_exports(record, storage):
    run, call, note = noted(record)
    path = record.run_chain(TASK, run).path
    if storage == "empty":
        path.write_text("", encoding="utf-8")
    elif storage == "absent":
        path.unlink()
    inspection = lifecycle.export(PROJECT)
    body = json.loads(inspection.read_text(encoding="utf-8"))
    assert body["tasks"][0]["runs"] == [{"run": run, "rounds": 0, "rework_rounds": 0,
                                        "observed": [], "derived": [lifecycle._shown(note)]}]
    for shown in (inspection, inspection.with_name(policy.RECORD_MD)):
        text = shown.read_text(encoding="utf-8")
        assert note.event_id in text
    assert call.event_id not in json.dumps(body["tasks"][0]["runs"][0]["observed"])


@pytest.mark.skipif(os.name != "nt", reason="Windows case-insensitive run names")
@pytest.mark.parametrize("storage", ["present", "empty"])
def test_case_changed_run_name_keeps_one_retained_annotation_shell(record, storage):
    run, _, note = noted(record)
    path = record.run_chain(TASK, run).path
    if storage == "empty":
        path.write_text("", encoding="utf-8")
    path.rename(path.with_name(path.name.upper()))
    assert record.runs(TASK) == (run.upper(),)
    inspection = lifecycle.export(PROJECT)
    body = json.loads(inspection.read_text(encoding="utf-8"))
    assert body["tasks"][0]["runs"] == [{"run": run.upper(), "rounds": 0, "rework_rounds": 0,
                                        "observed": [], "derived": [lifecycle._shown(note)]}]


def test_malformed_annotated_run_is_refused(record):
    run, _, _ = noted(record)
    record.run_chain(TASK, run).path.write_text("not JSON\n", encoding="utf-8")
    for read in (lambda: record.runs(TASK), lambda: record.events(task=TASK), lambda: lifecycle.export(PROJECT)):
        with pytest.raises(rec.RecordUnreadable):
            read()


@pytest.mark.parametrize("other_span", [None, 10.0])
def test_retained_report_counts_wall_time_only_when_all_required_spans_are_measured(record, other_span):
    run = begin(record, days=300)
    record.append(row(run, "report_returned", run_seconds=60.0))
    assert friction(record.events(task=TASK)).wall_seconds == 60.0
    other = begin(record, "second", days=300)
    record.append(row(other, "review_finished", outcome="supported_within_scope", review_seconds=0.25, model_calls=0))
    record.append(row(other, "report_returned", **({"run_seconds": other_span} if other_span is not None else {})))
    cost = friction(record.events(task=TASK))
    assert cost.wall_seconds == (None if other_span is None else 70.0)
    assert ("wall_seconds" in cost.missing) is (other_span is None)


@pytest.mark.parametrize("choice", ["feedback", "decision"])
@pytest.mark.parametrize("days", [1, 400])
def test_reapplying_corrections_does_not_renew_retained_raw_history(record, choice, days):
    if choice == "feedback":
        store = FeedbackStore(PROJECT)
        store.opt("out", by="Fixture", at=stamp(days), via="corrections")
        store.unsolicited(TASK, "fresh", relayed_by="Fixture", at=stamp())
        path = store._chain.path
        correction = {"action": "feedback", "choice": "out", "by": "Fixture"}
    else:
        run = begin(record)
        record.append(row(run, "suggestion_displayed", intervention="a" * 64))
        store = Decisions(PROJECT)
        store.record("a" * 64, "dismissed", task=TASK, by="Fixture", at=stamp(days))
        store.record("b" * 64, "dismissed", task=TASK, by="Fixture", at=stamp())
        path = store._chain(TASK, "task").path
        correction = {"action": "decision", "intervention": "a" * 64, "decision": "dismissed",
                      "task": TASK, "by": "Fixture"}
    (record.root / policy.CORRECTIONS).write_text(
        json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [correction]}), encoding="utf-8")
    before = path.read_bytes()
    for _ in range(2):
        result = lifecycle.apply_corrections(PROJECT)
        assert (result["applied"], result["already"]) == (0, 1)
        assert path.read_bytes() == before
    if choice == "decision" and days == 400:
        assert store.standing("a" * 64, task=TASK, now=datetime.now(UTC), outcome_sha256="")[0] == "reopened"


@pytest.mark.parametrize("days", [1, 300])
def test_export_reply_counts_listed_shells_and_keeps_observations_bound(record, monkeypatch, days):
    from g6.mcp import workflow

    run, _, _ = noted(record, days=days)
    monkeypatch.setattr(workflow, "_project", lambda _: PROJECT)
    monkeypatch.setattr(workflow, "_self_changes", lambda _: [])
    read_text = Path.read_text

    def no_inspection_read(path, *args, **kwargs):
        if path == record.root / policy.INSPECTION:
            raise PermissionError("the completed export cannot be reopened")
        return read_text(path, *args, **kwargs)

    with monkeypatch.context() as held:
        held.setattr(Path, "read_text", no_inspection_read)
        reply = workflow.export("fixture")["result"]
    assert reply["status"] == "written"
    inspection = json.loads((record.root / policy.INSPECTION).read_text(encoding="utf-8"))
    listed = inspection["tasks"][0]["runs"]
    assert reply["runs"] == len(listed) == 1
    assert reply["events"] == len(listed[0]["observed"])
    held = record._read(record.run_chain(TASK, run))
    assert any(e.kind == "inspection" for e in held) is (days == 1)
