"""Review 3 of w2b fu4, claims 2 and 3, look-hard (c) and (e): a committed continuation keeps the answer, a delayed
answer survives, and post-spend cleanup is retried idempotently on the next Stop.

After the worker answered and question_received is recorded, _dispatch merges the answer checkpoint
(pending.answer_event) into the primary ONCE (question_transport.py, the retained/non-retained merge). One transient
read fault of the primary at that point (a sharing violation; owned_by sees primary_error with the start intent still
present and raises RecoveryUnknown) skips the merge. _dispatch records cleanup_error via control._post_spend_error and
Stop keeps CONTINUE, but the next Stop's retry (control._question_recovery_check) only replays the start intent and
clears cleanup_error: the answer checkpoint is never merged, so answer_checkpoint can never be written for it.
"""
import json

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink  # noqa: F401
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

ANSWER = b"Yes. The fixture is the intended one."
OLD = b'{ "used": 0, "extra": [7] }\n'


def test_one_transient_primary_read_after_the_reply_keeps_the_answer(tmp_path, attributed_sink, monkeypatch):  # noqa: F811
    boundary, rows = attributed_sink
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("answered", ANSWER))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    real_bytes, failed = qt._evidence_bytes, []

    def once(path):
        if (not failed and path == slot and any(r.kind == "question_received" for r in rows)):
            failed.append(path)
            raise qt.RecoveryUnknown("question_recovery_unknown: sharing violation (transient)")
        return real_bytes(path)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_evidence_bytes", once)
        first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    received = [r for r in rows if r.kind == "question_received"]
    assert failed, "the single transient fault must be reached after the reply was recorded"
    assert len(respondent.calls) == 1 and len(received) == 1 and received[0].data["result"] == "answered"
    assert (first.action, first.code) == (loop.CONTINUE, "")
    cleanup = control._load(tmp_path).get("cleanup_error")

    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))
    following = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    pending = json.loads(slot.read_bytes()).get("pending")
    assert following.code == ""
    assert not control._load(tmp_path).get("cleanup_error")
    assert pending == {"answer_event": received[0].event_id, "pre": "a" * 64}, (
        f"answer sent and recorded, spend kept (cleanup_error was {cleanup!r}), next Stop retried and cleared "
        f"cleanup, but the primary's answer checkpoint is {pending!r}")
    assert qt.checkpoint(boundary, tmp_path, "b" * 64) == "changed"
