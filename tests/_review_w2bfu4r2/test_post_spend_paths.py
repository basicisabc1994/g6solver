"""Review 2 of w2b fu4, claim 1 (F-1) and claim 2 (F-2) after a durable spend.

Claim 1: after the continuation/repair is spent and the decision committed, a failure in later bookkeeping keeps the
committed outcome (CONTINUE stays CONTINUE) and retries only the bookkeeping on the next Stop.
Claim 2: an unrelated exception inside the step is the nonsticky stop_step_error; nothing is made sticky.

Node 1 (success path, question_transport._dispatch line 964): the worker STARTED and the question is being asked;
the trailing _recover_start (intent delete) meets a transient sharing violation. RecoveryUnknown leaves _dispatch
before the reply wait, so question_received is never recorded and the person's answer is discarded, while the
slot, the continuation and the repair allowance are spent.

Node 2 (worker-start failure path): a non-OSError (RuntimeError) in the post-spend cleanup (_clean_start) escapes
_dispatch's finally and reaches stop_or_ask's `except Exception` (control.py:825-826), which records a DEFINITIVE
refusal: STOP/question_recovery_refused after the continuation was spent, and the refusal stays sticky because the
owned intent evidence is still present.
"""
import threading
import time

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests._review_w2bfu4r2.conftest import OLD, REFUSED, UNKNOWN, attributed, spent  # noqa: F401
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

ANSWER = b"Yes. The fixture is the intended one."


def ordinary(monkeypatch):
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))


def test_transient_cleanup_after_started_worker_keeps_the_answer(tmp_path, attributed, monkeypatch):  # noqa: F811
    boundary, rows = attributed
    (tmp_path / qt.SLOTS).write_bytes(OLD)
    respondent = Respondent(qt.Reply("answered", ANSWER))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    real_gate, failed = qt.owned_by, []

    def gate(action, *args):
        if not failed and isinstance(action, tuple) and action[:2] == ("intent", "delete"):
            failed.append(action)
            raise OSError("sharing violation on the consumed intent")
        return real_gate(action, *args)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "owned_by", gate)
        first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    for _ in range(100):  # the started worker may still be asking
        if respondent.calls:
            break
        time.sleep(0.05)
    assert failed, "the transient fault must be reached after the worker started"
    assert len(respondent.calls) == 1, "the question was sent"
    assert spent(tmp_path, rows) == dict(used=1, repairs=1, decisions=[("ask", 1)])
    received = [r for r in rows if r.kind == "question_received"]
    assert (first.action, first.code, len(received)) == (loop.CONTINUE, "", 1), (
        f"{first.action}/{first.code}: question sent and slot spent, but question_received rows = {len(received)}")
    assert received[0].data.get("result") == "answered"


def test_unrelated_error_in_post_spend_cleanup_keeps_continue(tmp_path, attributed, monkeypatch):  # noqa: F811
    boundary, rows = attributed
    (tmp_path / qt.SLOTS).write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    real_clean, post, failed = qt._clean_start, [], []

    def no_worker(worker):
        post.append(True)
        raise RuntimeError("worker unavailable")

    def clean(path, intent):
        if post and not failed:
            failed.append(True)
            raise RuntimeError("unrelated bookkeeping error")
        return real_clean(path, intent)

    with monkeypatch.context() as cut:
        cut.setattr(threading.Thread, "start", no_worker)
        cut.setattr(qt, "_clean_start", clean)
        first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert failed and not respondent.calls
    assert spent(tmp_path, rows) == dict(used=1, repairs=1, decisions=[("ask", 1)])
    status = control._load(tmp_path).get("status")
    ordinary(monkeypatch)
    following = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert (first.action, first.code, following.code) == (loop.CONTINUE, "", ""), (
        f"spent continuation, then {first.action}/{first.code} (status {status}); next Stop {following.code!r}")
    assert (tmp_path / qt.SLOTS).read_bytes() == OLD
