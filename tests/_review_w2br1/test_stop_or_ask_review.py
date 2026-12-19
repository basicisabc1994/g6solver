# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review 1 of W2b: stop or ask. The admission and the transport are this test's own stand-ins, as in
tests/harness/test_stop_ask.py; nothing shipped supplies either."""
from __future__ import annotations

from dataclasses import replace

import pytest

from g6.harness import behaviour_question as bq, completion_hook as hook, completion_loop as loop, control
from g6.harness import control_data, question_transport as qt, session_frame
from tests.e2e.test_stop_hook_learning_intent import rig as stop_rig, session_events  # noqa: F401
from tests.harness.test_control_data import scope_table
from tests.harness.test_control_review import ARTIFACT, OVERCLAIM, TASK, assessed, events, of, rig  # noqa: F401
from tests.harness.test_stop_ask import ADMITTED, Respondent


@pytest.fixture(autouse=True)
def no_leftover_transport():
    yield
    qt.mount(None)


def test_a_decision_left_pending_by_a_failed_step_is_acted_on_by_a_later_step_that_reviewed_nothing(rig, monkeypatch):
    """'A decision is read once, by the step whose review made it.' A step whose review recorded an admitted defer and
    then failed leaves the decision pending; a later step that runs no review continues the stop on it."""
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    calls = []

    def advance_inner(repo, task, base, session, scout, critic, said, answered, agent):
        calls.append(said)
        if len(calls) == 1:
            found = assessed("defect_detected")
            with session_frame.use(rig.frame):
                with control.reviewing("stop", rig.root, "HEAD", TASK):
                    found.update(control.review_observed(found, "", ARTIFACT))
            raise RuntimeError("the step failed after its review")
        return loop.Step(loop.STOP, note=loop.ALREADY_ENDED)      # a later step: no review runs

    monkeypatch.setattr(loop, "_advance", advance_inner)
    # LEAD NOTE (w2b fu4 r1, 2026-12-10): the never-crash rule supersedes propagation (was pytest.raises).
    # The failed step returns the refusal envelope with a stable code and spends nothing. Its pending decision
    # expires exactly as at base (control.stopping's cleanup records the one defer with no continuation);
    # the envelope itself writes no control_decision and leaves nothing pending.
    failed = loop.advance(rig.root, TASK, "HEAD", rig.session, said=OVERCLAIM)
    # LEAD NOTE 2026-12-10 (w2b fu4 r2c, ruling F-2): the step error is the nonsticky stop_step_error (was
    # question_recovery_refused): nothing spent, no refusal status recorded, the next Stop proceeds normally.
    assert failed.action == loop.STOP and failed.code == "stop_step_error"
    assert control._load(rig.session).get("status") not in (control.RECOVERY_REFUSED, control.RECOVERY_UNKNOWN)
    decisions = [(e.data["action"], e.data["extra_continuations"]) for e in of(events(rig.frame), "control_decision")]
    assert [action for action, _ in decisions] == ["defer"]
    assert decisions == [("defer", 0)]
    held = control._load(rig.session)
    assert held["pending"] is False and held["used"] == 0
    assert loop._load(rig.session).get("check_repairs", 0) == 0
    with session_frame.use(rig.frame):
        later = loop.advance(rig.root, TASK, "HEAD", rig.session, said="")
    assert later.action == loop.STOP, later.text
    # LEAD NOTE (w2b fu4 r1, 2026-12-10): the next Stop is not blocked by a leftover pending decision or refusal.
    assert later.code == ""
    assert control._load(rig.session)["used"] == 0 and loop._load(rig.session).get("check_repairs", 0) == 0
    assert [(e.data["action"], e.data["extra_continuations"])
            for e in of(events(rig.frame), "control_decision")] == decisions


def test_with_the_repair_limit_spent_the_recorded_defer_is_never_taken_and_the_next_decision_is_not_cannot_complete(
        rig, monkeypatch):
    """Contract: an admitted defer continues the stop once and 'the next decision is cannot_complete'. With the loop's
    repairs spent the stop is not continued, yet each review records defer with one extra continuation."""
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    loop._save(rig.session, {"check_repairs": loop.MAX_REPAIRS})
    _, first = rig.observe()
    _, second = rig.observe()
    assert first.action == second.action == loop.STOP
    decided = [(e.data["action"], e.data["extra_continuations"]) for e in of(events(rig.frame), "control_decision")]
    assert decided[-1][0] == "cannot_complete", decided


def test_an_admitted_ask_at_a_stop_sends_the_question_the_tools_own_selection_picks(rig, monkeypatch):
    """Contract: the ask path sends the question behaviour_question.select picks (the selection g6_confirm_behaviour
    uses). The Stop's ask sends a fixed sentence instead; select is never called."""
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    respondent = Respondent(qt.Reply("answered", b"Negative numbers must add too."))
    qt.mount(respondent)
    selected = []
    real = bq.select
    monkeypatch.setattr(bq, "select", lambda candidates: selected.append(candidates) or real(candidates))
    _, step = rig.observe()
    # LEAD NOTE 2026-12-09 (w2b repair 2, ruling 1): "ask" means a question can actually be sent. This Stop has no
    # selection candidate (a failed check is never one), so the selection is consulted and finds nothing: the
    # decision is defer, a bounded continuation with no dispatch and no slot spent. With a caller candidate the Stop
    # sends exactly one question (tests/harness/test_stop_ask.py and the node below).
    assert step.action == loop.CONTINUE and respondent.calls == []
    assert selected, "the Stop's decision did not consult behaviour_question.select"
    assert [e.data["action"] for e in of(events(rig.frame), "control_decision")] == ["defer"]
    assert of(events(rig.frame), "question_dispatched") == []


def test_through_the_stop_hook_an_answer_left_unused_is_recorded_as_a_changed_tree(stop_rig, monkeypatch):
    """answer_checkpoint should hold the checkpoint before the question and the one after the answer. Through the real
    Stop hook the 'after' one is the tree bound at the end of the Stop that asked, and the 'before' one the prompt's;
    an author who changes nothing after the answer is recorded as 'changed'."""
    rig = stop_rig
    monkeypatch.setattr(control, "admission", lambda signal: replace(ADMITTED, family="claude"))
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: scope_table(
        control_data.feature_cell("other", "module", "no", "high", 0)))
    respondent = Respondent(qt.Reply("answered", b"Keep tabs as single spaces."))
    qt.mount(respondent)
    # LEAD NOTE 2026-12-09 (w2b repair 2, ruling 1): "ask" means a question can actually be sent; with no selection
    # candidate the Stop records defer and dispatches nothing. The review here carries one caller candidate, so the
    # Stop sends exactly one question and the checkpoint assertions below stay as written.
    from tests.harness.test_stop_ask_repair1 import candidate

    chosen, observed = candidate(), control.review_observed

    def with_caller_candidate(assessment, claim="", artifact="", **kwargs):
        return observed(assessment, claim, artifact, **{**kwargs, "candidates": [*kwargs.get("candidates", ()), chosen]})

    monkeypatch.setattr(control, "review_observed", with_caller_candidate)
    rig.prompt()
    rig.patch()
    stop = {**rig.event, "hook_event_name": "Stop", "stop_hook_active": False, "last_assistant_message": OVERCLAIM}
    blocked = hook.on_stop(stop)
    assert blocked.get("decision") == "block", blocked
    assert len(respondent.calls) == 1
    asked = hook._task(hook.folder(rig.event["session_id"]))
    at_question = loop._patch_now(rig.repo, asked["base"])
    # The author changes nothing after the answer and stops again.
    hook.on_stop({**stop, "stop_hook_active": True})
    assert loop._patch_now(rig.repo, asked["base"]) == at_question
    (checked,) = of(session_events(rig), "answer_checkpoint")
    assert checked.data["status"] == "no_change", (
        "post==at_question:", checked.data.get("post_checkpoint_sha256") == at_question,
        "pre==unchanged_tree:", checked.data["pre_checkpoint_sha256"] == control.UNCHANGED)
