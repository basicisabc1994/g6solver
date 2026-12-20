"""Outside-run candidates for limwf1; these are not confirmed findings.

The local run is blocked by pytest's owner-only basetemp directory. Keep the
normal pytest fixtures: do not replace their filesystem or permission behavior.
All inputs are synthetic, with no host programs, network or model calls.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from g6.harness import patch_report
from g6.harness.workflow import adapters, evidence, lifecycle, policy, record as rec, view
from g6.harness.workflow.decisions import Decisions
from g6.harness.workflow.feedback import FeedbackStore
from g6.harness.workflow.friction import friction

PROJECT, TASK, OTHER = "1" * 64, "2" * 64, "3" * 64


def stamp(days=0):
    return rec.format_time(datetime.now(UTC) - timedelta(days=days))


def row(run, kind, native, *, days=0, provenance="host_observed", **data):
    return rec.Event(project=PROJECT, task=TASK, run=run,
                     event_id=rec.event_id(run, kind, native), kind=kind, at=stamp(days),
                     provenance=provenance, sources=(rec.workflow_source(PROJECT),),
                     baseline_sha256="", artifact_sha256="", data=data)


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv(policy.RECORD_ENV, "on")
    monkeypatch.setattr(adapters, "identities", lambda repo, task: (PROJECT, OTHER if task == "other" else TASK))
    monkeypatch.setattr(adapters, "project_id", lambda repo: PROJECT)
    monkeypatch.setattr(adapters, "_started", {})
    return rec.ProjectRecord(PROJECT)


def begin(record, *, days=0, kind="tool_calls", origin="calls"):
    return record.start_run(TASK, kind, origin, baseline_sha256="", at=stamp(days))


def reports(record):
    return [e for e in record.events(task=TASK) if e.kind == "report_returned"]


def test_mcp_returned_report_is_recorded(record, tmp_path, monkeypatch):
    """C1: stepped's real _Step drops result['report'] before the new text gate."""
    from g6.harness import completion_hook, completion_loop
    from g6.mcp import workflow

    session = tmp_path / "session"
    session.mkdir()
    monkeypatch.setattr(completion_hook, "folder", lambda _: session)
    monkeypatch.setattr(completion_loop, "_load", lambda _: {"done": True, "ending": "clean"})
    monkeypatch.setattr(workflow, "_viewed", lambda result, *args, **kw: result)
    result = workflow.stepped(lambda *args: {"action": "stop", "ending": "clean", "report": "returned report"},
                              "unused", "task", "session")
    assert result["report"] == "returned report"
    assert len(reports(record)) == 1, "MCP returned report text without a report_returned event"


def test_control_hook_report_and_cross_process_replay(record, tmp_path, monkeypatch):
    from g6.harness.completion_loop import Step, STOP

    session = tmp_path / "hook-session"
    session.mkdir()
    step = Step(STOP, "returned report", ending="clean")
    assert adapters.observe_loop("unused", "task", session, {}, step, at=stamp()) == ""
    before = record.events()
    monkeypatch.setattr(adapters, "PROCESS", "second-process")
    assert adapters.observe_loop("unused", "task", session, {}, step, at=stamp()) == ""
    assert record.events() == before and len(reports(record)) == 1


def _card_run(record, days):
    run = begin(record, days=days, kind="review_job", origin="job")
    finished = row(run, "review_finished", "finished", checks_run=1, stated_checks=1,
                   outcome="supported_within_scope", model_calls=0, review_seconds=0.25)
    assert record.append(finished)
    held = evidence.read("unused", "task", origin_kind="review_job", origin_id="job")
    assert any(e["event_id"] == finished.event_id for e in held["events"])
    return run, held


def test_retention_preserves_card_run_identity(record):
    """C2: evidence.read selects origins using opening events filtered out by retention."""
    run, held = _card_run(record, 300)
    assert record.runs(TASK) == (run,)
    assert held["selected_run"] == run, "retained review loses its run selection when its opening ages out"
    assert patch_report.card({"workflow_evidence": held})["checked"]["runs"]


def test_control_recent_opening_selects_card_run(record):
    run, held = _card_run(record, 1)
    assert held["selected_run"] == run
    assert patch_report.card({"workflow_evidence": held})["checked"]["runs"]


def test_inspection_observation_survives_aged_opening(record):
    """C2b: observe_project also relies on a publicly visible opening event."""
    run = begin(record, days=300)
    assert record.append(row(run, "tool_call", "fresh", tool="synthetic", seconds=0.25))
    why = adapters.observe_project("unused", "inspection", "inspection-id", at=stamp())
    assert why == "", "a retained run exists but inspection says no run to count it against"
    assert friction(record.events(task=TASK)).inspections == 1


def test_control_inspection_with_recent_opening(record):
    begin(record, days=1)
    assert adapters.observe_project("unused", "inspection", "inspection-id", at=stamp()) == ""
    assert friction(record.events(task=TASK)).inspections == 1


def _annotated_export(record, days):
    run = begin(record, days=days)
    target = row(run, "tool_call", "target", days=days, tool="synthetic", seconds=0.25)
    assert record.append(target)
    note = row(run, "annotation", "note", provenance="attributed_label",
               target=target.event_id, note="fresh correction", by="Fixture")
    assert record.annotate(note)
    assert record.annotations(TASK) == (note,)
    return note, lifecycle.export(PROJECT)


def test_export_keeps_unexpired_annotation_of_expired_run(record):
    """C3: filtering all events drops a run and consequently its fresh derived notes."""
    note, path = _annotated_export(record, 300)
    assert note.event_id in path.read_text(encoding="utf-8"), "fresh annotation omitted from inspection.json"
    assert note.event_id in path.with_name(policy.RECORD_MD).read_text(encoding="utf-8")


def test_control_export_keeps_annotation_of_retained_run(record):
    note, path = _annotated_export(record, 1)
    assert note.event_id in path.read_text(encoding="utf-8")
    assert note.event_id in path.with_name(policy.RECORD_MD).read_text(encoding="utf-8")


def _view_with_question_store(record, monkeypatch, *, unreadable):
    from g6.harness import question_store as qs

    run = begin(record)
    assert record.append(row(run, "tool_call", "call", tool="synthetic", args_sha256="a" * 64, seconds=0.25))
    monkeypatch.setattr(view, "level", lambda: "narrow")
    monkeypatch.setattr(view, "shared", lambda *_: True)

    class Questions:
        def __init__(self, task):
            if unreadable:
                raise qs.StoreUnreadable("synthetic unreadable questions")

        def exists(self):
            return False

    monkeypatch.setattr(qs, "TaskQuestions", Questions)
    # Deliberately use real task_view, unlike the committed unreadable-store control.
    return view.build(PROJECT, TASK, provider="openai:codex")


def test_unreadable_questions_do_not_erase_measured_tool_cost(record, monkeypatch):
    """C4: the question exception discards separately readable recorded tool events."""
    built = _view_with_question_store(record, monkeypatch, unreadable=True)
    assert "questions" in built["missing"]
    assert built["friction"]["tool_calls"] == 1, "question failure erased an observed tool call"
    assert built["friction"]["active_g6_seconds"] == 0.25
    assert built["friction"]["questions"] is None


def test_control_readable_questions_keep_measured_tool_cost(record, monkeypatch):
    built = _view_with_question_store(record, monkeypatch, unreadable=False)
    assert built["friction"]["tool_calls"] == 1
    assert built["friction"]["active_g6_seconds"] == 0.25
    assert built["friction"]["questions"] == 0
    assert "questions" not in built["missing"]


def test_feedback_public_reader_hides_expired_entries(record):
    """C5a: feedback's public reader bypasses the new policy.retained helper."""
    store = FeedbackStore(PROJECT)
    old = store.unsolicited(TASK, "old synthetic feedback", relayed_by="Fixture", at=stamp(300))
    fresh = store.unsolicited(TASK, "fresh synthetic feedback", relayed_by="Fixture", at=stamp(1))
    shown = store.entries()
    assert any(e["id"] == fresh for e in shown)
    assert not any(e["id"] == old for e in shown), "expired feedback remains publicly readable in an active file"


def test_control_feedback_reader_keeps_unexpired_entry(record):
    store = FeedbackStore(PROJECT)
    fresh = store.unsolicited(TASK, "fresh synthetic feedback", relayed_by="Fixture", at=stamp(1))
    assert [e["id"] for e in store.entries()] == [fresh]


def test_decisions_public_reader_hides_expired_entries(record):
    """C5b: held() exposes old decisions even though standing() checks dismissals' ages."""
    store = Decisions(PROJECT)
    old = store.record("a" * 64, "dismissed", task=TASK, by="Fixture", at=stamp(400))
    fresh = store.record("b" * 64, "dismissed", task=TASK, by="Fixture", at=stamp(1))
    shown = store.held(task=TASK)
    assert any(e["intervention"] == "b" * 64 for e in shown)
    assert not any(e["intervention"] == "a" * 64 for e in shown), "expired decision remains publicly readable"
    assert old != fresh


def test_control_decisions_reader_keeps_unexpired_entry(record):
    store = Decisions(PROJECT)
    store.record("b" * 64, "dismissed", task=TASK, by="Fixture", at=stamp(1))
    assert [e["intervention"] for e in store.held(task=TASK)] == ["b" * 64]


@pytest.mark.parametrize("days, expected", [(0, 1), (300, 0)])
def test_control_other_task_cannot_establish_observation(record, days, expected):
    """No cross-task run coverage, and a retained event suffices without the opening."""
    run = begin(record, days=days)
    assert record.append(row(run, "tool_call", "fresh", tool="synthetic", seconds=0.25))
    assert friction(adapters.task_view(PROJECT, OTHER)).tool_calls is None
    own = friction(adapters.task_view(PROJECT, TASK))
    assert own.tool_calls == 1 and own.questions == 0 and own.approvals == 0
    assert len([e for e in record.events(task=TASK) if e.kind == "run_started"]) == expected


def test_export_snapshot_does_not_outlive_entry_retention(record):
    """C6: check strict 'any export' wording; exports also have their own 30-day period.

    This is a policy-interpretation candidate, not a proven contract defect.
    """
    moment = datetime.now(UTC)
    run = begin(record, days=179)
    old = row(run, "tool_call", "old", days=179, tool="synthetic", seconds=0.25)
    fresh = row(run, "tool_call", "fresh", tool="synthetic", seconds=0.25)
    assert record.append(old) and record.append(fresh)
    path = lifecycle.export(PROJECT, now=moment)
    assert old.event_id in path.read_text(encoding="utf-8")
    later = moment + timedelta(days=2)
    lifecycle.expire(PROJECT, now=later)
    assert old.event_id not in {e.event_id for e in record.events(now=later)}
    # Deleting/rebuilding the two snapshots are both acceptable strict-policy remedies.
    for shown in (path, path.with_name(policy.RECORD_MD)):
        assert not shown.exists() or old.event_id not in shown.read_text(encoding="utf-8"), \
            "a young export still shows an entry now past the event retention period"


def test_control_export_snapshot_keeps_unexpired_entries(record):
    run = begin(record, days=1)
    fresh = row(run, "tool_call", "fresh", days=1, tool="synthetic", seconds=0.25)
    assert record.append(fresh)
    path = lifecycle.export(PROJECT)
    assert fresh.event_id in path.read_text(encoding="utf-8")
    assert json.loads(path.read_text(encoding="utf-8"))["policy_version"] == "workflow-storage.v7"

# LEAD NOTE 2026-12-03: ruling WF1-C6 (known limit, snapshot reading of policy v6): an export is a snapshot dated when it was made and keeps its own 30-day life, so it can show an event for up to 30 days after that event expires. Stated in KNOWN_LIMITS.
# Each node below fails on purpose at this commit and is held strict, so it fails the run the moment it
# starts passing; the lead removes it then. Nothing else in this file is changed.
import pytest as _lead_pytest

_LEAD_KNOWN = {
    'test_export_snapshot_does_not_outlive_entry_retention': 'ruling WF1-C6 (known limit, snapshot reading of policy v6): an export is a snapshot dated when it was made and keeps its own 30-day life, so it can show an event for up to 30 days after that event expires. Stated in KNOWN_LIMITS.',
}


@_lead_pytest.fixture(autouse=True)
def _lead_known_until_repaired(request):
    reason = _LEAD_KNOWN.get(request.node.name)
    if reason:
        request.applymarker(_lead_pytest.mark.xfail(strict=True, reason=reason))
