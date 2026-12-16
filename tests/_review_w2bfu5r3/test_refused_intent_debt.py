"""Review 3 of w2b fu5, look-hard (d) suspicion 2 and (a): repair 3 moved the debt into the retained start intent
(write-ahead carrier) when the .state owed-record write fails, and made a REFUSED gate repay an owed answer before
the operator step. The refused-gate repayment (control.py _question_recovery_check) reads ONLY held["state"]
["owed_answer"]. When the session reaches REFUSED by T9 while the answer is still carried only by the intent, the
refused gate returns evidence_present without copying or repaying it, so the documented operator step (remove the
reconciled recovery sidecars) deletes the only debt record.
"""
import json

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink  # noqa: F401
from tests.harness.test_stop_ask_fu4_repair1 import ordinary
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64


def run(folder):
    return loop.advance(folder, TASK, "HEAD", folder)


def test_refused_gate_repays_an_intent_carried_answer(tmp_path, attributed_sink, monkeypatch):  # noqa: F811
    boundary, rows = attributed_sink
    pending_stop(tmp_path, boundary, monkeypatch)
    qt.mount(Respondent(qt.Reply("answered", b"intended fixture")))
    real = qt._atomic_slot_file

    def fail(path, data):
        if path.name == qt.SLOTS + ".state" and b"owed_answer" in data:
            raise OSError("owed record write unavailable")
        return real(path, data)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_atomic_slot_file", fail)
        first = run(tmp_path)
    assert (first.action, first.code) == (loop.CONTINUE, "")
    received = next(r for r in rows if r.kind == "question_received")
    carrier = tmp_path / (qt.SLOTS + ".intent")
    assert json.loads(carrier.read_bytes())["owed_answer"]["answer_event"] == received.event_id
    ordinary(tmp_path, monkeypatch)

    def transient(*args, **kwargs):
        raise OSError("owned recovery read temporarily unavailable")

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_open_slots", transient)
        for count in range(1, control.MAX_RECOVERY_FAILURES + 1):
            step = run(tmp_path)
            assert control._load(tmp_path)["recovery_failures"] == count
    assert step.code == control.RECOVERY_REFUSED
    # Faults gone. A refused gate must repay the owed answer before the operator removes sidecars.
    refused = run(tmp_path)
    assert refused.code == control.RECOVERY_REFUSED
    pending = json.loads((tmp_path / qt.SLOTS).read_bytes()).get("pending")
    record = tmp_path / (qt.SLOTS + ".state")
    in_state = json.loads(record.read_bytes()).get("owed_answer") if record.exists() else None
    assert pending == {"answer_event": received.event_id, "pre": H}, (
        f"REFUSED with the debt only in {carrier.name} (exists={carrier.exists()}); .state owed={in_state!r}; "
        f"primary pending={pending!r}")
