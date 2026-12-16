"""Review 2 of w2b fu5, look-hard (a)/(d): F1 ("an owed answer is never lost on a transient: a .state read/write
fault on the owed-answer path keeps the answer for the next Stop") on the WRITE side of the owed record.

Repair 2 mirrors live .state writes so a transient READ cannot stop the owed record. The owed record's own write
(owned_by(("state", "owe", ...)) -> _atomic_slot_file) can still fail transiently, once, before the replace. _dispatch
then records only cleanup_error; the next Stop's gate replays the start intent and clears cleanup_error with no
owed record to merge, so the primary never gets the answer checkpoint although the reply was sent, recorded and spent.
"""
import json

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink  # noqa: F401
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64


def test_one_transient_owed_record_write_keeps_the_answer(tmp_path, attributed_sink, monkeypatch):  # noqa: F811
    boundary, rows = attributed_sink
    slot = tmp_path / qt.SLOTS
    respondent = Respondent(qt.Reply("answered", b"Yes. The fixture is the intended one."))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    real, failed = qt._atomic_slot_file, []

    def once(path, data):
        if not failed and path.name.endswith(".state") and b"owed_answer" in data:
            failed.append(path)
            raise OSError("transient sharing violation writing the owed record")
        return real(path, data)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_atomic_slot_file", once)
        first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    received = [r for r in rows if r.kind == "question_received"]
    assert failed, "the owed-record write must be reached"
    assert len(respondent.calls) == 1 and len(received) == 1
    assert (first.action, first.code) == (loop.CONTINUE, "")
    cleanup = control._load(tmp_path).get("cleanup_error")
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))
    following = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    pending = json.loads(slot.read_bytes()).get("pending") if slot.exists() else None
    assert following.code == "", following
    assert pending == {"answer_event": received[0].event_id, "pre": H}, (
        f"reply sent+recorded+spent; cleanup_error was {cleanup!r}; next Stop answered {following.code!r} "
        f"but the primary's answer checkpoint is {pending!r}")
