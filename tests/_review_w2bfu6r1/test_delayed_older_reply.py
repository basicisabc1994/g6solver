"""Review 1 of w2b fu6, look-hard (e): R2-5b through a really delayed older reply.

fu6 closes R2-5b with the primary's ``delivered`` fence. merge_owed_answer appends an id to ``delivered`` only when
it consumes or replaces a ``pending`` answer. A delayed older reply is never pending: its dispatch is still waiting
on the transport while a newer dispatch reserves the next slot (replay consumes the older start intent, whose live
waiter is unsettled), receives its reply, is merged and is checkpointed. When the older reply then arrives inside its
own deadline, its owed record is written into .state and merge_owed_answer finds no pending answer (so ``newer`` is
False) and no fenced id, and publishes the older answer as pending AFTER the newer checkpoint was consumed.
The next review checkpoints the older answer: two answer_checkpoint rows, older after newer.
"""
import threading

from g6.harness import question_transport as qt
from tests.harness.test_stop_ask_fu3_repair3 import real_sink  # noqa: F401

H = "a" * 64


class Gated:
    """The first question waits for the test; every later one is answered at once."""

    def __init__(self):
        self.entered, self.go, self.lock, self.calls = threading.Event(), threading.Event(), threading.Lock(), 0

    def ask(self, question, binding):
        with self.lock:
            self.calls += 1
            first = self.calls == 1
        if first:
            self.entered.set()
            self.go.wait(8)
            return qt.Reply("answered", b"older answer")
        return qt.Reply("answered", b"newer answer")


def test_delayed_older_reply_cannot_return_after_newer_checkpoint(tmp_path, real_sink):  # noqa: F811
    boundary, events = real_sink
    transport = Gated()
    qt.mount(transport)
    results = {}

    def older():
        results["older"] = qt.dispatch(boundary, tmp_path, "older", candidate_event=H, pre_checkpoint_sha256=H)

    waiter = threading.Thread(target=older, daemon=True)
    waiter.start()
    try:
        assert transport.entered.wait(5), "the older question never reached the transport"
        newer = qt.dispatch(boundary, tmp_path, "newer", candidate_event=H, pre_checkpoint_sha256=H)
        assert (newer.status, newer.result, newer.ordinal) == ("sent", "answered", 2) and newer.answer_event
        assert qt.checkpoint(boundary, tmp_path, "b" * 64) == "changed"
    finally:
        transport.go.set()
        waiter.join(15)
    assert not waiter.is_alive()
    late = results["older"]
    # The older reply arrived inside its own deadline, so it is a real recorded answer.
    assert (late.status, late.result, late.ordinal) == ("sent", "answered", 1) and late.answer_event
    status = qt.checkpoint(boundary, tmp_path, "c" * 64)
    rows = [e.data["answer_event"] for e in events() if e.kind == "answer_checkpoint"]
    assert (status, rows) == ("", [newer.answer_event]), (
        f"older answer {late.answer_event[:8]} returned after the newer checkpoint {newer.answer_event[:8]} was "
        f"consumed: checkpoint={status!r}; answer_checkpoint rows={[r[:8] for r in rows]}")
