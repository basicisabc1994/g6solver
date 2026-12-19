"""Review 1 of w2b fu6, look-hard (b)/(f)/(g): one transient fault on the first recovery write after a NON-answer.

fu6 narrowed the ledger read to start replay of a started intent with no owed answer. 084790c6 then persisted
``settled_non_answer`` into the intent so that a known non-answer never needs that ledger read, "including observers
that have no readable event ledger" (question_transport.py _dispatch). That persistence is itself one intent write.
If it has one transient fault, the started intent keeps no settlement and no owed answer; every later replay must
read a ledger the observer boundary does not have, raises OwedWriteFailed (uncounted, Q4), and never consumes the
intent. A spent slot then reads as the cap, and every later Stop is question_recovery_unknown for ever: no answer
existed, nothing is owed, yet the session can neither clear nor reach the operator's REFUSED step.

Before fu6 the first recovery write after the reply is the .state start_outcome write; the same single fault there
is retried by the next replay and clears.
"""
import importlib
import threading

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink  # noqa: F401
from tests.harness.test_stop_ask_fu4_repair1 import ordinary
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64


class NotStated:
    def __init__(self):
        self.replied = threading.Event()

    def ask(self, question, binding):
        self.replied.set()
        return qt.Reply("not_stated")


def fault_first_write_after_reply(folder, transport, monkeypatch):
    """One transient fault on the first owned recovery publication after the transport replied."""
    atomic = qt._atomic_slot_file
    failed = []

    def fail(path, data):
        if transport.replied.is_set() and not failed and path.parent == folder and path.name.startswith(qt.SLOTS):
            failed.append(path.name)
            raise OSError("transient sharing violation on the first write after the reply")
        return atomic(path, data)

    monkeypatch.setattr(qt, "_atomic_slot_file", fail)
    return failed


def test_non_answer_settlement_fault_keeps_spent_count(tmp_path, attributed_sink, monkeypatch):  # noqa: F811
    boundary, rows = attributed_sink
    transport = NotStated()
    qt.mount(transport)
    with monkeypatch.context() as cut:
        failed = fault_first_write_after_reply(tmp_path, transport, cut)
        try:
            qt.dispatch(boundary, tmp_path, "inert", candidate_event=H, pre_checkpoint_sha256=H)
        except OSError:
            pass  # the waiter reports its skipped write
    assert failed and transport.replied.is_set()
    importlib.reload(qt)  # a new process: durable evidence only
    counts = [qt.used(tmp_path) for _ in range(3)]
    assert counts == [1, 1, 1], f"one spent non-answer reads as {counts} after one fault on {failed}"


class Crash(BaseException):
    """The waiting process exits while its respondent is still being asked."""


def test_exit_while_waiting_keeps_spent_count(tmp_path, attributed_sink, monkeypatch):  # noqa: F811
    """No write fault at all: the process ends during the wait, before any reply or settlement."""
    boundary, rows = attributed_sink
    transport = NotStated()
    qt.mount(transport)
    join = threading.Thread.join
    crashed = []

    def interrupted(worker, timeout=None):
        if not crashed and worker is not threading.current_thread():
            crashed.append(True)
            raise Crash("process exit while waiting for the respondent")
        return join(worker, timeout)

    with monkeypatch.context() as cut:
        cut.setattr(threading.Thread, "join", interrupted)
        try:
            qt.dispatch(boundary, tmp_path, "inert", candidate_event=H, pre_checkpoint_sha256=H)
        except Crash:
            pass
    assert crashed
    importlib.reload(qt)
    counts = [qt.used(tmp_path) for _ in range(3)]
    assert counts == [1, 1, 1], f"one spent slot reads as {counts} after an exit while waiting"


def test_non_answer_settlement_fault_does_not_block_every_later_stop(tmp_path, attributed_sink, monkeypatch):  # noqa: F811
    boundary, rows = attributed_sink
    pending_stop(tmp_path, boundary, monkeypatch)
    transport = NotStated()
    qt.mount(transport)
    with monkeypatch.context() as cut:
        failed = fault_first_write_after_reply(tmp_path, transport, cut)
        first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert failed and first.action == loop.CONTINUE
    ordinary(tmp_path, monkeypatch)
    codes = [loop.advance(tmp_path, TASK, "HEAD", tmp_path).code for _ in range(control.MAX_RECOVERY_FAILURES + 2)]
    state = control._load(tmp_path)
    assert codes[-1] == "", (
        f"after one fault on {failed}, every later Stop is {codes}; recovery_failures="
        f"{state.get('recovery_failures', 0)}; intent kept={(tmp_path / (qt.SLOTS + '.intent')).exists()}")
