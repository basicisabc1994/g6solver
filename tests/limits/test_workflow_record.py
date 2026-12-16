# SPDX-License-Identifier: Apache-2.0
"""Regression lane for review-s17a findings 3 through 6, with observed controls."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from g6.harness.workflow import adapters, lifecycle, policy, record_md, view
from g6.harness.workflow import record as rec
from g6.harness.workflow.friction import friction
from tests.workflow.kit import PROJECT, TASK, event, sha


@pytest.mark.parametrize("replay", ["", "ended", "changed"])
def test_real_mcp_loop_boundary_records_only_new_reports(record, tmp_path, monkeypatch, replay):
    from contextlib import nullcontext

    from g6.harness import completion_hook, completion_loop
    from g6.mcp import review_loop, workflow

    session = tmp_path / "mcp-session"
    state = {"done": True, "ending": "clean", "ended_patch": "a" * 64}
    monkeypatch.setattr(completion_hook, "folder", lambda _: session)
    monkeypatch.setattr(completion_loop, "_held", lambda _: nullcontext())
    monkeypatch.setattr(review_loop, "_asked", lambda *args: {"repo": str(tmp_path), "task": "task", "base": "HEAD"})
    monkeypatch.setattr(completion_loop, "_load", lambda _, **__: state)
    monkeypatch.setattr(completion_loop, "read_report", lambda *_: "saved report")
    monkeypatch.setattr(completion_loop, "_patch_now", lambda *_: ("b" if replay == "changed" else "a") * 64)
    monkeypatch.setattr(workflow, "_viewed", lambda result, *args, **kw: result)
    monkeypatch.setattr(adapters, "identities", lambda *_: (PROJECT, TASK))
    monkeypatch.setattr(completion_loop, "advance", lambda *args, **kw:
                        completion_loop.Step("stop", "new report", ending="clean"))
    result = workflow.stepped(review_loop._step, str(tmp_path), "task", "session")
    assert result["report"] == "new report"
    before = record.events()
    assert len([e for e in before if e.kind == "report_returned"]) == 1
    if replay:
        monkeypatch.setattr(adapters, "PROCESS", "restarted-process")
        monkeypatch.setattr(completion_loop, "advance", lambda *args, **kw:
                            completion_loop.Step("stop", note=completion_loop.ALREADY_ENDED, ending="clean"))
        result = workflow.stepped(review_loop._step, str(tmp_path), "task", "session")
        assert "saved report" in result["report"]
        assert record.events() == before


def test_fresh_annotation_keeps_export_shell_after_expiry(record):
    run = record.start_run(TASK, "tool_calls", "calls", baseline_sha256="", at=stamp(300))
    target = observation(run, "tool_call", "old", 300, tool="synthetic")
    assert record.append(target)
    note = rec.Event(project=PROJECT, task=TASK, run=run, kind="annotation", at=stamp(),
                     event_id=rec.event_id(run, "annotation", "fresh"), provenance="attributed_label",
                     sources=(rec.workflow_source(PROJECT),), baseline_sha256="", artifact_sha256="",
                     data={"target": target.event_id, "note": "fresh correction", "by": "Fixture"})
    assert record.annotate(note)
    lifecycle.expire(PROJECT)
    assert record.runs(TASK) == (run,) and record.events(task=TASK) == ()
    path = lifecycle.export(PROJECT)
    body = json.loads(path.read_text(encoding="utf-8"))
    shell = body["tasks"][0]["runs"][0]
    assert shell["observed"] == [] and shell["derived"][0]["event_id"] == note.event_id
    assert note.event_id in path.with_name(policy.RECORD_MD).read_text(encoding="utf-8")


def test_expired_feedback_opt_out_still_stands(record, monkeypatch):
    from g6.harness.workflow.feedback import FeedbackStore, OPT_IN_ENV

    store = FeedbackStore(PROJECT)
    store.opt("out", by="Fixture", at=stamp(300), via="fixture")
    fresh = store.unsolicited(TASK, "fresh feedback", relayed_by="Fixture", at=stamp())
    monkeypatch.setenv(OPT_IN_ENV, "on")
    assert [e["id"] for e in store.entries()] == [fresh]
    assert store.opted_in() == (False, "the person opted out of the feedback question")


def test_expired_decision_still_explains_reopening(record):
    from g6.harness.workflow.decisions import Decisions, REASONS

    store = Decisions(PROJECT)
    store.record("a" * 64, "dismissed", task=TASK, by="Fixture", at=stamp(400))
    store.record("b" * 64, "dismissed", task=TASK, by="Fixture", at=stamp())
    assert [e["intervention"] for e in store.held(task=TASK)] == ["b" * 64]
    assert store.standing("a" * 64, task=TASK, now=datetime.now(UTC), outcome_sha256="") == (
        "reopened", REASONS["record_expired"])


def stamp(days=0):
    return rec.format_time(datetime.now(UTC) - timedelta(days=days))


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv(policy.RECORD_ENV, "on")
    return rec.ProjectRecord(PROJECT)


def observation(run, kind, native, days=0, **data):
    from dataclasses import replace

    return replace(event(run, kind, native, data=data), at=stamp(days))


def mixed(record):
    run = record.start_run(TASK, "tool_calls", "calls", baseline_sha256="", at=stamp(300))
    old = observation(run, "tool_call", "old", 300, tool="old")
    fresh = observation(run, "tool_call", "fresh", 1, tool="fresh")
    assert record.append(old) and record.append(fresh)
    return run, old, fresh


def test_retention_readers_skip_old_entries_and_keep_fresh_control(record):
    run, old, fresh = mixed(record)
    assert record.events(task=TASK, run=run) == (fresh,)
    assert friction(adapters.task_view(PROJECT, TASK)).tool_calls == 1
    path = lifecycle.export(PROJECT)
    shown = path.read_text(encoding="utf-8")
    assert old.event_id not in shown and fresh.event_id in shown
    assert json.loads(shown)["tasks"][0]["runs"][0]["observed"][0]["event_id"] == fresh.event_id
    assert record_md.counts(record.events())["events"] == 1
    readable = (record.root / policy.RECORD_MD).read_text(encoding="utf-8")
    assert old.event_id not in readable and fresh.event_id in readable


def test_expiry_keeps_active_file_and_run_identity_while_reads_hide_old_entries(record):
    run, old, fresh = mixed(record)
    before = record.run_chain(TASK, run).path.read_bytes()
    assert lifecycle.expire(PROJECT)["status"] == "nothing"
    raw = record.run_chain(TASK, run).path.read_text(encoding="utf-8")
    assert old.event_id in raw and fresh.event_id in raw
    assert record.run_chain(TASK, run).path.read_bytes() == before
    assert record.events(task=TASK, run=run) == (fresh,)
    assert record.start_run(TASK, "tool_calls", "calls", baseline_sha256="", at=stamp()) == run
    assert record.append(observation(run, "tool_call", "later", tool="later"))
    assert len(record.events(task=TASK)) == 2
    assert lifecycle.expire(PROJECT)["status"] == "nothing"


def test_retention_hides_old_annotations_without_pruning_active_files(record):
    run, old, fresh = mixed(record)
    old_note = observation(run, "annotation", "old-note", 300, target=fresh.event_id, note="old", by="Fixture")
    fresh_note = observation(run, "annotation", "fresh-note", 1, target=fresh.event_id, note="fresh", by="Fixture")
    from dataclasses import replace

    assert record.annotate(replace(old_note, provenance="attributed_label"))
    assert record.annotate(replace(fresh_note, provenance="attributed_label"))
    assert [e.event_id for e in record.annotations(TASK)] == [fresh_note.event_id]
    assert lifecycle.expire(PROJECT)["status"] == "nothing"
    raw = record.annotation_chain(TASK).path.read_text(encoding="utf-8")
    assert old_note.event_id in raw and fresh_note.event_id in raw
    path = lifecycle.export(PROJECT)
    shown = path.read_text(encoding="utf-8")
    assert old_note.event_id not in shown and fresh_note.event_id in shown


def test_receipt_reader_hides_old_rows_and_keeps_fresh_control(record):
    moment = datetime.now(UTC)
    old = lifecycle._receipt(record, "run", "old", 1, moment - timedelta(days=400), "expired")
    fresh = lifecycle._receipt(record, "run", "fresh", 1, moment, "expired")
    assert lifecycle.receipts(PROJECT) == (fresh,)
    raw = (record.root / policy.RECEIPTS).read_text(encoding="utf-8")
    assert old["scope_id_sha256"] in raw and fresh["scope_id_sha256"] in raw


@pytest.fixture
def loop(record, tmp_path, monkeypatch):
    monkeypatch.setattr(adapters, "identities", lambda repo, task: (PROJECT, TASK))
    monkeypatch.setattr(adapters, "_started", {})
    session = tmp_path / "session"
    session.mkdir()
    return session


def step(text="", ending="clean"):
    return SimpleNamespace(action="stop", ending=ending, code="", text=text)


def test_unmeasured_first_step_and_later_steps_never_report_a_partial_span(record, loop, monkeypatch):
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(adapters.time, "monotonic", lambda: clock.now)
    assert adapters.observe_loop("unused", "task", loop, {}, step("first report"), at=stamp()) == ""
    first = next(e for e in record.events() if e.kind == "report_returned")
    assert "run_seconds" not in first.data and "run_seconds" in first.missing
    clock.now += 60
    assert adapters.observe_loop("unused", "task", loop, {}, step("later report", "open"), at=stamp()) == ""
    assert all("run_seconds" not in e.data and "run_seconds" in e.missing
               for e in record.events() if e.kind == "report_returned")
    assert friction(record.events()).wall_seconds is None


def test_review_duration_measured_at_the_caller_is_kept(record, loop):
    assert adapters.observe_review("unused", "task", "job", {}, started_at=stamp(), finished_at=stamp(), seconds=60) == ""
    report = next(e for e in record.events() if e.kind == "report_returned")
    assert report.data["run_seconds"] == 60 and "run_seconds" not in report.missing


def test_provider_calls_unknown_without_a_measuring_event(record):
    run = record.start_run(TASK, "tool_calls", "calls", baseline_sha256="", at=stamp())
    record.append(observation(run, "tool_call", "call", tool="g6_review_patch", seconds=0.2))
    cost = friction(record.events())
    assert cost.provider_calls is None and "provider_calls" in cost.missing
    assert cost.tool_calls == 1 and cost.active_g6_seconds == 0.2


@pytest.mark.parametrize("has_run", [False, True])
def test_missing_counters_are_not_shown_as_zero(has_run):
    events = [observation("a" * 32, "run_started", "start", origin_kind="tool_calls")] if has_run else []
    cost = friction(events)
    for name in ("questions", "question_seconds", "approvals", "tool_calls", "tool_retries", "inspections",
                 "feedback_invitations"):
        if has_run:
            assert getattr(cost, name) == 0 and name not in cost.missing
        else:
            assert getattr(cost, name) is None and name in cost.missing
    assert cost.provider_calls is None and "provider_calls" in cost.missing
    line = next(s for s in view.block({"level": "narrow", "friction": cost.to_dict()}) if "own cost" in s)
    for counter in ("0 question(s)", "0 approval(s)", "0 tool call(s)"):
        assert (counter in line) is has_run
    assert "not measured" in line
    if has_run:
        assert "; not measured: provider_calls, wall_seconds, active_g6_seconds" in line
    else:
        assert line == (
            "- **G6's own cost on this task:** not measured (question_seconds, provider_calls, wall_seconds, "
            "active_g6_seconds, questions, approvals, tool_calls). **Value to your work:** not measured."
        )


def test_no_run_does_not_claim_a_question_store_read_failure(monkeypatch):
    monkeypatch.setattr(view, "level", lambda: "narrow")
    monkeypatch.setattr(view, "shared", lambda *_: True)
    monkeypatch.setattr(view, "_confirmed", lambda _: ((), ()))
    monkeypatch.setattr(adapters, "task_view", lambda *_, **kw: ())
    built = view.build(PROJECT, TASK)
    assert "questions" in built["friction"]["missing"]
    assert "questions" not in built["missing"]
    assert view.block(built)[2] == (
        "- **Observation is insufficient:** G6 recorded nothing for this task; nothing G6 can show a receipt for "
        "stands in the way of a stated check. No obstacle is named."
    )


def test_run_with_unreadable_question_store_still_reports_the_failure(monkeypatch):
    from g6.harness import question_store as qs

    reads = []

    def unreadable(task):
        reads.append(task)
        raise PermissionError("synthetic unreadable question store")

    monkeypatch.setattr(view, "level", lambda: "narrow")
    monkeypatch.setattr(view, "shared", lambda *_: True)
    monkeypatch.setattr(qs, "TaskQuestions", unreadable)
    events = (observation("a" * 32, "run_started", "start", origin_kind="tool_calls"),)
    monkeypatch.setattr(adapters, "task_view", lambda *_, **kw: events)
    built = view.build(PROJECT, TASK)
    assert reads == [TASK] and "questions" in built["missing"]
    assert "the question store could not be read" in view.block(built)[2]


@pytest.mark.parametrize("model_calls", [0, 2])
def test_explicit_measured_zero_provider_calls_is_kept(model_calls):
    cost = friction([observation("a" * 32, "review_finished", "review",
                                outcome="supported_within_scope", model_calls=model_calls)])
    assert cost.provider_calls == model_calls and "provider_calls" not in cost.missing


def test_observed_questions_and_dialog_time_are_kept():
    from dataclasses import replace

    shown = replace(observation("a" * 32, "question_shown", "shown", seconds=0.0),
                    refs=(rec.Ref("question", sha("question"), sha("question")),))
    cost = friction([shown])
    assert cost.questions == 1 and cost.question_seconds == 0.0
    assert "questions" not in cost.missing and "question_seconds" not in cost.missing
    assert cost.approvals is None and cost.tool_calls is None and cost.provider_calls is None


def test_retained_run_event_keeps_zero_counts_without_its_opening_event():
    cost = friction([observation("a" * 32, "tool_call", "fresh", tool="g6_review_patch", seconds=0.2)])
    assert cost.questions == 0 and cost.approvals == 0 and cost.question_seconds == 0.0
    assert cost.tool_calls == 1 and cost.active_g6_seconds == 0.2
    assert cost.provider_calls is None and "provider_calls" in cost.missing


@pytest.mark.parametrize("text", ["", " "])
def test_stop_without_report_text_writes_no_report_event(record, loop, text):
    assert adapters.observe_loop("unused", "task", loop, {}, step(text), at=stamp()) == ""
    assert "report_returned" not in [e.kind for e in record.events()]
    assert "loop_ended" in [e.kind for e in record.events()]


def test_report_and_ended_replays_are_single_across_processes(record, loop, monkeypatch):
    sizes = []
    for number in range(4):
        monkeypatch.setattr(adapters, "PROCESS", f"{number:032x}")
        adapters._started.clear()
        assert adapters.observe_loop("unused", "task", loop, {}, step("actual report"), at=stamp()) == ""
        sizes.append(len(record.events()))
    assert len(set(sizes)) == 1
    assert [e.kind for e in record.events()].count("report_returned") == 1
    assert "run_resumed" not in [e.kind for e in record.events()]
    assert adapters.observe_loop("unused", "task", loop, {}, step("a different report"), at=stamp()) == ""
    assert [e.kind for e in record.events()].count("report_returned") == 2


def test_live_run_restart_still_records_resume(record, loop, monkeypatch):
    pending = SimpleNamespace(action="continue")
    assert adapters.observe_loop("unused", "task", loop, {}, pending, at=stamp()) == ""
    monkeypatch.setattr(adapters, "PROCESS", "next-process")
    assert adapters.observe_loop("unused", "task", loop, {}, pending, at=stamp()) == ""
    assert [e.kind for e in record.events()].count("run_resumed") == 1
