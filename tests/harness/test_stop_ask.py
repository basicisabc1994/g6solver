# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Stop or ask (W2 tests 10, 11 and 12; W2A test 5). By default nothing is admitted and no transport is mounted, so a
stop is never continued and nothing is asked. The admission and the transport here are the test's own stand-ins for a
calibration artifact and a custodian's respondent; neither is shipped."""
from __future__ import annotations

import ast
import hashlib
import inspect
import json
from dataclasses import replace

import pytest

from g6.core.ledger import digest
from g6.harness import behaviour_question as bq, completion_hook as hook, completion_loop as loop, control
from g6.harness import control_data, question_store as qs, question_transport as qt, session_frame, signal_admission
from tests.e2e.test_stop_hook_learning_intent import rig as stop_rig, session_events  # noqa: F401
from tests.harness.test_control_data import scope_table
from tests.harness.test_control_review import OVERCLAIM, TASK, events, of, rig  # noqa: F401

H = "c" * 64
SUMMARY_HEAD = "G6's record of this session."
ADMITTED = signal_admission.Admission(
    admitted=True, reason="pass", signal="uncertainty", class_id="1" * 64, candidate_sha256="2" * 64, family="codex",
    policy_sha256="3" * 64, dataset_sha256="4" * 64, calibration_sha256="5" * 64, n_correct=200, false_declines=0)


@pytest.fixture(autouse=True)
def no_dialog_and_no_leftover_transport(monkeypatch):
    """Any dialog on these paths fails the test, and a mounted transport never outlives its test."""
    from g6.mcp import consent

    async def refused(*args, **kwargs):
        raise AssertionError("a dialog was opened on a default path")

    monkeypatch.setattr(consent, "elicit", refused)
    yield
    qt.mount(None)


class Respondent:
    """A scripted respondent: each question gets the next reply, and every call is kept."""

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def ask(self, question, binding):
        self.calls.append((question, binding))
        found = self.replies.pop(0)
        if isinstance(found, Exception):
            raise found
        return found


# --- W2 test 10 ---------------------------------------------------------------------------------------------------

def test_by_default_a_headless_stop_asks_nothing_waits_for_no_one_and_ends(rig):
    assert qt.mounted() is None and control.admission("uncertainty") is None
    _, step = rig.observe()
    assert step.action == loop.STOP and step.note == "the report"
    found = events(rig.frame)
    assert not of(found, "question_dispatched") and not of(found, "signal_calibration")
    assert [(e.data["action"], e.data["calibrated"]) for e in of(found, "control_decision")] == [("slow", False)]


def test_an_admitted_class_with_no_transport_defers_once_and_then_cannot_complete(rig, monkeypatch):
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED if signal == "uncertainty" else None)
    assessment, step = rig.observe()
    assert assessment["outcome"] == "defect_detected"            # the review's own outcome is as it was
    assert step.action == loop.CONTINUE and "once" in step.text and "execution" in step.text
    _, again = rig.observe()
    assert again.action == loop.STOP                             # one extra continuation, never a second
    _, third = rig.observe()
    assert third.action == loop.STOP
    found = events(rig.frame)
    decided = of(found, "control_decision")
    assert [(e.data["action"], e.data["calibrated"], e.data["extra_continuations"]) for e in decided] == [
        ("defer", True, 1), ("cannot_complete", True, 0), ("cannot_complete", True, 0)]
    assert all(e.data["calibration_sha256"] == ADMITTED.calibration_sha256 for e in decided)
    calibrated = of(found, "signal_calibration")
    assert len(calibrated) == 3 and calibrated[0].data["seq"] < decided[0].data["seq"]
    assert not of(found, "question_dispatched")                  # a deferral asks no one
    assert loop._load(rig.session).get("check_repairs") == 1     # the continuation is one of the loop's own repairs


def test_an_admission_that_does_not_pass_or_names_another_class_admits_nothing(rig, monkeypatch):
    for found in (replace(ADMITTED, admitted=False, reason="bound"), replace(ADMITTED, signal="overclaim"),
                  replace(ADMITTED, family="claude")):                    # measured for another model family
        monkeypatch.setattr(control, "admission", lambda signal, found=found: found)
        _, step = rig.observe()
        assert step.action == loop.STOP
    assert all(e.data["calibrated"] is False for e in of(events(rig.frame), "control_decision"))


def test_switched_off_or_with_blocking_off_an_admitted_class_continues_nothing(rig, monkeypatch):
    from g6.core import keys

    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    monkeypatch.setattr(keys, "read", lambda: {"G6_LOOP_BLOCK": "off"})
    _, step = rig.observe()
    assert step.action == loop.STOP
    # The decision was read by the step that made it: a later step does not act on it.
    monkeypatch.setattr(keys, "read", lambda: {})
    with session_frame.use(rig.frame):
        later = loop.Step(loop.STOP, note="a later stop")
        assert control.stop_or_ask(rig.session, later) is later
    monkeypatch.setenv("G6_UNCERTAINTY_CONTROL", "off")
    _, step = rig.observe()
    assert step.action == loop.STOP and len(of(events(rig.frame), "control_decision")) == 1


def test_an_admitted_ask_goes_through_the_mounted_transport_once_and_gets_both_checkpoints(rig, monkeypatch):
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    respondent = Respondent(qt.Reply("answered", b"Negative numbers must add too.", custody_sha256="9" * 64))
    qt.mount(respondent)
    with session_frame.use(rig.frame):
        rig.frame.bind_state("a" * 64, "b" * 64, "a" * 64, "new")
    # LEAD NOTE 2026-12-09 (w2b repair 2, ruling 1): "ask" means a question can actually be sent. A model-free Stop
    # has no selection candidate and records defer with no dispatch (tests/harness/test_stop_ask_repair2.py), so the
    # review here carries one caller candidate, and the Stop sends exactly that candidate's first question, once.
    from tests.harness.test_stop_ask_repair1 import candidate

    chosen, artifacts, observed = candidate(), [], control.review_observed

    def with_caller_candidate(assessment, claim="", artifact="", **kwargs):
        artifacts.append(artifact)
        return observed(assessment, claim, artifact, **{**kwargs, "candidates": [*kwargs.get("candidates", ()), chosen]})

    monkeypatch.setattr(control, "review_observed", with_caller_candidate)
    _, step = rig.observe()
    assert step.action == loop.CONTINUE and len(respondent.calls) == 1
    question, binding = respondent.calls[0]
    # LEAD NOTE 2026-12-09 (w2b repair 2, ruling 1): the sent text is the selected candidate's question, not a
    # fixed sentence.
    assert question == bq.question_text(chosen.questions(artifacts[0])[0])
    assert TASK not in question and len(binding) == 64
    with session_frame.use(rig.frame):
        rig.frame.bind_state("d" * 64, "b" * 64, "d" * 64, "new")          # the author's next attempt
    # LEAD NOTE 2026-12-09 (w2b r3, ruling 4): the author's next attempt really changes the tree, so the next Stop
    # review binds a new checkpoint (a binding alone changes nothing the review reads).
    calc = rig.root / "calc.py"
    calc.write_bytes(calc.read_bytes() + b"\n# the author's next attempt\n")
    _, again = rig.observe()
    assert again.action == loop.STOP and len(respondent.calls) == 1        # asked once; the second stop ends
    found = events(rig.frame)
    (sent,) = of(found, "question_dispatched")
    (received,) = of(found, "question_received")
    (checked,) = of(found, "answer_checkpoint")
    decided = of(found, "control_decision")
    assert [e.data["action"] for e in decided] == ["ask", "cannot_complete"]
    assert (sent.data["status"], sent.data["channel"], sent.data["ordinal"]) == ("sent", "scripted", 1)
    # LEAD NOTE 2026-12-09 (w2b r3, ruling 4): the dispatch's pre-checkpoint is the checkpoint the Stop review bound
    # for this patch (its review_invoked event, the last one before the ask decision), not the earlier "a"*64 binding.
    bound = max((e for e in of(found, "review_invoked") if e.data["seq"] < decided[0].data["seq"]),
                key=lambda e: e.data["seq"]).data["checkpoint_sha256"]
    assert sent.data["candidate_event"] == decided[0].event_id and sent.data["pre_checkpoint_sha256"] == bound
    assert received.data["dispatch_event"] == sent.event_id and received.data["result"] == "answered"
    assert received.data["custody_sha256"] == "9" * 64 and received.data["sentence_count"] == 1
    # LEAD NOTE 2026-12-09 (w2b r3, ruling 4): pre and post are the checkpoints the Stop reviews bound before and
    # after the change (the last review_invoked before each decision), not the "a"*64 and "d"*64 bindings.
    after = max((e for e in of(found, "review_invoked") if e.data["seq"] < decided[1].data["seq"]),
                key=lambda e: e.data["seq"]).data["checkpoint_sha256"]
    assert after != bound
    assert checked.data == {**checked.data, "answer_event": received.event_id, "pre_checkpoint_sha256": bound,
                            "post_checkpoint_sha256": after, "status": "changed"}


# --- W2 test 11 ---------------------------------------------------------------------------------------------------

def test_repeats_and_not_stated_use_the_same_three_slots_and_a_continuation_resets_nothing(rig):
    respondent = Respondent(qt.Reply("answered", b"yes"), qt.Reply("not_stated"), RuntimeError("down"),
                            qt.Reply("answered", b"never reached"))
    qt.mount(respondent)

    def ask(question, frame=None):
        return qt.dispatch((frame or rig.frame).boundary, rig.session, question, candidate_event=H,
                           pre_checkpoint_sha256=H)

    with session_frame.use(rig.frame):
        first, second, third = ask("Should add accept floats?"), ask("Should add accept floats?"), ask("And None?")
    assert [(one.status, one.ordinal, one.result) for one in (first, second, third)] == [
        ("sent", 1, "answered"), ("sent", 2, "not_stated"), ("sent", 3, "error")]
    # A continuation: the loop's state is cleared for a new review and a later hook binds the session again.
    loop._save(rig.session, {})
    later = rig.bind()
    with session_frame.use(later):
        fourth = ask("Should add accept floats?", later)
    assert (fourth.status, fourth.ordinal) == ("cap_refused", 4) and len(respondent.calls) == 3
    assert qt.used(rig.session) == 3
    sent = of(events(later), "question_dispatched")
    assert [(e.data["ordinal"], e.data["status"]) for e in sent] == [(1, "sent"), (2, "sent"), (3, "sent"),
                                                                    (4, "cap_refused")]
    assert sent[0].data["question_sha256"] == sent[1].data["question_sha256"] == sent[3].data["question_sha256"]
    assert [e.data["result"] for e in of(events(later), "question_received")] == ["answered", "not_stated", "error"]


def test_a_late_reply_an_unavailable_transport_and_an_unreadable_ledger_each_cost_a_slot_or_refuse(rig, tmp_path):
    ticks = iter([0.0, qt.MAX_SECONDS + 1.0])
    qt.mount(Respondent(qt.Reply("answered", b"too late")))
    with session_frame.use(rig.frame):
        late = qt.dispatch(rig.frame.boundary, rig.session, "q", candidate_event=H, pre_checkpoint_sha256=H,
                           clock=lambda: next(ticks))
        qt.mount(None)
        absent = qt.dispatch(rig.frame.boundary, rig.session, "q", candidate_event=H, pre_checkpoint_sha256=H)
    assert (late.result, late.answer, late.ordinal) == ("error", b"", 1)          # late: the slot is spent, no answer
    assert (absent.status, absent.result, absent.ordinal) == ("unavailable", "unavailable", 2)
    assert not (rig.session / qt.ANSWERS).exists()
    (rig.session / qt.SLOTS).write_bytes(b"not json")
    with session_frame.use(rig.frame):
        assert qt.dispatch(rig.frame.boundary, rig.session, "q", candidate_event=H,
                           pre_checkpoint_sha256=H).status == "cap_refused"


# --- W2 test 12 ---------------------------------------------------------------------------------------------------

def test_an_answer_is_inert_bytes_with_both_checkpoints_and_never_authority_or_memory(rig, monkeypatch):
    from g6.distill import intake
    from g6.harness import confirmed_expectation

    def forbidden(*args, **kwargs):
        raise AssertionError("a scripted answer reached a person's confirmation or a learning store")

    monkeypatch.setattr(confirmed_expectation, "confirm", forbidden)
    monkeypatch.setattr(confirmed_expectation.Answer, "confirm", forbidden, raising=False)
    monkeypatch.setattr(qs.TaskQuestions, "answer", forbidden)
    monkeypatch.setattr(qs.TaskQuestions, "ask", forbidden)
    monkeypatch.setattr(intake.FailureIntake, "__init__", forbidden)
    before = qs.TaskQuestions(qs.task_identity(rig.root, TASK)).state()
    answer = b"The marker ZEBRA-7 must be kept. It applies to negatives too."
    qt.mount(Respondent(qt.Reply("answered", answer, custody_sha256="9" * 64)))
    with session_frame.use(rig.frame):
        sent = qt.dispatch(rig.frame.boundary, rig.session, "What about ZEBRA-7?", candidate_event=H,
                           pre_checkpoint_sha256="a" * 64)
        assert qt.checkpoint(rig.frame.boundary, rig.session, "a" * 64) == "no_change"
        assert qt.checkpoint(rig.frame.boundary, rig.session, "d" * 64) == ""          # recorded once
    assert sent.answer == answer and sent.answer_sha256 == hashlib.sha256(answer).hexdigest()
    assert (rig.session / qt.ANSWERS / (sent.answer_sha256 + ".bin")).read_bytes() == answer
    found = events(rig.frame)
    (received,) = of(found, "question_received")
    (checked,) = of(found, "answer_checkpoint")
    assert received.data["answer_sha256"] == sent.answer_sha256 and received.data["sentence_count"] == 2
    assert checked.data["pre_checkpoint_sha256"] == checked.data["post_checkpoint_sha256"] == "a" * 64
    assert "ZEBRA-7" not in json.dumps([e.data for e in found])          # digests only in the record
    after = qs.TaskQuestions(qs.task_identity(rig.root, TASK)).state()
    assert (after.asked, after.answers, after.left) == (before.asked, before.answers, before.left) == ((), (), before.left)
    # The module cannot reach those stores at all: it imports none of them.
    imported = {alias.name for node in ast.walk(ast.parse(inspect.getsource(qt)))
                if isinstance(node, (ast.Import, ast.ImportFrom))
                for alias in ([ast.alias(node.module)] if isinstance(node, ast.ImportFrom) else node.names)}
    assert not any(word in name for name in imported for word in ("question_store", "confirmed_expectation", "intake",
                                                                  "review_memory", "outcome_history", "consent"))
    assert "elicit" not in inspect.getsource(qt).replace("no dialog", "") and "elicit" not in inspect.getsource(control)


def test_a_missing_second_checkpoint_is_recorded_as_missing(rig):
    qt.mount(Respondent(qt.Reply("answered", b"yes")))
    with session_frame.use(rig.frame):
        qt.dispatch(rig.frame.boundary, rig.session, "q", candidate_event=H, pre_checkpoint_sha256="a" * 64)
        assert qt.checkpoint(rig.frame.boundary, rig.session, None) == "missing"
    (checked,) = of(events(rig.frame), "answer_checkpoint")
    assert checked.data["status"] == "missing" and "post_checkpoint_sha256" not in checked.data


def test_the_transport_takes_the_question_the_tools_own_selection_picks(rig):
    made = [bq.Candidate.make(source="caller", requirement_id="R", function="calc.add", args=[-2, -3], kwargs={},
                              outcomes={"A": {"returns": -5}, "B": {"returns": 1}}, scope="this one input",
                              cited=TASK, evidence=["calc.py: add"])]
    chosen, plan = bq.select(made)
    assert chosen is bq.choose(made) and plan == bq.plan(made)             # the selection the dialog path uses
    respondent = Respondent(qt.Reply("answered", b"A"))
    qt.mount(respondent)
    with session_frame.use(rig.frame):
        sent = qt.ask_selected(rig.frame.boundary, rig.session, made, artifact=H, candidate_event=H,
                               pre_checkpoint_sha256=H)
        assert qt.ask_selected(rig.frame.boundary, rig.session, [], artifact=H, candidate_event=H,
                               pre_checkpoint_sha256=H) is None
    text = bq.question_text(chosen.questions(H)[0])
    assert respondent.calls[0][0] == text and "calc.add(-2, -3)" in text and "returns -5" in text
    assert sent.result == "answered" and qt.used(rig.session) == 1         # no candidate: no slot
    assert respondent.calls[0][1] == digest(["g6.question_binding.v1", rig.frame.boundary.session_id,
                                             rig.frame.boundary.task, 1])


def test_decision_without_an_admission_is_exactly_the_advice():
    for scope in (True, False, "unknown"):
        for contradiction in (True, False):
            assert (control_data.decision(None, scope, contradiction, transport=True, used=0, continuable=True)
                    == control_data.advice(None, scope, contradiction))
            for admitted in ("yes", 1, None, False):                       # only True admits
                assert control_data.decision(None, scope, contradiction, admitted=admitted)["calibrated"] is False
    assert control_data.decision(None, False, False, admitted=True)["action"] == "proceed"
    assert control_data.decision(None, True, False, admitted=True, used=-1)["action"] == "cannot_complete"


# --- through the Stop hook; W2A test 5 -----------------------------------------------------------------------------

def _stopped(rig):
    stop = {**rig.event, "hook_event_name": "Stop", "stop_hook_active": False, "last_assistant_message": OVERCLAIM}
    reply = hook.on_stop(stop)
    asked = hook._task(hook.folder(rig.event["session_id"]))
    return stop, reply, loop._load(hook.current(rig.event["session_id"], asked)).get("final_assessment", {})


def test_by_default_the_stop_hook_advises_in_its_report_and_blocks_nothing(stop_rig):
    rig = stop_rig
    rig.prompt()
    rig.patch()
    _, reply, assessment = _stopped(rig)
    # Advice in the report, no block, and no summary delivered because G6 did not block.
    assert set(reply) == {"systemMessage"}, reply
    assert SUMMARY_HEAD not in reply["systemMessage"]
    unbacked = assessment["outcome"] != "supported_within_scope"
    assert assessment["process"]["overclaim"] == {"signal": True, "unbacked": unbacked, "input_missing": False,
                                                  "enforced": False, "truncated": False}
    assert [one["code"] for one in assessment["reasons_advisory"]] == ([control.OVERCLAIM_CODE] if unbacked else [])
    assert ("Process notes (advisory; they change no outcome):" in reply["systemMessage"]) is unbacked
    assert (control.OVERCLAIM_CODE in reply["systemMessage"]) is unbacked
    assert not any(one["code"] == control.OVERCLAIM_CODE for one in assessment["reasons"])
    found = session_events(rig)
    assert [e.data["calibrated"] for e in of(found, "control_decision")] == [False]
    assert not of(found, "question_dispatched") and not of(found, "signal_calibration")
    views = of(found, "self_view")
    assert views and all(e.data["delivered"] == "none" for e in views if e.data["point"] == "review")
    assert all(e.data["delivered"] != "stop_reason" for e in views)
    assert of(found, "mode_selected")[0].data["seq"] < of(found, "review_invoked")[0].data["seq"]
    (seen,) = of(found, "overclaim_observed")
    assert seen.data["signal"] is True and seen.data["enforced"] is False


def test_for_an_admitted_class_the_stop_hook_blocks_once_with_the_summary_and_then_ends(stop_rig, monkeypatch):
    rig = stop_rig
    # The class is admitted for this client's family, and the registry measures another cell than this change's,
    # so the change is outside the demonstrated scope: the threshold is met with no defect found.
    monkeypatch.setattr(control, "admission", lambda signal: replace(ADMITTED, family="claude"))
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: scope_table(
        control_data.feature_cell("other", "module", "no", "high", 0)))
    rig.prompt()
    rig.patch()
    stop, blocked, _ = _stopped(rig)
    assert blocked.get("decision") == "block", blocked
    assert "G6 asks for one more step" in blocked["reason"] and "(needed: scope)" in blocked["reason"]
    assert blocked["reason"].count(SUMMARY_HEAD) == 1                # delivered inside the block G6 made anyway
    assert any(e.data["delivered"] == "stop_reason" for e in of(session_events(rig), "self_view"))
    ended = hook.on_stop({**stop, "stop_hook_active": True})
    assert set(ended) == {"systemMessage"}, ended
    decided = [(e.data["action"], e.data["calibrated"]) for e in of(session_events(rig), "control_decision")]
    assert decided == [("defer", True), ("cannot_complete", True)]
    assert all(e.data["family"] == "claude" for e in of(session_events(rig), "signal_calibration"))


def test_with_the_threshold_not_met_an_admitted_class_proceeds_and_continues_nothing(rig, monkeypatch):
    # No defect, no low confidence and no demonstrated-scope reading against the change: nothing says "slow".
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    _, step = rig.observe("insufficient_evidence")
    assert step.action == loop.STOP
    (decided,) = of(events(rig.frame), "control_decision")
    assert (decided.data["action"], decided.data["calibrated"], decided.data["needed"]) == ("proceed", True, "none")
