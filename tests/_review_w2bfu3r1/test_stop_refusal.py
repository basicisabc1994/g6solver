"""The actual Stop integration must preserve the no-event recovery refusal."""
import json
import threading

from g6.harness import completion_loop as loop, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401
from tests._review_w2bfu3r1.test_replay import OLD, REFUSED, cleanup, evidence, send  # noqa: F401


def test_stop_recovery_refusal_writes_no_control_event(tmp_path, sink, monkeypatch):
    (tmp_path / qt.SLOTS).write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    with monkeypatch.context() as fault:
        fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
        fault.setattr(qt, "_recover_start", lambda path: None)
        assert send(sink[0], tmp_path).status == "unavailable"
    path = tmp_path / (qt.SLOTS + ".intent")
    intent = json.loads(path.read_bytes())
    intent["owner"] = None  # Malformed evidence, explicitly refused by all three revisions.
    path.write_text(json.dumps(intent), encoding="utf-8")
    before = evidence(tmp_path)
    assert qt._recover_start(tmp_path / qt.SLOTS) == REFUSED
    rows = len(sink[1])
    pending_stop(tmp_path, sink[0], monkeypatch)
    replies = []
    dispatch = qt.dispatch

    def observed(*args, **kwargs):
        result = dispatch(*args, **kwargs)
        replies.append(result)
        return result

    monkeypatch.setattr(qt, "dispatch", observed)
    loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert len(replies) == 1 and replies[0].status == "unavailable"
    assert evidence(tmp_path) == before and not respondent.calls
    assert not sink[1][rows:], (
        f"Stop emitted events after recovery refusal {replies[0].result!r}: "
        f"{[(r.kind, r.data.get('action')) for r in sink[1][rows:]]}")
