"""Review 2 candidates and controls; never substitute fixtures to bypass sandbox limits.

All data is synthetic. No repository creation, host program, network or model is used.
An assertion below is a candidate, not a reproduced finding until pytest executes it.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from g6.harness.workflow import adapters, evidence, lifecycle, policy, record as rec, view
from g6.harness.workflow.decisions import Decisions
from g6.harness.workflow.feedback import FeedbackStore
from g6.harness.workflow.friction import friction

PROJECT, TASK = "1" * 64, "2" * 64


def stamp(days=0):
    return rec.format_time(datetime.now(UTC) - timedelta(days=days))


def row(run, kind, native, *, days=0, provenance="host_observed", **data):
    return rec.Event(project=PROJECT, task=TASK, run=run, kind=kind,
                     event_id=rec.event_id(run, kind, native), at=stamp(days), provenance=provenance,
                     sources=(rec.workflow_source(PROJECT),), baseline_sha256="", artifact_sha256="", data=data)


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv(policy.RECORD_ENV, "on")
    monkeypatch.setattr(adapters, "identities", lambda *_: (PROJECT, TASK))
    monkeypatch.setattr(adapters, "project_id", lambda *_: PROJECT)
    monkeypatch.setattr(adapters, "_started", {})
    return rec.ProjectRecord(PROJECT)


def begin(record, *, days=0, kind="tool_calls", origin="calls", **extra):
    return record.start_run(TASK, kind, origin, baseline_sha256="", at=stamp(days), extra=extra)


def build(monkeypatch):
    monkeypatch.setattr(view, "level", lambda: "narrow")
    monkeypatch.setattr(view, "shared", lambda *_: True)
    return view.build(PROJECT, TASK, provider="openai:codex")


def noted_call(record, *, days=0):
    run = begin(record, days=days)
    call = row(run, "tool_call", "call", days=days, tool="synthetic", args_sha256="a" * 64, seconds=0.25)
    assert record.append(call)
    note = row(run, "annotation", "note", provenance="attributed_label",
               target=call.event_id, note="fresh correction", by="Fixture")
    assert record.annotate(note)
    return run, call, note


def test_unreadable_annotations_do_not_erase_readable_run_measurements(record, monkeypatch):
    """R2-C1: runs() now makes all event reads depend on the annotation chain."""
    run, call, _ = noted_call(record)
    # Damage only this fixture's annotation copy; the run chain remains valid and measured.
    record.annotation_chain(TASK).path.write_text("not JSON\n", encoding="utf-8")
    assert call in record._read(record.run_chain(TASK, run))
    built = build(monkeypatch)
    assert built["friction"]["tool_calls"] == 1, "annotation damage erased a separately readable measured call"
    assert built["friction"]["active_g6_seconds"] == 0.25


def test_control_readable_annotations_keep_run_measurements(record, monkeypatch):
    noted_call(record)
    built = build(monkeypatch)
    assert built["friction"]["tool_calls"] == 1
    assert built["friction"]["active_g6_seconds"] == 0.25


def corrections(record, entry):
    (record.root / policy.CORRECTIONS).write_text(json.dumps({
        "schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [entry]}), encoding="utf-8")


def feedback_replay(record, days):
    store = FeedbackStore(PROJECT)
    store.opt("out", by="Fixture", at=stamp(days), via="corrections")
    store.unsolicited(TASK, "fresh feedback keeps the file active", relayed_by="Fixture", at=stamp())
    corrections(record, {"action": "feedback", "choice": "out", "by": "Fixture"})
    before = store._chain.path.read_bytes()
    assert store.opted_in()[0] is False
    assert lifecycle.expire(PROJECT)["status"] == "nothing"
    result = lifecycle.apply_corrections(PROJECT)
    return before, store._chain.path.read_bytes(), result


def test_expired_feedback_choice_replay_remains_idempotent(record):
    """R2-C2a: _feedback_choice still uses the newly filtered public reader."""
    before, after, result = feedback_replay(record, 300)
    assert result["applied"] == 0 and result["already"] == 1, result
    assert after == before, "reapplying an unchanged correction renewed an expired preference entry"


def test_control_recent_feedback_choice_replay_is_idempotent(record):
    before, after, result = feedback_replay(record, 1)
    assert result["applied"] == 0 and result["already"] == 1
    assert after == before


def decision_replay(record, days):
    run = begin(record)
    intervention = "a" * 64
    assert record.append(row(run, "suggestion_displayed", "shown", intervention=intervention))
    store = Decisions(PROJECT)
    store.record(intervention, "dismissed", task=TASK, by="Fixture", at=stamp(days))
    store.record("b" * 64, "dismissed", task=TASK, by="Fixture", at=stamp())
    corrections(record, {"action": "decision", "intervention": intervention,
                         "decision": "dismissed", "task": TASK, "by": "Fixture"})
    path = store._chain(TASK, "task").path
    before = path.read_bytes()
    assert lifecycle.expire(PROJECT)["status"] == "nothing"
    result = lifecycle.apply_corrections(PROJECT)
    return before, path.read_bytes(), result


def test_expired_decision_correction_replay_does_not_renew_dismissal(record):
    """R2-C2b: _decision still uses held(), so unchanged corrections can re-dismiss."""
    before, after, result = decision_replay(record, 400)
    assert result["applied"] == 0 and result["already"] == 1, result
    assert after == before, "unchanged corrections renewed an expired dismissal"
    assert Decisions(PROJECT).standing("a" * 64, task=TASK, now=datetime.now(UTC), outcome_sha256="")[0] == "reopened"


def test_control_recent_decision_correction_replay_is_idempotent(record):
    before, after, result = decision_replay(record, 1)
    assert result["applied"] == 0 and result["already"] == 1
    assert after == before


def export_reply(record, monkeypatch, days):
    from g6.mcp import workflow

    run, call, note = noted_call(record, days=days)
    monkeypatch.setattr(workflow, "_project", lambda _: PROJECT)
    monkeypatch.setattr(workflow, "_self_changes", lambda _: [])
    # Keep the actual local export and reply envelope; avoid unrelated self-change data reads.
    result = workflow.export("unused")["result"]
    inspection = json.loads((record.root / policy.INSPECTION).read_text(encoding="utf-8"))
    runs = inspection["tasks"][0]["runs"]
    assert [r["run"] for r in runs] == [run]
    assert note.event_id in json.dumps(runs)
    if days > 180:
        # LEAD NOTE 2026-12-03 (ruling WF2-C3c): the retained note is a correction OF the expired call, so its
        # own data.target names that call's event id, and line 150 rightly requires the note to survive. What
        # retention hides is the expired event itself, which would appear among the run's observed events; that is
        # what this checks. A note's reference to the id it corrects is not the expired body.
        assert call.event_id not in json.dumps([r["observed"] for r in runs])
    return result


def test_export_reply_counts_retained_annotation_run_shell(record, monkeypatch):
    """R2-C3: the export lists a retained shell but the reply counts event-bearing runs only."""
    result = export_reply(record, monkeypatch, 300)
    assert result["runs"] == 1, "reply says zero runs while its inspection lists the retained run"


def test_control_export_reply_counts_recent_run(record, monkeypatch):
    assert export_reply(record, monkeypatch, 1)["runs"] == 1


def measured_review(record, days):
    run = begin(record, days=days, kind="review_job", origin="job")
    assert record.append(row(run, "review_finished", "finished", outcome="supported_within_scope",
                             review_seconds=0.25, model_calls=0))
    assert record.append(row(run, "report_returned", "report", run_seconds=60.0))
    return friction(adapters.task_view(PROJECT, TASK))


def test_retention_keeps_measured_wall_span_without_visible_opening(record):
    """R2-C4: retained measured reports are ignored when the opening ages out."""
    cost = measured_review(record, 300)
    assert cost.active_g6_seconds == 0.25 and cost.provider_calls == 0
    assert cost.wall_seconds == 60.0, "a retained measured run_seconds became not measured"
    assert "wall_seconds" not in cost.missing


def test_control_visible_opening_keeps_measured_wall_span(record):
    cost = measured_review(record, 1)
    assert cost.wall_seconds == 60.0 and cost.wait_seconds == 59.75


def test_control_corrupt_expired_prefix_is_still_rejected(record):
    """Filtering must never weaken raw chain validation, including an expired prefix."""
    run = begin(record, days=300)
    assert record.append(row(run, "tool_call", "fresh", tool="synthetic", seconds=0.25))
    path = record.run_chain(TASK, run).path
    lines = path.read_text(encoding="utf-8").splitlines()
    first = json.loads(lines[0])
    first["body"]["data"]["origin_sha256"] = "f" * 64
    lines[0] = json.dumps(first)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(rec.RecordUnreadable):
        record.events(task=TASK)


def test_control_opening_binding_recovers_identity_without_its_body(record):
    run = begin(record, days=300, kind="review_job", origin="job", reason="expired-opening-label")
    assert record.append(row(run, "review_finished", "fresh", outcome="supported_within_scope", model_calls=0))
    opening = record._read(record.run_chain(TASK, run))[0]
    held = evidence.read("unused", "task", origin_kind="review_job", origin_id="job")
    assert held["selected_run"] == run
    assert opening.event_id not in json.dumps(held)
    assert "expired-opening-label" not in json.dumps(held)


def test_empty_run_chain_does_not_hide_unexpired_annotation(record):
    """R2-C5: an empty accepted run file suppresses a shell that an absent file would keep."""
    run, _, note = noted_call(record, days=300)
    # Run chains have no kept head: an empty prefix loses observations, not the independent correction.
    record.run_chain(TASK, run).path.write_text("", encoding="utf-8")
    assert record._read(record.run_chain(TASK, run)) == ()
    assert record.annotations(TASK) == (note,)
    shown = lifecycle.export(PROJECT).read_text(encoding="utf-8")
    assert note.event_id in shown, "an empty run file hides a retained annotation from inspection"


def test_control_removed_run_chain_keeps_unexpired_annotation(record):
    run, _, note = noted_call(record, days=300)
    assert lifecycle.expire(PROJECT)["status"] == "expired"
    assert not record.run_chain(TASK, run).path.exists()
    shown = lifecycle.export(PROJECT).read_text(encoding="utf-8")
    assert note.event_id in shown
