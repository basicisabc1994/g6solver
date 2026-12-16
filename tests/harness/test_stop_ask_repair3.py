# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair 3: dispatch withdrawal, owned review delivery, and reply/deadline arbitration."""
from __future__ import annotations

import hashlib
import json
import threading
import time
from types import SimpleNamespace

import pytest

from g6.core.llm import NoModel
from g6.harness import behaviour_question as bq, behaviour_runner, completion_loop as loop, control
from g6.harness import control_data, patch_review, question_transport as qt, session_frame, verification_search
from g6.harness.verification_templates import TemplateInstance, instance_digest
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_control_data import scope_table
from tests.harness.test_control_review import TASK, events, of, rig, whole_review  # noqa: F401
from tests.harness.test_patch_review import ADD
from tests.harness.test_stop_ask import ADMITTED, Respondent
from tests.harness.test_stop_ask_repair1 import candidate


@pytest.fixture
def sink(monkeypatch):
    rows = []

    class Boundary:
        session_id = "b" * 64
        task = "c" * 64

        def write(self, kind, data, **kwargs):
            event_id = hashlib.sha256(str(len(rows)).encode()).hexdigest()
            rows.append(SimpleNamespace(kind=kind, data=dict(data), event_id=event_id))
            return WriteResult("written", event_id)

    boundary = Boundary()
    monkeypatch.setattr(session_frame, "write", lambda boundary, kind, data, **kw: boundary.write(kind, data, **kw))
    return boundary, rows


@pytest.fixture(autouse=True)
def transport_cleanup():
    yield
    qt.mount(None)


@pytest.mark.parametrize("withdraw_at", ["before-stop", "checkpoint"])
def test_withdrawal_at_dispatch_defers_without_a_slot_under_the_real_stop_lock(
        tmp_path, sink, monkeypatch, withdraw_at):
    """A review's mounted transport can disappear before its Stop consumes the pending ask."""
    boundary, rows = sink
    qt.mount(Respondent(qt.Reply("answered", b"must not be sent")))
    monkeypatch.setattr(control, "_frame", lambda: SimpleNamespace(boundary=boundary))
    def checkpoint(root, base):
        if withdraw_at == "checkpoint":
            qt.mount(None)
        return "a" * 64

    monkeypatch.setattr(loop, "_patch_now", checkpoint)
    monkeypatch.setattr(loop, "settle", lambda: None)
    chosen = candidate()

    def advance(*args):
        decided = control.decide({"outside_scope": True, "contradiction": True}, None, "defect_detected",
                                 admitted=ADMITTED, continuable=True, candidates=[chosen])
        assert decided["action"] == "ask"
        control._STOP.get()[2].update(review_event="d" * 64, boundary=boundary, candidates=[chosen],
                                    review={"root": tmp_path, "base": "HEAD"})
        control._save(tmp_path, {"action": "ask", "calibrated": True, "used": 0, "pending": True,
                                "review_event": "d" * 64, "decided": decided, "artifact": "e" * 64})
        if withdraw_at == "before-stop":
            qt.mount(None)
        return loop.Step(loop.STOP, "report")

    monkeypatch.setattr(loop, "_advance", advance)
    step = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert step.action == loop.CONTINUE
    assert [r.data["action"] for r in rows if r.kind == "control_decision"] == ["defer"]
    assert qt.used(tmp_path) == 0
    assert not [r for r in rows if r.kind == "question_dispatched"]
    with loop._held(tmp_path):
        pass


def test_wire_change_difference_reaches_stop_through_the_real_review(whole_review, monkeypatch):
    """The supported request wire shape must deliver the review's owned difference, not a caller candidate."""
    rig = whole_review
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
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
                rig.root, task=TASK, base="HEAD", requirements=[{"id": "R", "text": TASK, "checks": [ADD]}],
                template_instances=[one.model_dump(exclude={"provenance"})], llm=NoModel(),
                search={"propose": False, "test_adequacy": False})
        step = control.stop_or_ask(rig.session, loop.Step(loop.STOP, "report"))
    assessment = reply["assessment"]
    assert runs == [False, True, True]
    (activity,) = [a for a in assessment["completion"]["activities"] if a.get("check") == "D1"]
    assert isinstance(activity, behaviour_runner.Activity) and activity.owned_runs == [True, True, True]
    assert activity["result"] == "behaviour_changed" and activity["instance_sha256"] == instance_digest(one)
    (chosen,) = bq.differential_candidates(TASK, [one], [activity], owned_checks={"D1"})
    assert step.action == loop.CONTINUE
    assert len(respondent.calls) == qt.used(rig.session) == 1
    assert "calc.add(-2, -3)" in respondent.calls[0][0]
    assert respondent.calls[0][0] == bq.question_text(chosen.questions(assessment["scope"]["artifact_digest"])[0])
    decision = of(events(rig.frame), "control_decision")[-1]
    assert decision.data["action"] == "ask"
    (dispatched,) = of(events(rig.frame), "question_dispatched")
    assert dispatched.data["candidate_event"] == decision.event_id


def test_timely_near_deadline_reply_survives_a_delayed_waiter(tmp_path, sink, monkeypatch):
    """A reply at 49 ms stays accepted even when join's caller resumes after the 50 ms deadline."""
    original_thread = threading.Thread
    readings = []

    def precise_clock():
        value = 1_000_000_000 if not readings else 1_049_000_000 if len(readings) == 1 else 1_080_000_000
        readings.append(value)
        return value

    class DelayedWaiter(original_thread):
        def join(self, timeout=None):
            super().join(timeout)
            time.sleep(0.08)

    class Timely:
        def ask(self, text, binding):
            time.sleep(0.04)
            return qt.Reply("answered", b"TIMELY")

    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    monkeypatch.setattr(qt, "time", SimpleNamespace(perf_counter_ns=precise_clock, monotonic=time.monotonic))
    monkeypatch.setattr(qt.threading, "Thread", DelayedWaiter)
    qt.mount(Timely())
    sent = qt.ask_selected(sink[0], tmp_path, [candidate()], artifact="e" * 64,
                           candidate_event="d" * 64, pre_checkpoint_sha256="a" * 64)
    assert sent.result == "answered" and sent.answer == b"TIMELY"
    assert readings == [1_000_000_000, 1_049_000_000]
    (received,) = [r for r in sink[1] if r.kind == "question_received"]
    assert received.data["seconds"] == 0.049
    assert (tmp_path / qt.ANSWERS / f"{sent.answer_sha256}.bin").read_bytes() == b"TIMELY"


def test_reply_racing_a_timed_out_join_never_publishes(tmp_path, sink, monkeypatch):
    """The real worker returns after join times out but before the waiter regains control."""
    original_thread = threading.Thread
    entered, release, returned = (threading.Event() for _ in range(3))
    timed_out, readings = [], []

    def precise_clock():
        value = 1_000_000_000 if not readings else 1_051_000_000
        readings.append(value)
        return value

    class RacingWaiter(original_thread):
        def join(self, timeout=None):
            super().join(timeout)
            if timeout is not None and self.is_alive():
                timed_out.append(True)
                release.set()
                super().join(1)

    class Late:
        def ask(self, text, binding):
            entered.set()
            release.wait(2)
            returned.set()
            return qt.Reply("answered", b"LATE")

    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    monkeypatch.setattr(qt, "time", SimpleNamespace(perf_counter_ns=precise_clock, monotonic=time.monotonic))
    monkeypatch.setattr(qt.threading, "Thread", RacingWaiter)
    qt.mount(Late())
    try:
        sent = qt.ask_selected(sink[0], tmp_path, [candidate()], artifact="e" * 64,
                               candidate_event="d" * 64, pre_checkpoint_sha256="a" * 64)
        assert entered.is_set() and returned.is_set() and timed_out == [True]
        assert sent.result == "error" and sent.answer == b"" and sent.answer_sha256 == ""
        (received,) = [r for r in sink[1] if r.kind == "question_received"]
        assert received.data["seconds"] == 0.051
        assert not (tmp_path / qt.ANSWERS).exists()
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling B): record_id is the SHA-256 of the initial (absent, so empty) primary bytes.
        # LEAD NOTE 2026-12-09 (w2b fu3 r2, ruling 1): primary transaction generation, exactly 1 here.
        assert json.loads((tmp_path / qt.SLOTS).read_bytes()) == {"used": 1, "record_id": hashlib.sha256(b"").hexdigest(),
                                                                  "generation": 1}
    finally:
        release.set()
