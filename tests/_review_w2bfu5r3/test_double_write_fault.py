"""Review 3 of w2b fu5, look-hard (a): R2-1 write-ahead with BOTH owed writes transiently failing once.

_dispatch first writes the answer into the retained intent (owned_by(("intent", "owe", ...))). If that write has one
transient, it falls back to the .state owed record and re-raises. If that write also has one transient, neither
record carries the debt. The intent stays readable, so the ruling's ledger fallback (unreadable intent only) is never
reached: the next Stop replays and consumes the intent, clears cleanup_error, and the answer checkpoint is lost.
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


def test_one_transient_on_each_owed_write_keeps_the_answer(tmp_path, attributed_sink, monkeypatch):  # noqa: F811
    boundary, rows = attributed_sink
    pending_stop(tmp_path, boundary, monkeypatch)
    qt.mount(Respondent(qt.Reply("answered", b"intended fixture")))
    real = qt._atomic_slot_file
    failed = set()

    def once_each(path, data):
        kind = path.name.rsplit(".", 1)[-1]
        if kind in ("intent", "state") and b"owed_answer" in data and kind not in failed:
            failed.add(kind)
            raise OSError(f"transient sharing violation writing the owed {kind}")
        return real(path, data)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_atomic_slot_file", once_each)
        first = run(tmp_path)
    received = [r for r in rows if r.kind == "question_received"]
    assert len(received) == 1
    assert (first.action, first.code) == (loop.CONTINUE, "")
    cleanup = control._load(tmp_path).get("cleanup_error")
    ordinary(tmp_path, monkeypatch)
    following = run(tmp_path)
    pending = json.loads((tmp_path / qt.SLOTS).read_bytes()).get("pending")
    assert pending == {"answer_event": received[0].event_id, "pre": H}, (
        f"faults={sorted(failed)}; cleanup_error was {cleanup!r}; next Stop code {following.code!r}; "
        f"primary pending {pending!r}")
