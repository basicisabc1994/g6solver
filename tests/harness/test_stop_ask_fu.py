# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Follow-up rulings: withdrawn asks, one owned probe, inert replies and failed writes."""
from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.llm import NoModel
from g6.harness import behaviour_runner, completion_loop as loop, control, control_data, patch_review
from g6.harness import question_transport as qt, session_frame, verification_search
from g6.harness.verification_templates import TemplateInstance, template_instances
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_control_data import scope_table
from tests.harness.test_control_review import TASK, events, of, rig, whole_review  # noqa: F401
from tests.harness.test_patch_review import ADD
from tests.harness.test_stop_ask import ADMITTED, Respondent
from tests.harness.test_stop_ask_repair1 import candidate
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


@pytest.fixture(autouse=True)
def transport_cleanup():
    yield
    qt.mount(None)


def pending_stop(folder, boundary, monkeypatch, *, withdraw_at=None, links=True):
    """Keep the real advance/session lock; stand in only for the review's pending decision."""
    chosen = candidate()
    monkeypatch.setattr(loop, "settle", lambda: None)
    monkeypatch.setattr(control, "_frame", lambda: SimpleNamespace(boundary=boundary))

    def checkpoint(root, base):
        if withdraw_at == "checkpoint":
            qt.mount(None)
        return "a" * 64

    monkeypatch.setattr(loop, "_patch_now", checkpoint)

    def advance(*args):
        decided = control.decide({"outside_scope": True, "contradiction": True}, None, "defect_detected",
                                 admitted=ADMITTED, continuable=True, candidates=[chosen])
        assert decided["action"] == "ask"
        control._STOP.get()[2].update(review_event="d" * 64, boundary=boundary, candidates=[chosen],
                                    review={"root": folder, "base": "HEAD"})
        state = {"action": "ask", "calibrated": True, "used": 0, "pending": True,
                 "review_event": "d" * 64, "decided": decided, "artifact": "e" * 64}
        if links:
            state["links"] = {"competence_event": "f" * 64}
        control._save(folder, state)
        if withdraw_at == "before-stop":
            qt.mount(None)
        return loop.Step(loop.STOP, "report")

    monkeypatch.setattr(loop, "_advance", advance)


@pytest.mark.parametrize("withdraw_at", ["before-stop", "checkpoint"])
def test_a_withdrawn_transport_continues_without_dispatch(tmp_path, sink, monkeypatch, withdraw_at):
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, sink[0], monkeypatch, withdraw_at=withdraw_at, links=False)
    step = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert step.action == loop.CONTINUE
    assert [r.data["action"] for r in sink[1] if r.kind == "control_decision"] == ["defer"]
    assert not respondent.calls and qt.used(tmp_path) == 0
    assert not [r for r in sink[1] if r.kind == "question_dispatched"]
    with loop._held(tmp_path):
        pass


def test_ab_wire_change_runs_one_owned_probe_and_delivers(whole_review, monkeypatch):
    """The real review accepts the request without provenance and does not replay extra symbolic inputs."""
    rig = whole_review
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: scope_table(
        control_data.feature_cell("other", "module", "no", "high", 0)))
    one = TemplateInstance(id="D1", template="differential.v1", requirement_id="R", intent="change",
                           bindings={"function": "calc.add", "mode": "outputs", "calls": [{"args": [-2, -3]}]})
    wire = one.model_dump(exclude={"provenance"})
    assert template_instances([wire], {"R"})[0].provenance == "stated"
    with pytest.raises(ValueError, match="provenance is set by G6"):
        template_instances([one.model_dump()], {"R"})
    runs = []

    def probe(change, placed, source, node, *, at_base, **kwargs):
        assert type(source) is behaviour_runner.ExecutableSource
        runs.append(at_base)
        return {"verdict": "passed", "said": "", "seconds": 0.01, "source_before": "a" * 64,
                "g6_observation": {"result": "passed", "detail": "owned fixture", "owned_probe": True,
                                   "observations": [{"input": {"args": [-2, -3], "kwargs": {}},
                                                     "output": {"returned": 1 if at_base else -5}}]},
                "execution_artifact": {"version": "execution-run.v1", "artifact_digest": "a" * 64,
                                       "base_commit": change.base_commit if at_base else "", "files": {}}}

    monkeypatch.setattr(verification_search, "_run_check", probe)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)

    def advance(*args):
        with control.reviewing("stop", rig.root, "HEAD", TASK):
            reply = patch_review.review_patch(
                rig.root, task=TASK, base="HEAD", requirements=[{"id": "R", "text": TASK, "checks": [ADD]}],
                template_instances=[wire], llm=NoModel(), search={"propose": False, "test_adequacy": False})
        assert reply["ok"]
        return loop.Step(loop.STOP, "report")

    monkeypatch.setattr(loop, "_advance", advance)
    monkeypatch.setattr(loop, "settle", lambda: None)
    with session_frame.use(rig.frame):
        step = loop.advance(rig.root, TASK, "HEAD", rig.session)
    assert runs == [False, True, True]
    assert step.action == loop.CONTINUE and len(respondent.calls) == qt.used(rig.session) == 1
    assert "calc.add(-2, -3)" in respondent.calls[0][0]
    decision = of(events(rig.frame), "control_decision")[-1]
    (sent,) = of(events(rig.frame), "question_dispatched")
    assert decision.data["action"] == "ask" and sent.data["candidate_event"] == decision.event_id


def test_c_blocking_reply_answer_cannot_hold_the_stop_lock(tmp_path, sink, monkeypatch):
    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    validating, release, finished, returned = (threading.Event() for _ in range(4))
    errors, steps = [], []

    class Answer(bytes):
        def block(self):
            validating.set()
            release.wait(3)
            returned.set()

        def __len__(self):
            self.block()
            return super().__len__()

        def __bytes__(self):
            self.block()
            return memoryview(self).tobytes()

    qt.mount(Respondent(qt.Reply("answered", Answer(b"inert answer"))))
    pending_stop(tmp_path, sink[0], monkeypatch)

    def stop():
        try:
            steps.append(loop.advance(tmp_path, TASK, "HEAD", tmp_path))
        except BaseException as exc:
            errors.append(exc)
        finally:
            finished.set()

    worker = threading.Thread(target=stop)
    worker.start()
    try:
        assert validating.wait(2), "answer validation was not reached"
        assert finished.wait(0.35), "answer validation held the Stop lock beyond its 50 ms deadline"
        assert not errors and steps[0].action == loop.CONTINUE
        with loop._held(tmp_path):
            pass
        (received,) = [r for r in sink[1] if r.kind == "question_received"]
        assert received.data["result"] == "error" and received.data["seconds"] >= 0.05
        assert not (tmp_path / qt.ANSWERS).exists()
    finally:
        release.set()
        worker.join(4)
    assert returned.wait(1) and not worker.is_alive()
    assert not (tmp_path / qt.ANSWERS).exists()
    assert len([r for r in sink[1] if r.kind == "question_received"]) == 1


@pytest.mark.parametrize("failure", ["slot", "dispatch-raise", "dispatch-missing"])
@pytest.mark.parametrize("prior_used", [0, 1])
def test_d_failed_dispatch_writes_defer_and_preserve_slots(tmp_path, sink, monkeypatch, failure, prior_used):
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    if prior_used:
        (tmp_path / qt.SLOTS).write_bytes(b'{"used": 1, "retained": "untouched"}')
    previous = (tmp_path / qt.SLOTS).read_bytes() if prior_used else None
    pending_stop(tmp_path, sink[0], monkeypatch)
    original_write, original_event = Path.write_bytes, session_frame.write

    def disk_full(path, body):
        if failure == "slot" and path == tmp_path / qt.SLOTS:
            raise OSError(28, "injected disk full")
        return original_write(path, body)

    def event_write(boundary, kind, data, **kwargs):
        if failure.startswith("dispatch") and kind == "question_dispatched":
            if failure == "dispatch-raise":
                raise OSError(28, "injected dispatch write failure")
            return WriteResult("missing", missing=("append_failed",))
        return original_event(boundary, kind, data, **kwargs)

    monkeypatch.setattr(Path, "write_bytes", disk_full)
    monkeypatch.setattr(session_frame, "write", event_write)
    step = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert step.action == loop.CONTINUE
    assert not respondent.calls
    assert [r.data["action"] for r in sink[1] if r.kind == "control_decision"] == ["defer"]
    assert not [r for r in sink[1] if r.kind == "question_dispatched"]
    assert qt.used(tmp_path) == prior_used
    assert ((tmp_path / qt.SLOTS).read_bytes() if (tmp_path / qt.SLOTS).exists() else None) == previous
