# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair 2: sendable Stop decisions, review-owned differences, and bounded transport waits."""
from __future__ import annotations

import hashlib  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling B): derives the expected record_id.
import json
import threading
import time

import pytest

from g6.core.llm import NoModel
from g6.harness import behaviour_question as bq, behaviour_runner, completion_loop as loop, control
from g6.harness import control_data, patch_review, question_transport as qt, session_frame, verification_search
from g6.harness.verification_templates import TemplateInstance, instance_digest
from tests.harness.test_control_data import scope_table
from tests.harness.test_control_review import ARTIFACT, TASK, assessed, events, of, rig, whole_review  # noqa: F401
from tests.harness.test_patch_review import ADD
from tests.harness.test_stop_ask import ADMITTED, Respondent
from tests.harness.test_stop_ask_repair1 import candidate


@pytest.fixture(autouse=True)
def transport_cleanup():
    yield
    qt.mount(None)


@pytest.mark.parametrize("mounted,has_candidate", [(True, False), (False, True), (True, True)],
                         ids=["no-candidate", "no-transport", "sendable"])
def test_stop_records_ask_only_for_a_sendable_selected_question(rig, monkeypatch, mounted, has_candidate):
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent if mounted else None)
    chosen = candidate()
    with session_frame.use(rig.frame), control.stopping(rig.session, ""):
        with control.reviewing("stop", rig.root, "HEAD", TASK):
            control.review_observed(assessed(), "", ARTIFACT, candidates=[chosen] if has_candidate else [])
        step = control.stop_or_ask(rig.session, loop.Step(loop.STOP, "report"))
    assert step.action == loop.CONTINUE
    (decision,) = of(events(rig.frame), "control_decision")
    sendable = mounted and has_candidate
    assert decision.data["action"] == ("ask" if sendable else "defer")
    assert decision.data["extra_continuations"] == 1
    assert len(respondent.calls) == qt.used(rig.session) == int(sendable)
    dispatched = of(events(rig.frame), "question_dispatched")
    assert len(dispatched) == int(sendable)
    if sendable:
        assert respondent.calls[0][0] == bq.question_text(chosen.questions(ARTIFACT)[0])
        assert dispatched[0].data["candidate_event"] == decision.event_id
    _, again = rig.observe()
    assert again.action == loop.STOP
    assert of(events(rig.frame), "control_decision")[-1].data["action"] == "cannot_complete"
    assert len(respondent.calls) == qt.used(rig.session) == int(sendable)


def test_patch_review_owned_change_difference_reaches_the_stop_transport(whole_review, monkeypatch):
    """Real review/compiler/search/selection; only confined execution is scripted, as in whole_review."""
    rig = whole_review
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    # A demonstrated unrelated cell puts this change outside scope, even when the stated check passes.
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: scope_table(
        control_data.feature_cell("other", "module", "no", "high", 0)))
    one = TemplateInstance(id="D1", template="differential.v1", requirement_id="R", intent="change",
                           bindings={"function": "calc.add", "mode": "outputs", "calls": [{"args": [-2, -3]}]})
    runs = []

    def run_probe(change, placed, source, node, *, at_base, timeout_s, **kwargs):
        assert type(source) is behaviour_runner.ExecutableSource
        runs.append(at_base)
        observation = {"input": {"args": [-2, -3], "kwargs": {}},
                       "output": {"returned": 1 if at_base else -5}}
        return {"verdict": "passed", "said": "", "seconds": 0.01, "source_before": "a" * 64,
                "g6_observation": {"result": "passed", "detail": "scripted owned probe",
                                   "owned_probe": True, "observations": [observation]},
                "execution_artifact": {"version": "execution-run.v1", "artifact_digest": "a" * 64,
                                       "base_commit": change.base_commit if at_base else "", "files": {}}}

    monkeypatch.setattr(verification_search, "_run_check", run_probe)
    respondent = Respondent(qt.Reply("answered", b"Use the sum."))
    qt.mount(respondent)
    with session_frame.use(rig.frame), control.stopping(rig.session, ""):
        with control.reviewing("stop", rig.root, "HEAD", TASK):
            reply = patch_review.review_patch(
                rig.root, task=TASK, base="HEAD", requirements=[{"id": "R", "text": "Repair addition", "checks": [ADD]}],
                template_instances=[one.model_dump(exclude={"provenance"})], llm=NoModel(),
                search={"propose": False, "test_adequacy": False})
        step = control.stop_or_ask(rig.session, loop.Step(loop.STOP, "report"))
    assessment = reply["assessment"]
    assert runs == [False, True, True]
    (activity,) = [a for a in assessment["completion"]["activities"] if a.get("check") == one.id]
    assert isinstance(activity, behaviour_runner.Activity) and all(activity.owned_runs)
    assert activity["result"] == "behaviour_changed" and activity["instance_sha256"] == instance_digest(one)
    (chosen,) = bq.differential_candidates(TASK, [one], [activity], owned_checks={one.id})
    assert step.action == loop.CONTINUE
    assert len(respondent.calls) == qt.used(rig.session) == 1
    assert respondent.calls[0][0] == bq.question_text(chosen.questions(assessment["scope"]["artifact_digest"])[0])
    assert of(events(rig.frame), "control_decision")[-1].data["action"] == "ask"


def test_hanging_transport_times_out_and_releases_the_real_stop_lock(rig, monkeypatch):
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    entered, release, returned, finished = (threading.Event() for _ in range(4))
    failures, steps, calls = [], [], []

    class Hanging:
        def ask(self, question, binding):
            calls.append((question, binding))
            entered.set()
            release.wait()
            returned.set()
            return qt.Reply("answered", b"late answer")

    qt.mount(Hanging())

    def advance(*args):
        with control.reviewing("stop", rig.root, "HEAD", TASK):
            control.review_observed(assessed(), "", ARTIFACT, candidates=[candidate()])
        return loop.Step(loop.STOP, "report")

    monkeypatch.setattr(loop, "_advance", advance)

    def stop():
        try:
            with session_frame.use(rig.frame):
                steps.append(loop.advance(rig.root, TASK, "HEAD", rig.session))
        except BaseException as exc:
            failures.append(exc)
        finally:
            finished.set()

    worker = threading.Thread(target=stop)
    worker.start()
    try:
        assert entered.wait(60), "transport was never entered"
        began = time.monotonic()
        assert finished.wait(0.5), "transport held the Stop session lock past its deadline"
        assert time.monotonic() - began < 0.5
        assert not failures and steps[0].action == loop.CONTINUE
        with loop._held(rig.session):
            pass
        assert len(calls) == qt.used(rig.session) == 1
        (received,) = of(events(rig.frame), "question_received")
        assert received.data["result"] == "error"
        assert received.data["seconds"] >= qt.MAX_SECONDS
        assert not (rig.session / qt.ANSWERS).exists()
    finally:
        release.set()
        worker.join(60)
        assert returned.wait(5)
    # A late worker reply cannot publish an answer or change the slot ledger.
    assert not worker.is_alive() and not (rig.session / qt.ANSWERS).exists()
    assert len(of(events(rig.frame), "question_received")) == 1
    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling B): record_id is the SHA-256 of the initial (absent, so empty) primary bytes.
    # LEAD NOTE 2026-12-09 (w2b fu3 r2, ruling 1): primary transaction generation, exactly 1 here.
    assert json.loads((rig.session / qt.SLOTS).read_bytes()) == {"used": 1, "record_id": hashlib.sha256(b"").hexdigest(),
                                                                 "generation": 1}
