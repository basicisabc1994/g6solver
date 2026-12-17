"""Adversarial review 3. Run only with run.py REV, loading the archived production tree."""
from contextlib import contextmanager
from types import SimpleNamespace
from pathlib import Path
import hashlib
import json
import threading
import time

import pytest

from g6.core.llm import NoModel
from g6.harness import completion_loop as loop, control, control_data, question_transport as qt
from g6.harness import patch_review, session_frame
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_stop_ask import ADMITTED, Respondent
from tests.harness.test_stop_ask_repair1 import candidate
from tests.harness.test_control_review import rig, TASK, events, of
from tests.harness.test_control_data import scope_table
from tests.harness.test_patch_review import ADD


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
def pending(folder, sink, monkeypatch):
    boundary, rows = sink
    chosen = candidate()
    decided = control.decide({"outside_scope": True, "contradiction": True}, None, "defect_detected",
        admitted=ADMITTED, continuable=True, candidates=[chosen])
    assert decided["action"] == "ask"
    monkeypatch.setattr(control, "_frame", lambda: SimpleNamespace(boundary=boundary))
    monkeypatch.setattr(loop, "_patch_now", lambda root, base: "a" * 64)
    with control.stopping(folder, ""):
        control._STOP.get()[2].update(review_event="d" * 64, boundary=boundary, candidates=[chosen],
            review={"root": folder, "base": "HEAD"})
        control._save(folder, {"action": "ask", "calibrated": True, "used": 0, "pending": True,
            "review_event": "d" * 64, "decided": decided, "artifact": "e" * 64,
            "links": {"competence_event": "f" * 64}})
        yield


def selected(folder, sink):
    return qt.ask_selected(sink[0], folder, [candidate()], artifact="e" * 64,
        candidate_event="d" * 64, pre_checkpoint_sha256="a" * 64)


def test_slot_write_failure_does_not_consume_an_unsent_ask(tmp_path, sink, monkeypatch):
    """Fault injection: the ledger reads normally, but its write raises disk-full before sending."""
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    original_write = Path.write_bytes
    def disk_full(path, data):
        if path == tmp_path / qt.SLOTS:
            raise OSError(28, "review fixture: no space left on device")
        return original_write(path, data)
    monkeypatch.setattr(Path, "write_bytes", disk_full)
    # LEAD NOTE 2026-12-10 (w2b fu4 r3, notes 1-2: a pre-spend failure is unknown, nothing spent): the slot write
    # fails before any decision is confirmed: STOP/question_recovery_unknown (was CONTINUE with a spent defer),
    # nothing spent, ledger bytes identical, no control_decision; not sticky (the next Stop sends the ask).
    from tests.harness.test_stop_ask_fu import question_files
    from tests.harness.test_stop_ask_fu import next_sidecar, slot_state, start_owners, unsent_sidecar  # (sidecar ruling)
    ledger, repairs = question_files(tmp_path), loop._load(tmp_path).get("check_repairs", 0)
    owners, before = start_owners(monkeypatch), slot_state(tmp_path)  # LEAD NOTE 2026-12-10 (sidecar ruling)
    with pending(tmp_path, sink, monkeypatch):
        step = control.stop_or_ask(tmp_path, loop.Step(loop.STOP, "report"))
    assert step.action == loop.STOP and step.code == control.RECOVERY_UNKNOWN
    assert control._load(tmp_path).get("used", 0) == 0
    assert loop._load(tmp_path).get("check_repairs", 0) == repairs and question_files(tmp_path) == ledger
    assert respondent.calls == []
    assert not [r for r in sink[1] if r.kind == "question_dispatched"]
    actions = [r.data["action"] for r in sink[1] if r.kind == "control_decision"]
    assert actions == [], f"unsent ask consumed: {actions}; state={control._load(tmp_path)}"
    monkeypatch.setattr(Path, "write_bytes", original_write)
    monkeypatch.setattr(loop, "settle", lambda: None)

    def advance(*args):
        with pending(tmp_path, sink, monkeypatch):
            return control.stop_or_ask(tmp_path, loop.Step(loop.STOP, "report"))
    monkeypatch.setattr(loop, "_advance", advance)
    faulted = unsent_sidecar(tmp_path, owners, before)  # LEAD NOTE 2026-12-10 (w2b fu4 r3, sidecar ruling)
    again = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    next_sidecar(tmp_path, owners, faulted)  # LEAD NOTE 2026-12-10 (w2b fu4 r3, sidecar ruling)
    assert again.action == loop.CONTINUE and again.code not in (control.RECOVERY_UNKNOWN, control.RECOVERY_REFUSED)
    assert len(respondent.calls) == 1
    assert [r.data["action"] for r in sink[1] if r.kind == "control_decision"] == ["ask"]


@pytest.mark.xfail(strict=True, reason="known limit: in-process reply validation can hold Stop beyond its deadline")
def test_reply_validation_cannot_hold_stop_lock_past_deadline(tmp_path, sink, monkeypatch):
    """ask returns a Reply, then a bytes subclass stalls __len__ during validation under reply_lock."""
    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    monkeypatch.setattr(loop, "settle", lambda: None)
    validating, release, finished = (threading.Event() for _ in range(3))
    failures = []
    class Answer(bytes):
        def __len__(self):
            validating.set()
            release.wait(3)
            return super().__len__()
    class Respondent:
        def ask(self, question, binding):
            return qt.Reply("answered", Answer(b"inert answer"))
    qt.mount(Respondent())
    def advance(*args):
        with pending(tmp_path, sink, monkeypatch):
            return control.stop_or_ask(tmp_path, loop.Step(loop.STOP, "report"))
    monkeypatch.setattr(loop, "_advance", advance)
    def run():
        try:
            loop.advance(tmp_path, TASK, "HEAD", tmp_path)
        except BaseException as exc:
            failures.append(exc)
        finally:
            finished.set()
    worker = threading.Thread(target=run)
    worker.start()
    try:
        assert validating.wait(2), "Reply validation was not reached"
        assert finished.wait(0.35), "returned Reply validation held the real Stop lock past 50 ms"
        assert not failures, failures
    finally:
        release.set()
        worker.join(4)


@pytest.mark.xfail(strict=True, reason="known limit: a real differential review can finish without delivering its question")
def test_real_wire_review_without_execution_shims(rig, monkeypatch):
    """No patched review, search, runner, receipt or candidate-producing code; only calibration inputs."""
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    monkeypatch.setattr(control, "cell_inputs", __import__("tests.harness.test_control_review",
        fromlist=["REAL_CELL"]).REAL_CELL)
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: scope_table(
        control_data.feature_cell("other", "module", "no", "high", 0)))
    respondent = Respondent(qt.Reply("answered", b"Use the sum."))
    qt.mount(respondent)
    wire = {"id": "D1", "template": "differential.v1", "requirement_id": "R", "intent": "change",
        "bindings": {"function": "calc.add", "mode": "outputs", "calls": [{"args": [-2, -3]}]}}
    try:
        with session_frame.use(rig.frame), control.stopping(rig.session, ""):
            with control.reviewing("stop", rig.root, "HEAD", TASK):
                reply = patch_review.review_patch(rig.root, task=TASK, base="HEAD",
                    requirements=[{"id": "R", "text": TASK, "checks": [ADD]}],
                    template_instances=[wire], llm=NoModel(), search={"propose": False, "test_adequacy": False})
            step = control.stop_or_ask(rig.session, loop.Step(loop.STOP, "report"))
        assert "assessment" in reply, reply
        activities = reply["assessment"].get("completion", {}).get("activities", [])
        assert len(respondent.calls) == 1, json.dumps(activities, default=str)
        assert qt.used(rig.session) == 1 and step.action == loop.CONTINUE
        assert of(events(rig.frame), "control_decision")[-1].data["action"] == "ask"
    finally:
        qt.mount(None)
