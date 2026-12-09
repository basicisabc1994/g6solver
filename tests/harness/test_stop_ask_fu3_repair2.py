# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair 2: primary freshness, strict admission and truthful Stop refusals.

LEAD NOTE 2026-12-09 (w2b fu3 r2, ruling 2): twenty test_strict_intent_schema_refuses_before_any_write cases
are PRESERVATION CONTROLS, not repair evidence; they pass at the base (29641b63) by design: [version-4],
[request_id-5], [owner-6], [prior_owner-7], [ledger-8], [ledger_id-9], [reservation-10], [backup-11],
[generation-12], [absent-13], [restore_sha256-14], [published-15], [channel-16], [reason-17],
[dispatch_event-18], [step-19], [reservation.used-26], [reservation.record_id-27], [owner.request_id-30] and
[owner.nonce-31]; and test_control_audit_inventory_old_triggers (control-review emissions, untouched by fu3).
Every other case fails at the base, including test_question_stop_audit_inventory_old_triggers,
which now also covers the unreadable-primary cap_refused trigger and Stop after a recovery refusal.
"""
import ast
import inspect
import json
import threading
import time
from pathlib import Path

import pytest

from g6.harness import completion_loop as loop, control, precoding, question_transport as qt, session_frame
from tests.harness.test_control_review import (
    ARTIFACT, OVERCLAIM, TASK, assessed, diagnosed, events, of, rig,  # noqa: F401
)
from tests.harness.test_stop_ask import ADMITTED, Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair1 import ProcessCrash, evidence, send
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
OLD = (b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64
       + b'", "pre": "' + b"8" * 64 + b'"}, "extra": [7] }\n')
REFUSED = "question_recovery_refused"


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


def suspended(folder, boundary, monkeypatch, protocol):
    slot = folder / qt.SLOTS
    slot.write_bytes(OLD)
    with monkeypatch.context() as fault:
        if protocol == "start":
            fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
            fault.setattr(qt, "_recover_start", lambda path: None)
            assert send(boundary, folder).status == "unavailable"
        else:
            def cut(*args):
                raise ProcessCrash()

            fault.setattr(qt, "_finish_slots", cut)
            with pytest.raises(ProcessCrash):
                qt.checkpoint(boundary, folder, H)
    return {name: data for name, data in evidence(folder).items() if name != qt.SLOTS}


@pytest.mark.parametrize("damage", ["malformed", "unreadable"])
def test_unreadable_primary_preserves_cap_audit_trigger(tmp_path, sink, monkeypatch, damage):
    boundary, rows = sink
    qt.mount(Respondent(qt.Reply("not_stated")))
    assert send(boundary, tmp_path).status == "sent"
    slot = tmp_path / qt.SLOTS
    if damage == "malformed":
        slot.write_bytes(b"not json")
    before = slot.read_bytes()
    read = Path.read_bytes

    def denied(path):
        if path == slot:
            raise OSError("injected primary read failure")
        return read(path)

    if damage == "unreadable":
        monkeypatch.setattr(Path, "read_bytes", denied)
    count = len(rows)
    result = send(boundary, tmp_path)
    assert result.status == "cap_refused"
    assert read(slot) == before
    assert [(r.kind, r.data.get("status")) for r in rows[count:]] == [
        ("question_dispatched", "cap_refused")]


@pytest.mark.parametrize("protocol", ["start", "checkpoint"])
def test_older_authentic_sidecars_never_refund_a_confirmed_send(tmp_path, sink, monkeypatch, protocol):
    respondent = Respondent(*[qt.Reply("not_stated") for _ in range(4)])
    qt.mount(respondent)
    captured = suspended(tmp_path, sink[0], monkeypatch, protocol)
    assert qt.used(tmp_path) == 1
    assert send(sink[0], tmp_path).status == "sent"
    slot = tmp_path / qt.SLOTS
    confirmed = slot.read_bytes()
    for name, data in captured.items():
        (tmp_path / name).write_bytes(data)
    before, count = evidence(tmp_path), len(sink[1])
    assert [qt.used(tmp_path) for _ in range(3)] == [2, 2, 2]
    assert slot.read_bytes() == confirmed
    assert send(sink[0], tmp_path).result == REFUSED
    assert qt.checkpoint(sink[0], tmp_path, H) == REFUSED
    assert evidence(tmp_path) == before and len(sink[1]) == count
    assert len(respondent.calls) == 1


@pytest.mark.parametrize("protocol", ["start", "checkpoint"])
def test_current_generation_sidecars_still_recover(tmp_path, sink, monkeypatch, protocol):
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    suspended(tmp_path, sink[0], monkeypatch, protocol)
    primary = json.loads((tmp_path / qt.SLOTS).read_bytes())
    for name, data in evidence(tmp_path).items():
        if name != qt.SLOTS:
            assert json.loads(data)["generation"] == primary["generation"]
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert (tmp_path / qt.SLOTS).read_bytes() == OLD
    assert not respondent.calls
    assert not [r for r in sink[1] if r.kind == "question_received"]


def test_every_confirmed_send_advances_primary_generation(tmp_path, sink):
    qt.mount(Respondent(*[qt.Reply("not_stated") for _ in range(3)]))
    generations = []
    for _ in range(3):
        assert send(sink[0], tmp_path).status == "sent"
        generations.append(json.loads((tmp_path / qt.SLOTS).read_bytes())["generation"])
    assert generations[0] > 0 and generations[0] < generations[1] < generations[2]


DAMAGE = [
    ("boundary", {}),
    ("boundary", dict(project=None, task=None, run=None, session_id=None, phase=None, invocation_id=None, extra="x")),
    *[("version", v) for v in (True, 1.0, "1")],
    ("request_id", 1), ("owner", []), ("prior_owner", False), ("ledger", []),
    ("ledger_id", []), ("reservation", []), ("backup", 1), ("generation", True),
    ("absent", 0), ("restore_sha256", []), ("published", 1), ("channel", []),
    ("reason", []), ("dispatch_event", []), ("step", []),
    *[("boundary." + k, 3) for k in ("project", "task", "run", "session_id", "phase", "invocation_id")],
    ("reservation.used", True), ("reservation.record_id", 2),
    ("reservation.generation", True), ("reservation.generation", 1.0),
    ("owner.request_id", 3), ("owner.nonce", []),
    ("extra", 1),
    *[("missing_boundary." + k, None)
      for k in ("project", "task", "run", "session_id", "phase", "invocation_id")],
]


@pytest.mark.parametrize("field,value", DAMAGE, ids=[f"{k}-{i}" for i, (k, _) in enumerate(DAMAGE)])
def test_strict_intent_schema_refuses_before_any_write(tmp_path, sink, monkeypatch, field, value):
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    suspended(tmp_path, sink[0], monkeypatch, "start")
    path = tmp_path / (qt.SLOTS + ".intent")
    intent = json.loads(path.read_bytes())
    keys = field.split(".")
    if keys[0] == "missing_boundary":
        intent["boundary"].pop(keys[-1])
    else:
        target = intent if len(keys) == 1 else intent[keys[0]]
        target[keys[-1]] = value
    path.write_bytes(json.dumps(intent).encode())
    qt._START_BOUNDARIES.pop(tmp_path / qt.SLOTS, None)
    before, count = evidence(tmp_path), len(sink[1])
    assert send(sink[0], tmp_path).result == REFUSED
    assert qt.checkpoint(sink[0], tmp_path, H) == REFUSED
    assert evidence(tmp_path) == before and len(sink[1]) == count
    assert not respondent.calls


def test_stop_refusal_is_terminal_and_has_no_control_decision(tmp_path, sink, monkeypatch):
    qt.mount(Respondent(qt.Reply("not_stated")))
    suspended(tmp_path, sink[0], monkeypatch, "start")
    path = tmp_path / (qt.SLOTS + ".intent")
    intent = json.loads(path.read_bytes())
    intent["owner"] = None
    path.write_bytes(json.dumps(intent).encode())
    before, count = evidence(tmp_path), len(sink[1])
    pending_stop(tmp_path, sink[0], monkeypatch)
    result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert result.action == loop.STOP and result.code == REFUSED
    assert control._load(tmp_path)["status"] == REFUSED
    assert evidence(tmp_path) == before
    assert not sink[1][count:]  # No dispatch, receive, cancellation, checkpoint or control_decision.


def _primary_and_refusal_triggers(tmp_path, boundary, rows, monkeypatch):
    """LEAD NOTE 2026-12-09 (w2b fu3 r2, ruling 2): the inventories also cover the two triggers fu3 changed.

    An unreadable PRIMARY ledger still emits question_dispatched(status=cap_refused) (the :212 trigger), and a
    Stop after question_recovery_refused ends with that refusal and emits no control_decision. Both fail at
    29641b63, so the inventories are evidence, not controls.
    """
    unreadable = tmp_path / "unreadable-primary"
    unreadable.mkdir()
    qt.mount(Respondent(qt.Reply("not_stated")))
    assert send(boundary, unreadable).status == "sent"
    (unreadable / qt.SLOTS).write_bytes(b"not json")
    count = len(rows)
    assert send(boundary, unreadable).status == "cap_refused"
    assert [(r.kind, r.data.get("status")) for r in rows[count:]] == [("question_dispatched", "cap_refused")]
    refused = tmp_path / "refused-stop"
    refused.mkdir()
    qt.mount(Respondent(qt.Reply("not_stated")))
    suspended(refused, boundary, monkeypatch, "start")
    path = refused / (qt.SLOTS + ".intent")
    intent = json.loads(path.read_bytes())
    intent["owner"] = None
    path.write_bytes(json.dumps(intent).encode())
    count = len(rows)
    pending_stop(refused, boundary, monkeypatch)
    result = loop.advance(refused, TASK, "HEAD", refused)
    assert result.action == loop.STOP and result.code == REFUSED
    assert "control_decision" not in [r.kind for r in rows[count:]]


def test_question_stop_audit_inventory_old_triggers(tmp_path, sink, monkeypatch):
    """cap_refused is a question_dispatched status, never a separate event kind."""
    boundary, rows = sink
    qt.mount(Respondent(qt.Reply("answered", b"answer"), qt.Reply("not_stated")))
    assert send(boundary, tmp_path).status == "sent"
    assert qt.checkpoint(boundary, tmp_path, H) == "no_change"
    with monkeypatch.context() as fault:
        fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
        assert send(boundary, tmp_path).status == "unavailable"
    assert rows[-1].kind == "question_dispatch_cancelled"
    assert rows[-1].data["reason"] == "worker_not_started"
    assert send(boundary, tmp_path, _before_dispatch=lambda _: False).status == "unavailable"
    assert rows[-1].kind == "question_dispatch_cancelled"
    assert rows[-1].data["reason"] == "decision_unrecorded"
    qt.mount(None)
    assert send(boundary, tmp_path).status == "unavailable"
    assert send(boundary, tmp_path).status == "unavailable"
    assert send(boundary, tmp_path).status == "cap_refused"
    assert rows[-1].data["status"] == "cap_refused"
    assert {r.kind for r in rows} == {
        "question_dispatched", "question_received", "question_dispatch_cancelled", "answer_checkpoint"}
    stop = tmp_path / "successful-stop"
    stop.mkdir()
    qt.mount(Respondent(qt.Reply("not_stated")))
    pending_stop(stop, boundary, monkeypatch)
    count = len(rows)
    assert loop.advance(stop, TASK, "HEAD", stop).action == loop.CONTINUE
    assert [r.kind for r in rows[count:]] == ["question_dispatched", "control_decision", "question_received"]
    assert rows[count + 1].data["action"] == "ask"
    # Ordinary withdrawn Stop still records its deferral; refusal is tested separately above.
    qt.mount(Respondent(qt.Reply("not_stated")))
    pending_stop(tmp_path, boundary, monkeypatch, withdraw_at="before-stop")
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).action == loop.CONTINUE
    assert rows[-1].kind == "control_decision" and rows[-1].data["action"] == "defer"
    # Inventory every literal emission in the two modules at the pre-fu3 baseline.
    expected = {
        "question_dispatch_cancelled", "question_dispatched", "question_received", "answer_checkpoint",
        "requirement_inventory", "intent_requirement", "plan_risk", "confidence_assessed",
        "overclaim_observed", "claim_fingerprint", "check_observed",
    }
    found = set()
    for module in (qt, control):
        for node in ast.walk(ast.parse(inspect.getsource(module))):
            if not isinstance(node, ast.Call) or len(node.args) < 2:
                continue
            if isinstance(node.args[1], ast.Constant) and node.args[1].value in expected:
                found.add(node.args[1].value)
    assert found == expected  # control_decision is emitted through control_data.write_decision.
    # LEAD NOTE 2026-12-09 (w2b fu3 r2, ruling 2): the unreadable-primary and Stop-refusal triggers.
    triggers = tmp_path / "fu3-triggers"
    triggers.mkdir()
    _primary_and_refusal_triggers(triggers, boundary, rows, monkeypatch)


def test_control_audit_inventory_old_triggers(diagnosed, monkeypatch):
    """All pre-fu3 control emissions, including the adapters called by Stop."""
    rig = diagnosed
    frame = rig.frame
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    item = precoding.Item("Keep addition", requirement_sha256=H)
    inventory = precoding.Inventory(items=(item,), status="complete", hypotheses=(
        {"failure_mode": "regression", "requirement": 0},))
    with session_frame.use(frame):
        control.inventory(frame, inventory, inventory_sha256=H, events=frame._events(), chain=[],
                          root=rig.root, base="HEAD", deadline=time.monotonic() + 60)
        after_inventory = events(frame)
        assert {"requirement_inventory", "intent_requirement", "plan_risk"} <= {e.kind for e in after_inventory}
        with control.reviewing("stop", rig.root, "HEAD", TASK):
            control.review_observed(assessed(), OVERCLAIM, ARTIFACT)
        reviewed = events(frame)[len(after_inventory):]
        expected_review = {"competence_assessed", "mode_selected", "budget_snapshot", "review_invoked",
                           "self_view", "confidence_assessed", "overclaim_observed", "claim_fingerprint",
                           "signal_calibration", "control_decision"}
        assert expected_review <= {e.kind for e in reviewed}
        kinds = [e.kind for e in reviewed]
        assert kinds.index("competence_assessed") < kinds.index("mode_selected") < kinds.index("review_invoked")
        assert kinds.index("confidence_assessed") < kinds.index("control_decision")
        before_diagnosis = len(events(frame))
        control.diagnosis(rig.root, TASK, "HEAD", assessed(), deadline=time.monotonic() + 60)
        # prediction and hypothesis_reassessed are task record events, rather than typed session events.
        assert rig.legacy("prediction") and rig.legacy("hypothesis_reassessed")
        assert of(events(frame)[before_diagnosis:], "check_observed")
