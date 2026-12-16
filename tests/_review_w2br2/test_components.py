"""Runnable component checks with an in-memory event sink, real files and OS Stop lock.

No Git scratch directory or model is involved. The pending decision has exactly
the shape _events writes; only event persistence and tree reads are stand-ins.
"""
from contextlib import contextmanager
from types import SimpleNamespace
import hashlib
import inspect
import json
import threading
import time

import pytest
from g6.harness import behaviour_question as bq, completion_loop as loop, control, question_transport as qt
from g6.harness import session_frame, verification_templates as vt
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_stop_ask import ADMITTED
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
    yield boundary, rows
    qt.mount(None)


@contextmanager
def pending(session, sink, monkeypatch):
    boundary, rows = sink
    chosen = candidate()
    supplied = {"candidates": [chosen]} if "candidates" in inspect.signature(control.decide).parameters else {}
    decided = control.decide({"outside_scope": True, "contradiction": True}, None, "defect_detected",
                             admitted=ADMITTED, continuable=True, **supplied)
    state = {"action": decided["action"], "calibrated": decided["calibrated"], "needed": decided["needed"],
             "used": 0, "review_event": "d" * 64, "pending": True, "decided": decided,
             "links": {"competence_event": "f" * 64}, "artifact": "e" * 64, "pre_checkpoint": "a" * 64}
    monkeypatch.setattr(control, "_frame", lambda: SimpleNamespace(boundary=boundary))
    monkeypatch.setattr(loop, "_patch_now", lambda root, base: "a" * 64)
    with control.stopping(session, ""):
        control._STOP.get()[2].update(review_event="d" * 64, boundary=boundary, candidates=[chosen],
                                    review={"root": session, "base": "HEAD"})
        control._save(session, state)
        yield


def test_transport_withdrawal_does_not_spend_a_slot_or_record_ask(tmp_path, sink, monkeypatch):
    class Respondent:
        def ask(self, text, binding):
            pytest.fail("withdrawn transport called")
    qt.mount(Respondent())
    with pending(tmp_path, sink, monkeypatch):
        qt.mount(None)
        step = control.stop_or_ask(tmp_path, loop.Step(loop.STOP, "report"))
    assert step.action == loop.CONTINUE
    observed = (qt.used(tmp_path), [r.data["action"] for r in sink[1] if r.kind == "control_decision"],
                [r.data["status"] for r in sink[1] if r.kind == "question_dispatched"])
    assert observed == (0, ["defer"], []), observed


def test_stop_rechecks_tree_when_asking_and_next_review_supplies_after_checkpoint(tmp_path, sink, monkeypatch):
    (tmp_path / qt.ANSWERS).mkdir()
    class Respondent:
        def ask(self, text, binding):
            return qt.Reply("answered", b"A")
    qt.mount(Respondent())
    with pending(tmp_path, sink, monkeypatch):
        monkeypatch.setattr(loop, "_patch_now", lambda root, base: "c" * 64)
        control.stop_or_ask(tmp_path, loop.Step(loop.STOP, "report"))
    (sent,) = [r for r in sink[1] if r.kind == "question_dispatched"]
    assert sent.data["pre_checkpoint_sha256"] == "c" * 64  # not pending review's a*64
    assert not [r for r in sink[1] if r.kind == "answer_checkpoint"]
    assert qt.checkpoint(sink[0], tmp_path, "c" * 64) == "no_change"
    (checkpoint,) = [r for r in sink[1] if r.kind == "answer_checkpoint"]
    assert checkpoint.data["pre_checkpoint_sha256"] == checkpoint.data["post_checkpoint_sha256"] == "c" * 64


@pytest.mark.parametrize("transport,candidate_supplied", [(True, False), (False, True), (True, True)])
def test_decision_requires_transport_and_candidate(transport, candidate_supplied):
    qt.mount(SimpleNamespace(ask=lambda text, binding: qt.Reply("not_stated")) if transport else None)
    supplied = {"candidates": [candidate()] if candidate_supplied else []} \
        if "candidates" in inspect.signature(control.decide).parameters else {}
    try:
        decided = control.decide({"outside_scope": True, "contradiction": True}, None, "defect_detected",
                                 admitted=ADMITTED, continuable=True, **supplied)
        assert decided["action"] == ("ask" if transport and candidate_supplied else "defer")
    finally:
        qt.mount(None)


def test_lead_e2e_payload_is_accepted_as_a_request():
    one = vt.TemplateInstance(id="D1", template="differential.v1", requirement_id="R", intent="change",
        bindings={"function": "calc.add", "mode": "outputs", "calls": [{"args": [-2, -3]}]})
    # This is precisely the serialization used by repair 2's advertised end-to-end test.
    # LEAD NOTE 2026-12-09 (w2b fu, ruling b): the wire payload excludes producer-owned provenance;
    # production keeps rejecting caller-supplied provenance.
    accepted = vt.template_instances([one.model_dump(exclude={"provenance"})], {"R"})
    assert len(accepted) == 1


def test_valid_wire_change_instance_is_accepted():
    accepted = vt.template_instances([{"id": "D1", "template": "differential.v1", "requirement_id": "R",
        "intent": "change", "bindings": {"function": "calc.add", "mode": "outputs",
                                              "calls": [{"args": [-2, -3]}]}}], {"R"})
    assert accepted[0].intent == "change" and accepted[0].provenance == "stated"


def test_hanging_dispatch_waits_full_deadline_releases_real_lock_and_publishes_no_late_reply(tmp_path, sink, monkeypatch):
    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    monkeypatch.setattr(loop, "settle", lambda: None)
    entered, release, returned, finished = (threading.Event() for _ in range(4))
    failures, steps = [], []
    class Hanging:
        def ask(self, text, binding):
            entered.set()
            release.wait(3)
            returned.set()
            return qt.Reply("answered", b"late")
    qt.mount(Hanging())
    def advance(*args):
        with pending(tmp_path, sink, monkeypatch):
            # pending's context must stay alive through the real stop_or_ask call.
            return control.stop_or_ask(tmp_path, loop.Step(loop.STOP, "report"))
    monkeypatch.setattr(loop, "_advance", advance)
    def stop():
        try:
            steps.append(loop.advance(tmp_path, "Repair addition", "HEAD", tmp_path))
        except BaseException as exc:
            failures.append(exc)
        finally:
            finished.set()
    worker = threading.Thread(target=stop)
    worker.start()
    try:
        assert entered.wait(3)
        assert finished.wait(0.5), "Stop session lock held past MAX_SECONDS"
        assert not failures, failures
        assert steps[0].action == loop.CONTINUE
        with loop._held(tmp_path):
            pass
        (received,) = [r for r in sink[1] if r.kind == "question_received"]
        assert received.data["result"] == "error"
        assert received.data["seconds"] >= qt.MAX_SECONDS, received.data
    finally:
        release.set()
        worker.join(5)
        assert returned.wait(1)
    held = (tmp_path / qt.SLOTS).read_bytes()
    events = list(sink[1])
    time.sleep(0.03)
    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling B): record_id is the SHA-256 of the initial (absent, so empty) primary bytes.
    # LEAD NOTE 2026-12-09 (w2b fu3 r2, ruling 1): the primary records its transaction generation; exactly 1 here.
    assert json.loads(held) == {"used": 1, "record_id": hashlib.sha256(b"").hexdigest(), "generation": 1}
    assert (tmp_path / qt.SLOTS).read_bytes() == held
    assert sink[1] == events
    assert not (tmp_path / qt.ANSWERS).exists()


def test_worker_exception_uses_slot_records_error(tmp_path, sink):
    class Broken:
        def ask(self, text, binding):
            raise RuntimeError("worker failed")
    qt.mount(Broken())
    reply = qt.ask_selected(sink[0], tmp_path, [candidate()], artifact="e" * 64,
                            candidate_event="d" * 64, pre_checkpoint_sha256="a" * 64)
    assert reply.result == "error" and qt.used(tmp_path) == 1
    assert [r.data["result"] for r in sink[1] if r.kind == "question_received"] == ["error"]


def test_no_candidate_spends_nothing_and_exact_question_is_selected(tmp_path, sink):
    calls = []
    class Respondent:
        def ask(self, text, binding):
            calls.append(text)
            return qt.Reply("not_stated")
    qt.mount(Respondent())
    assert qt.ask_selected(sink[0], tmp_path, [], artifact="e" * 64,
                          candidate_event="d" * 64, pre_checkpoint_sha256="a" * 64) is None
    assert qt.used(tmp_path) == 0 and not sink[1]
    chosen = candidate()
    qt.ask_selected(sink[0], tmp_path, [chosen], artifact="e" * 64,
                    candidate_event="d" * 64, pre_checkpoint_sha256="a" * 64)
    assert calls == [bq.question_text(chosen.questions("e" * 64)[0])]
    assert qt.used(tmp_path) == 1


def test_answer_completed_within_deadline_is_not_rejected_by_clock_quantisation(tmp_path, sink, monkeypatch):
    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    observations = []
    for index in range(24):
        folder = tmp_path / str(index)
        folder.mkdir()
        (folder / qt.ANSWERS).mkdir()
        returned = threading.Event()
        timing = {}
        class Timely:
            def ask(self, text, binding):
                time.sleep(0.048)
                timing["reply_at"] = time.perf_counter()
                returned.set()
                return qt.Reply("answered", b"A")
        qt.mount(Timely())
        began = time.perf_counter()
        dispatched = qt.ask_selected(sink[0], folder, [candidate()], artifact="e" * 64,
            candidate_event="d" * 64, pre_checkpoint_sha256="a" * 64)
        dispatch_elapsed = time.perf_counter() - began
        assert returned.wait(1)
        # Count only calls whose *whole* selection/send/reply finished in the allowance,
        # excluding scheduling delays and time consumed before transport.ask entered.
        reply_elapsed = timing["reply_at"] - began
        received = [r for r in sink[1] if r.kind == "question_received"][-1]
        observations.append({"result": dispatched.result, "reply_s": reply_elapsed,
                             "dispatch_s": dispatch_elapsed, "recorded_s": received.data["seconds"]})
    wrongly_rejected = [o for o in observations if o["dispatch_s"] < qt.MAX_SECONDS and o["result"] != "answered"]
    assert not wrongly_rejected, json.dumps(wrongly_rejected[:1])


def test_reply_racing_timed_out_join_cannot_be_published(tmp_path, sink, monkeypatch):
    """Force the scheduling gap after join times out, before dispatch checks is_alive.

    The worker replies only after the original, real join has timed out with it
    still alive. This stand-in schedules the main thread after that reply, as an
    OS preemption can; it does not change either production clock.
    """
    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    original_thread = threading.Thread
    has_worker = "worker.join" in inspect.getsource(qt.dispatch)
    late_publications = []
    for index in range(24):
        folder = tmp_path / str(index)
        folder.mkdir()
        (folder / qt.ANSWERS).mkdir()
        release = threading.Event()
        timed_out = []
        transport_times = []
        began = time.perf_counter()
        class ScheduledThread(original_thread):
            def join(self, timeout=None):
                super().join(timeout)
                if timeout is not None and self.is_alive():
                    timed_out.append(True)
                    # Resume the waiter only after the physical deadline too;
                    # neither a coarse early join nor a fast release explains this reply.
                    time.sleep(max(0, transport_times[0] + qt.MAX_SECONDS + 0.001 - time.perf_counter()))
                    release.set()
                    super().join(0.5)
        class Late:
            def ask(self, text, binding):
                transport_times.append(time.perf_counter())
                release.wait(1 if has_worker else qt.MAX_SECONDS + 0.001)
                transport_times.append(time.perf_counter())
                return qt.Reply("answered", b"AFTER_JOIN_TIMEOUT")
        if has_worker:
            monkeypatch.setattr(qt.threading, "Thread", ScheduledThread)
        qt.mount(Late())
        dispatched = qt.ask_selected(sink[0], folder, [candidate()], artifact="e" * 64,
            candidate_event="d" * 64, pre_checkpoint_sha256="a" * 64)
        assert timed_out or not has_worker, "the forced schedule did not exercise a join timeout"
        if dispatched.result == "answered":
            transport_seconds = transport_times[1] - transport_times[0]
            assert transport_seconds > qt.MAX_SECONDS
            received = [r for r in sink[1] if r.kind == "question_received"][-1]
            late_publications.append({"index": index, "recorded_s": received.data["seconds"],
                                      "wall_s": time.perf_counter() - began, "join_timed_out": bool(timed_out),
                                      "transport_s": transport_seconds,
                                      "answer_file": bool(list((folder / qt.ANSWERS).glob("*.bin")))})
    assert not late_publications, json.dumps(late_publications[:1])
