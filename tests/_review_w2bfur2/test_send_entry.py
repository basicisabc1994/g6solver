"""Reservation is not evidence that the transport worker entered ask()."""
import threading

from g6.harness import completion_loop as loop, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


def test_worker_start_failure_does_not_claim_a_send(tmp_path, sink, monkeypatch):
    boundary, rows = sink
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)

    def exhausted(self):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(threading.Thread, "start", exhausted)
    try:
        assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).action == loop.CONTINUE
        assert not respondent.calls
        cancelled = {r.data["dispatch_event"] for r in rows if r.kind == "question_dispatch_cancelled"}
        unsent = [r.data for r in rows if r.kind == "question_dispatched"
                  and r.data["status"] == "sent" and r.event_id not in cancelled]
        assert not unsent, f"worker never started, but ledger still claims sent: {unsent}"
        assert qt.used(tmp_path) == 0
        assert not [r for r in rows if r.kind == "question_received"]
    finally:
        qt.mount(None)
