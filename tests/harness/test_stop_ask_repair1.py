# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""W2b repair 1: review ownership, real continuations, selected questions and fresh trees."""
from __future__ import annotations

import threading
import time
from dataclasses import replace

import pytest

from g6.harness import behaviour_question as bq, completion_hook as hook, completion_loop as loop, control
from g6.harness import control_data, question_transport as qt, session_frame
from tests.e2e.test_stop_hook_learning_intent import rig as stop_rig, session_events  # noqa: F401
from tests.e2e.test_stop_hook_review_wiring import TASK as HOOK_TASK
from tests.harness.test_control_data import scope_table
from tests.harness.test_control_review import ARTIFACT, OVERCLAIM, TASK, assessed, events, of, rig  # noqa: F401
from tests.harness.test_stop_ask import ADMITTED, Respondent


@pytest.fixture(autouse=True)
def transport_cleanup():
    yield
    qt.mount(None)


def candidate():
    return bq.Candidate.make(source="caller", requirement_id="R", function="calc.add", args=[-2, -3],
                             kwargs={}, outcomes={"A": {"returns": -5}, "B": {"returns": 1}},
                             cited=TASK, evidence=["calc.py: add"], scope="this one input")


def test_failed_review_decision_expires_before_a_step_without_review(rig, monkeypatch):
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    calls = []

    def advance(*args):
        calls.append(True)
        if len(calls) == 1:
            with session_frame.use(rig.frame), control.reviewing("stop", rig.root, "HEAD", TASK):
                control.review_observed(assessed(), "", ARTIFACT)
            raise RuntimeError("after review")
        return loop.Step(loop.STOP, note=loop.ALREADY_ENDED)

    monkeypatch.setattr(loop, "_advance", advance)
    with session_frame.use(rig.frame):
        # LEAD NOTE (w2b fu4 r1, 2026-12-10): the never-crash rule supersedes propagation (was
        # pytest.raises(RuntimeError)). The failed step returns the refusal envelope with a stable code and
        # spends nothing. Its pending decision expires as at base (control.stopping's cleanup records one
        # decision with no continuation); the envelope itself writes no control_decision.
        failed = loop.advance(rig.root, TASK, "HEAD", rig.session)
        # LEAD NOTE 2026-12-10 (w2b fu4 r2c, ruling F-2): the step error is the nonsticky stop_step_error (was
        # question_recovery_refused): nothing spent, no refusal status recorded, the next Stop proceeds normally.
        assert failed.action == loop.STOP and failed.code == "stop_step_error"
        assert control._load(rig.session).get("status") not in (control.RECOVERY_REFUSED,
                                                                control.RECOVERY_UNKNOWN)
        decisions = [e.data["extra_continuations"] for e in of(events(rig.frame), "control_decision")]
        assert decisions == [0]
        cleared = control._load(rig.session)
        assert cleared["pending"] is False and cleared["used"] == 0
        assert cleared["decided"]["extra_continuations"] == 0
        assert loop._load(rig.session).get("check_repairs", 0) == 0
        later = loop.advance(rig.root, TASK, "HEAD", rig.session)
    assert later.action == loop.STOP
    # LEAD NOTE (w2b fu4 r1, 2026-12-10): the next Stop is not blocked by a leftover pending decision or refusal.
    assert later.code == ""
    assert [e.data["extra_continuations"] for e in of(events(rig.frame), "control_decision")] == decisions
    state = control._load(rig.session)
    assert state["review_event"]
    # LEAD NOTE (w2b fu4 r1, 2026-12-10): was status "expired". The expiry still happens on the failed step (the
    # one decision above); the envelope then records its refusal over that status, and the later step, finding
    # nothing pending and no recovery evidence, reconciles it.
    # LEAD NOTE 2026-12-10 (w2b fu4 r2c, ruling F-2): the nonsticky step error records no refusal over the expiry, so
    # the status is "expired" again, as before fu4 (the "reconciled" restatement above followed the old refusal).
    assert state["pending"] is False and state["status"] == "expired"
    assert state["used"] == 0


@pytest.mark.parametrize("blocked", [False, True], ids=["repair-limit", "blocking-off"])
def test_unavailable_continuation_records_cannot_complete(rig, monkeypatch, blocked):
    from g6.core import keys

    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    if blocked:
        monkeypatch.setattr(keys, "read", lambda: {"G6_LOOP_BLOCK": "off"})
    else:
        loop._save(rig.session, {"check_repairs": loop.MAX_REPAIRS})
    for _ in range(2):
        _, step = rig.observe()
        assert step.action == loop.STOP
    assert [(e.data["action"], e.data["extra_continuations"])
            for e in of(events(rig.frame), "control_decision")] == [("cannot_complete", 0)] * 2


def test_a_review_that_returns_wait_records_no_continuation(rig, monkeypatch):
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    with session_frame.use(rig.frame), control.stopping(rig.session, ""):
        with control.reviewing("stop", rig.root, "HEAD", TASK):
            control.review_observed(assessed(), "", ARTIFACT)
        step = control.stop_or_ask(rig.session, loop.Step(loop.WAIT, "waiting"))
    assert step.action == loop.WAIT
    assert of(events(rig.frame), "control_decision")[-1].data["extra_continuations"] == 0


def test_stop_dispatches_the_actual_selected_candidate(rig, monkeypatch):
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    chosen = candidate()
    respondent = Respondent(qt.Reply("answered", b"A"))
    qt.mount(respondent)
    with session_frame.use(rig.frame), control.stopping(rig.session, ""):
        with control.reviewing("stop", rig.root, "HEAD", TASK):
            control.review_observed(assessed(), "", ARTIFACT, candidates=[chosen])
        step = control.stop_or_ask(rig.session, loop.Step(loop.STOP, "report"))
    assert step.action == loop.CONTINUE
    assert respondent.calls[0][0] == bq.question_text(chosen.questions(ARTIFACT)[0])


def test_unchanged_tree_after_answer_is_no_change_through_hook(stop_rig, monkeypatch):
    rig = stop_rig
    monkeypatch.setattr(control, "admission", lambda signal: replace(ADMITTED, family="claude"))
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: scope_table(
        control_data.feature_cell("other", "module", "no", "high", 0)))
    observe = control.review_observed
    tab_candidate = bq.Candidate.make(
        source="caller", requirement_id="R", function="words.normalise", args=["a\tb"], kwargs={},
        outcomes={"A": {"returns": "a b"}, "B": {"returns": "a\tb"}}, cited=HOOK_TASK,
        evidence=["words/__init__.py: normalise"], scope="this one input")

    def with_candidate(*args, **kwargs):
        return observe(*args, **dict(kwargs, candidates=[tab_candidate]))

    monkeypatch.setattr(control, "review_observed", with_candidate)
    qt.mount(Respondent(qt.Reply("answered", b"Keep tabs as single spaces.")))
    rig.prompt()
    rig.patch()
    stop = {**rig.event, "hook_event_name": "Stop", "stop_hook_active": False,
            "last_assistant_message": OVERCLAIM}
    assert hook.on_stop(stop).get("decision") == "block"
    hook.on_stop({**stop, "stop_hook_active": True})
    (checked,) = of(session_events(rig), "answer_checkpoint")
    assert checked.data["status"] == "no_change"
    assert checked.data["pre_checkpoint_sha256"] == checked.data["post_checkpoint_sha256"]


def test_hanging_transport_releases_stop_session_lock_by_deadline(rig, monkeypatch):
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    release = threading.Event()
    entered = threading.Event()

    class Hanging:
        def ask(self, question, binding):
            entered.set()
            release.wait(2)
            return qt.Reply("answered", b"late")

    qt.mount(Hanging())

    def advance(*args):
        with session_frame.use(rig.frame), control.reviewing("stop", rig.root, "HEAD", TASK):
            control.review_observed(assessed(), "", ARTIFACT, candidates=[candidate()])
        return loop.Step(loop.STOP, "report")

    monkeypatch.setattr(loop, "_advance", advance)
    finished = threading.Event()

    def stop():
        try:
            with session_frame.use(rig.frame):
                loop.advance(rig.root, TASK, "HEAD", rig.session)
        finally:
            finished.set()

    worker = threading.Thread(target=stop)
    worker.start()
    try:
        assert entered.wait(60)
        began = time.monotonic()
        assert finished.wait(0.5), "transport held the Stop's session lock past its deadline"
        assert time.monotonic() - began < 0.5
        with loop._held(rig.session):
            pass
    finally:
        release.set()
        worker.join(3)
