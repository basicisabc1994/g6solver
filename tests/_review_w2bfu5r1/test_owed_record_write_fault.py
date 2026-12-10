"""Review 1 of w2b fu5, claim 3 and look-hard (c): the owed answer must survive a transient fault on EVERY path.

fu5 moved the answer checkpoint into the existing question_slots.json.state record (owed_answer). _dispatch writes it
with owned_by(("state", "owe", ...)) right after question_received, and that write is a read-modify-write: it first
reads .state through _evidence_bytes. One transient sharing violation on that read (the same fault class as fu4r3 F2,
moved from the primary to .state) raises before owed_answer exists. _dispatch then records only cleanup_error and keeps
CONTINUE; the next Stop's gate replays the start intent and clears cleanup_error with no owed record to merge, so the
answer checkpoint is never written although the reply was sent, recorded and spent.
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


def test_one_transient_state_read_at_the_owed_record_keeps_the_answer(tmp_path, attributed_sink, monkeypatch):  # noqa: F811
    boundary, rows = attributed_sink
    slot = tmp_path / qt.SLOTS
    record = tmp_path / (qt.SLOTS + ".state")
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("answered", ANSWER))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    real_bytes, failed = qt._evidence_bytes, []

    def once(path):
        if not failed and path == record and any(r.kind == "question_received" for r in rows):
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
        f"answer sent and recorded, spend kept (cleanup_error was {cleanup!r}), next Stop cleared cleanup, "
        f"but the primary's answer checkpoint is {pending!r}")
