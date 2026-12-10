"""Review 1 of w2b fu4: a transient recovery failure AFTER the Stop's decision callback has spent the continuation.

dispatch calls _before_dispatch(True) (control.finish: check_repairs += 1, used += 1, control_decision "ask" with
extra_continuations=1) before the worker starts. If the worker then cannot start and the finally-block recovery meets
a transient failure (the cancellation event is not stored), RecoveryUnknown escapes dispatch and stop_or_ask returns
STOP/question_recovery_unknown through _recovery_step, yet the continuation, the repair allowance and the decision are
already spent. Claim 1: a transient failure spends nothing. At the base the same Stop CONTINUES (it honours the spend).
"""
import threading

from g6.harness import completion_loop as loop, question_transport as qt
from g6.harness.workflow.typed_writer import WriteResult
from tests._review_w2bfu4r1.conftest import OLD, UNKNOWN, attributed, spent  # noqa: F401
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


def test_unknown_after_spent_decision_is_never_a_stop(tmp_path, attributed, monkeypatch):  # noqa: F811
    boundary, rows = attributed
    (tmp_path / qt.SLOTS).write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    real = boundary.write

    def write(kind, data, **kwargs):
        if kind == "question_dispatch_cancelled":
            return WriteResult("missing")          # transient: the cancellation was not stored
        return real(kind, data, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(boundary, "write", write)
        fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError("no worker")))
        step = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    held = spent(tmp_path, rows)
    assert not respondent.calls
    if step.action == loop.STOP:
        assert held == dict(used=0, repairs=0, decisions=[]), (
            f"Stop ended {step.code!r} after spending: {held}")
    else:
        assert step.action == loop.CONTINUE and held["used"] == 1


def test_control_same_stop_with_stored_cancellation(tmp_path, attributed, monkeypatch):  # noqa: F811
    """Contrast: with the cancellation stored, the spent continuation is honoured (CONTINUE)."""
    boundary, rows = attributed
    (tmp_path / qt.SLOTS).write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    with monkeypatch.context() as fault:
        fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError("no worker")))
        step = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert step.action == loop.CONTINUE and step.code != UNKNOWN
    assert (tmp_path / qt.SLOTS).read_bytes() == OLD and not respondent.calls
