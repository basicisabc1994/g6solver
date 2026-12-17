# SPDX-License-Identifier: Apache-2.0
"""Adversarial W2b repair-2 checks; run through run.py to bind the revision."""
import json
import threading
import time

import pytest

from g6.core.llm import NoModel
from g6.harness import behaviour_question as bq, behaviour_runner, completion_loop as loop, control
from g6.harness import control_data, patch_review, question_transport as qt, session_frame, verification_search
from g6.harness.verification_templates import TemplateInstance
from tests.harness.test_control_data import scope_table
from tests.harness.test_control_review import ARTIFACT, TASK, assessed, events, of, rig, whole_review
from tests.harness.test_patch_review import ADD
from tests.harness.test_stop_ask import ADMITTED, Respondent
from tests.harness.test_stop_ask_repair1 import candidate


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


def observe(rig, candidates=()):
    with control.reviewing("stop", rig.root, "HEAD", TASK):
        control.review_observed(assessed(), "", ARTIFACT, candidates=candidates)


@pytest.mark.parametrize("has_transport,has_candidate", [(True, False), (False, True), (True, True)])
def test_sendable_matrix(rig, monkeypatch, has_transport, has_candidate):
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent if has_transport else None)
    chosen = candidate()
    with session_frame.use(rig.frame), control.stopping(rig.session, ""):
        observe(rig, [chosen] if has_candidate else [])
        step = control.stop_or_ask(rig.session, loop.Step(loop.STOP, "report"))
    assert step.action == loop.CONTINUE
    expected = int(has_transport and has_candidate)
    assert of(events(rig.frame), "control_decision")[-1].data["action"] == ("ask" if expected else "defer")
    assert len(respondent.calls) == qt.used(rig.session) == expected
    assert len(of(events(rig.frame), "question_dispatched")) == expected
    if expected:
        assert respondent.calls[0][0] == bq.question_text(chosen.questions(ARTIFACT)[0])


def test_unmounted_between_review_and_send_defers_without_spending(rig, monkeypatch):
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    with session_frame.use(rig.frame), control.stopping(rig.session, ""):
        observe(rig, [candidate()])
        qt.mount(None)  # custodian withdraws transport before the producing step returns
        step = control.stop_or_ask(rig.session, loop.Step(loop.STOP, "report"))
    assert step.action == loop.CONTINUE
    assert qt.used(rig.session) == 0, "no transport at dispatch, but a question slot was spent"
    assert of(events(rig.frame), "question_dispatched") == []
    assert of(events(rig.frame), "control_decision")[-1].data["action"] == "defer"


@pytest.mark.parametrize("request_shape", ["wire", pytest.param("model_dump",
    marks=pytest.mark.xfail(strict=True, reason="known limit: a dumped template with provenance is refused before question delivery"))],
    ids=["valid-wire", "lead-model-dump"])
def test_owned_change_review_reaches_transport(whole_review, monkeypatch, request_shape):
    rig = whole_review
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: scope_table(
        control_data.feature_cell("other", "module", "no", "high", 0)))
    one = TemplateInstance(id="D1", template="differential.v1", requirement_id="R", intent="change",
        bindings={"function": "calc.add", "mode": "outputs", "calls": [{"args": [-2, -3]}]})
    runs = []

    def probe(change, placed, source, node, *, at_base, timeout_s, **kwargs):
        assert type(source) is behaviour_runner.ExecutableSource
        runs.append(at_base)
        observation = {"input": {"args": [-2, -3], "kwargs": {}},
                       "output": {"returned": 1 if at_base else -5}}
        return {"verdict": "passed", "said": "", "seconds": 0.01, "source_before": "a" * 64,
                "g6_observation": {"result": "passed", "detail": "scripted owned probe", "owned_probe": True,
                                   "observations": [observation]},
                "execution_artifact": {"version": "execution-run.v1", "artifact_digest": "a" * 64,
                                       "base_commit": change.base_commit if at_base else "", "files": {}}}

    monkeypatch.setattr(verification_search, "_run_check", probe)
    respondent = Respondent(qt.Reply("answered", b"Use the sum."))
    qt.mount(respondent)
    data = one.model_dump(exclude={"provenance"}) if request_shape == "wire" else one.model_dump()
    with session_frame.use(rig.frame), control.stopping(rig.session, ""):
        with control.reviewing("stop", rig.root, "HEAD", TASK):
            reply = patch_review.review_patch(rig.root, task=TASK, base="HEAD",
                requirements=[{"id": "R", "text": "Repair addition", "checks": [ADD]}],
                template_instances=[data], llm=NoModel(), search={"propose": False, "test_adequacy": False})
        step = control.stop_or_ask(rig.session, loop.Step(loop.STOP, "report"))
    assert "assessment" in reply, reply
    assessment = reply["assessment"]
    assert runs == [False, True, True]
    (activity,) = [a for a in assessment["completion"]["activities"] if a.get("check") == one.id]
    assert isinstance(activity, behaviour_runner.Activity) and all(activity.owned_runs)
    assert activity["result"] == "behaviour_changed", activity
    (chosen,) = bq.differential_candidates(TASK, [one], [activity], owned_checks={one.id})
    assert step.action == loop.CONTINUE
    assert len(respondent.calls) == qt.used(rig.session) == 1
    assert respondent.calls[0][0] == bq.question_text(chosen.questions(assessment["scope"]["artifact_digest"])[0])


def test_dispatch_checkpoint_is_tree_at_send_not_stale_binding_or_review(rig, monkeypatch):
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    qt.mount(Respondent(qt.Reply("answered", b"Use the sum.")))
    with session_frame.use(rig.frame), control.stopping(rig.session, ""):
        rig.frame.bind_state("a" * 64, "b" * 64, "a" * 64, "new")
        observe(rig, [candidate()])
        before = loop._patch_now(rig.root, "HEAD")
        (rig.root / "calc.py").write_text("def add(a, b):\n    return a + b + 1\n", encoding="utf-8")
        at_send = loop._patch_now(rig.root, "HEAD")
        assert at_send != before and at_send != "a" * 64
        control.stop_or_ask(rig.session, loop.Step(loop.STOP, "report"))
    (sent,) = of(events(rig.frame), "question_dispatched")
    assert sent.data["pre_checkpoint_sha256"] == at_send


@pytest.mark.xfail(strict=True, reason="known limit: a question timeout can finish before the full deadline is recorded")
def test_timeout_waits_full_deadline_and_late_worker_is_inert(rig, monkeypatch):
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    entered, release, returned, finished = (threading.Event() for _ in range(4))
    failures = []
    class Hanging:
        def ask(self, question, binding):
            entered.set()
            release.wait(3)
            returned.set()
            return qt.Reply("answered", b"late")
    qt.mount(Hanging())
    def advance(*args):
        observe(rig, [candidate()])
        return loop.Step(loop.STOP, "report")
    monkeypatch.setattr(loop, "_advance", advance)
    def stop():
        try:
            with session_frame.use(rig.frame):
                loop.advance(rig.root, TASK, "HEAD", rig.session)
        except BaseException as exc:
            failures.append(exc)
        finally:
            finished.set()
    worker = threading.Thread(target=stop)
    worker.start()
    try:
        assert entered.wait(5)
        assert finished.wait(0.5), "Stop lock held past transport deadline"
        assert not failures, failures
        with loop._held(rig.session):
            pass
        (received,) = of(events(rig.frame), "question_received")
        assert received.data["result"] == "error"
        assert received.data["seconds"] >= qt.MAX_SECONDS, received.data
    finally:
        release.set()
        worker.join(5)
        assert returned.wait(1)
    original = (rig.session / qt.SLOTS).read_bytes()
    assert json.loads(original) == {"used": 1}
    time.sleep(0.03)
    assert not (rig.session / qt.ANSWERS).exists()
    assert (rig.session / qt.SLOTS).read_bytes() == original
    assert len(of(events(rig.frame), "question_received")) == 1


def test_worker_exception_records_error_and_keeps_slot(rig, monkeypatch):
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    class Broken:
        def ask(self, question, binding):
            raise RuntimeError("respondent crashed")
    qt.mount(Broken())
    with session_frame.use(rig.frame), control.stopping(rig.session, ""):
        observe(rig, [candidate()])
        step = control.stop_or_ask(rig.session, loop.Step(loop.STOP, "report"))
    assert step.action == loop.CONTINUE
    assert qt.used(rig.session) == 1
    assert of(events(rig.frame), "question_received")[-1].data["result"] == "error"
    assert not (rig.session / qt.ANSWERS).exists()
