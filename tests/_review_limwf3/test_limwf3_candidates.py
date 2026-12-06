"""Review 3 candidates, NOT reproduced findings until the normal pytest run executes.

Synthetic local records only. Retain the repository's ordinary filesystem fixtures;
do not bypass sandbox errors. The paired controls are also runtime-unverified here.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from g6.harness import patch_report
from g6.harness.workflow import adapters, evidence, lifecycle, policy, record as rec
from g6.harness.workflow.decisions import Decisions
from g6.harness.workflow.feedback import FeedbackStore
from g6.harness.workflow.friction import friction

PROJECT, TASK, INTERVENTION = "1" * 64, "2" * 64, "a" * 64


def stamp(days=0):
    return rec.format_time(datetime.now(UTC) - timedelta(days=days))


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv(policy.RECORD_ENV, "on")
    monkeypatch.setattr(adapters, "identities", lambda *_: (PROJECT, TASK))
    monkeypatch.setattr(adapters, "project_id", lambda *_: PROJECT)
    return rec.ProjectRecord(PROJECT)


def begin(record, origin="job", *, days=0, kind="review_job", **extra):
    return record.start_run(TASK, kind, origin, baseline_sha256="", at=stamp(days), extra=extra)


def row(run, kind, native="fixture", *, days=0, **data):
    return rec.Event(project=PROJECT, task=TASK, run=run, kind=kind,
                     event_id=rec.event_id(run, kind, native), at=stamp(days),
                     provenance="host_observed", sources=(rec.workflow_source(PROJECT),),
                     baseline_sha256="", artifact_sha256="", data=data)


def note(record, run, target, native="note"):
    value = replace(row(run, "annotation", native, target=target.event_id,
                        note="retained correction", by="Fixture"), provenance="attributed_label")
    assert record.annotate(value)
    return value


def card_with_annotations(record, *, damaged):
    run = begin(record, days=300, reason="PRIVATE_EXPIRED_OPENING")
    finished = row(run, "review_finished", outcome="supported_within_scope", checks_run=1,
                   stated_checks=1, model_calls=0, review_seconds=0.25)
    assert record.append(finished)
    note(record, run, finished)
    if damaged:
        record.annotation_chain(TASK).path.write_text("not JSON\n", encoding="utf-8")
    assert finished in record.events(task=TASK)
    held = evidence.read("unused", "task", origin_kind="review_job", origin_id="job")
    assert held.get("selected_run") == run, held
    assert any(e["event_id"] == finished.event_id for e in evidence.matched(held)), held
    assert patch_report.card({"workflow_evidence": held})["checked"]["runs"]
    assert "PRIVATE_EXPIRED_OPENING" not in json.dumps(held)


def test_card_keeps_checked_run_when_only_annotations_are_damaged(record):
    """R3-C1a: evidence.read's all-or-nothing catch still drops intact review evidence."""
    card_with_annotations(record, damaged=True)


def test_control_card_keeps_checked_run_with_readable_annotations(record):
    card_with_annotations(record, damaged=False)


def inspection_observation(record, *, damaged):
    run = begin(record, days=300)
    call = row(run, "tool_call", seconds=0.25, args_sha256="b" * 64)
    assert record.append(call)
    note(record, run, call)
    if damaged:
        record.annotation_chain(TASK).path.write_text("not JSON\n", encoding="utf-8")
    assert adapters.observe_project("unused", "inspection", "new-inspection", at=stamp()) == ""
    assert friction(record.events(task=TASK)).inspections == 1


def test_inspection_observation_keeps_valid_run_when_annotations_are_damaged(record):
    """R3-C1b: observe_project still discovers openings through annotation-dependent runs()."""
    inspection_observation(record, damaged=True)


def test_control_inspection_observation_with_readable_annotations(record):
    inspection_observation(record, damaged=False)


def resumed_unmeasured_span(record, days):
    pending = begin(record, "unfinished-loop", days=days, kind="loop_session")
    assert record.append(row(pending, "run_resumed", "restart", process="fixture-process"))
    measured = begin(record, "measured-review")
    assert record.append(row(measured, "report_returned", run_seconds=60.0))
    rows = record.events(task=TASK)
    assert any(e.run == pending and e.kind == "run_resumed" for e in rows)
    result = friction(rows)
    assert result.wall_seconds is None, result
    assert "wall_seconds" in result.missing


def test_retained_resume_of_unmeasured_run_prevents_partial_wall_total(record):
    """R3-C2: resumed spans are omitted from the post-opening-expiry set of required runs."""
    resumed_unmeasured_span(record, 300)


def test_control_visible_unmeasured_run_prevents_partial_wall_total(record):
    resumed_unmeasured_span(record, 1)


def corrections(record, rows):
    record.root.mkdir(parents=True, exist_ok=True)
    (record.root / policy.CORRECTIONS).write_text(json.dumps({
        "schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": rows}), encoding="utf-8")


def apply_elsewhere():
    """A fresh Python process, inheriting this test's synthetic G6_HOME; no host/model program."""
    code = ("import json; from g6.harness.workflow.lifecycle import apply_corrections; "
            f"print(json.dumps(apply_corrections({PROJECT!r})))")
    result = subprocess.run([sys.executable, "-X", "utf8", "-c", code],
                            env=dict(os.environ), capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def choice_row(choice):
    return {"action": "feedback", "choice": choice, "by": "Fixture"}


def decision_row(choice):
    return {"action": "decision", "intervention": INTERVENTION, "decision": choice,
            "task": TASK, "by": "Fixture"}


def shown(record):
    run = begin(record)
    assert record.append(row(run, "suggestion_displayed", intervention=INTERVENTION))


def feedback_sequence(record, rows):
    corrections(record, rows)
    first = lifecycle.apply_corrections(PROJECT, now=datetime.now(UTC) - timedelta(seconds=10))
    assert first["applied"] == len(rows), first
    path = FeedbackStore(PROJECT)._chain.path
    before = path.read_bytes()
    result = apply_elsewhere()
    assert (result["applied"], result["already"]) == (0, len(rows)), result
    assert path.read_bytes() == before


def test_multiline_feedback_file_replay_is_idempotent_across_processes(record):
    """R3-C3a: latest-choice comparison replays both rows of an unchanged in/out file."""
    feedback_sequence(record, [choice_row("in"), choice_row("out")])


def test_control_single_feedback_row_replay_across_processes(record):
    feedback_sequence(record, [choice_row("out")])


def decision_sequence(record, rows):
    shown(record)
    corrections(record, rows)
    first = lifecycle.apply_corrections(PROJECT, now=datetime.now(UTC) - timedelta(seconds=10))
    assert first["applied"] == len(rows), first
    path = Decisions(PROJECT)._chain(TASK, "task").path
    before = path.read_bytes()
    result = apply_elsewhere()
    assert (result["applied"], result["already"]) == (0, len(rows)), result
    assert path.read_bytes() == before


def test_multiline_decision_file_replay_is_idempotent_across_processes(record):
    """R3-C3b: dismissed/reopened rows are both written again on identical-file replay."""
    decision_sequence(record, [decision_row("dismissed"), decision_row("reopened")])


def test_control_single_decision_row_replay_across_processes(record):
    decision_sequence(record, [decision_row("dismissed")])


def feedback_after_expiry(record, *, keep_chain):
    corrections(record, [choice_row("out")])
    old = datetime.now(UTC) - timedelta(days=300)
    assert lifecycle.apply_corrections(PROJECT, now=old)["applied"] == 1
    store = FeedbackStore(PROJECT)
    if keep_chain:
        store.unsolicited(TASK, "keeps raw history active", relayed_by="Fixture", at=stamp())
    lifecycle.expire(PROJECT)
    assert store._chain.path.exists() is keep_chain
    result = apply_elsewhere()
    assert (result["applied"], result["already"]) == (0, 1), result


def test_feedback_file_replay_after_whole_store_expiry_adds_nothing(record):
    """R3-C4a: whole-file expiry removes the history the replay guard relies on."""
    feedback_after_expiry(record, keep_chain=False)


def test_control_feedback_file_replay_after_entry_expiry_adds_nothing(record):
    feedback_after_expiry(record, keep_chain=True)


def decision_after_expiry(record, *, keep_chain):
    # Keep a current display for this intervention: it remains a valid correction target.
    shown(record)
    corrections(record, [decision_row("dismissed")])
    old = datetime.now(UTC) - timedelta(days=400)
    assert lifecycle.apply_corrections(PROJECT, now=old)["applied"] == 1
    store = Decisions(PROJECT)
    if keep_chain:
        store.record("b" * 64, "dismissed", task=TASK, by="Fixture", at=stamp())
    lifecycle.expire(PROJECT)
    path = store._chain(TASK, "task").path
    assert path.exists() is keep_chain
    assert store.standing(INTERVENTION, task=TASK, now=datetime.now(UTC), outcome_sha256="")[0] != "suppressed"
    result = apply_elsewhere()
    assert (result["applied"], result["already"]) == (0, 1), result
    assert store.standing(INTERVENTION, task=TASK, now=datetime.now(UTC), outcome_sha256="")[0] != "suppressed"


def test_decision_file_replay_after_whole_store_expiry_does_not_redismiss(record):
    """R3-C4b: same corrections file can renew an expired, wholly removed dismissal."""
    decision_after_expiry(record, keep_chain=False)


def test_control_decision_file_replay_with_retained_raw_history(record):
    decision_after_expiry(record, keep_chain=True)


def export_interleaving(record, monkeypatch, *, late_shell):
    from g6.mcp import workflow

    run = begin(record)
    old_run = begin(record, "old-run", days=300, kind="tool_calls")
    old = row(old_run, "tool_call", days=300, tool="PRIVATE_EXPIRED_BODY")
    assert record.append(old)
    monkeypatch.setattr(workflow, "_project", lambda _: PROJECT)
    monkeypatch.setattr(workflow, "_self_changes", lambda _: [])
    original_export = lifecycle.export

    def exported(*args, **kwargs):
        path = original_export(*args, **kwargs)
        if late_shell:
            # Model a second writer acquiring its annotation lock after export releases its lock.
            note(record, old_run, old, native="concurrent-note")
        return path

    monkeypatch.setattr(lifecycle, "export", exported)
    result = workflow.export("fixture")["result"]
    inspection = json.loads((record.root / policy.INSPECTION).read_text(encoding="utf-8"))
    identities = {(task["task"], run["run"]) for task in inspection["tasks"] for run in task["runs"]}
    assert identities == {(TASK, run)}
    assert result["status"] == "written"
    assert result["runs"] == len(identities), result


def test_export_reply_counts_snapshot_when_annotation_arrives_after_write(record, monkeypatch):
    """R3-C5: rereading mutable annotations can count a shell absent from the written snapshot."""
    export_interleaving(record, monkeypatch, late_shell=True)


def test_control_export_reply_without_interleaved_annotation(record, monkeypatch):
    export_interleaving(record, monkeypatch, late_shell=False)


def test_control_retained_note_reference_does_not_publish_expired_body(record):
    """Strengthen WF2-C3c with private body markers, keeping the permitted note.target reference."""
    run = begin(record, days=300, kind="tool_calls", reason="PRIVATE_EXPIRED_OPENING")
    old = row(run, "tool_call", days=300, tool="PRIVATE_EXPIRED_BODY")
    assert record.append(old)
    retained = note(record, run, old)
    path = lifecycle.export(PROJECT)
    inspection = json.loads(path.read_text(encoding="utf-8"))
    shell = inspection["tasks"][0]["runs"][0]
    assert shell["observed"] == []
    assert shell["derived"][0]["data"]["target"] == old.event_id
    for file in (path, path.with_name(policy.RECORD_MD)):
        text = file.read_text(encoding="utf-8")
        assert retained.event_id in text
        assert "PRIVATE_EXPIRED_BODY" not in text
        assert "PRIVATE_EXPIRED_OPENING" not in text
