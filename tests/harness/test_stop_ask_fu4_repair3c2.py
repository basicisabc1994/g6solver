# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair-3 completion step 2: committed failed-start cleanup stays retryable."""
import json
import threading

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink  # noqa: F401
from tests.harness.test_stop_ask_fu4_repair1 import ordinary
from tests.harness.test_stop_ask_fu4_repair2 import spent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


@pytest.mark.parametrize("fault", ["state-write", "intent-write", "clean", "backup-delete",
                                  "marker-delete", "intent-delete"])
def test_committed_failed_start_refusal_records_cleanup_and_keeps_prior_answer(
        tmp_path, attributed_sink, monkeypatch, request, fault):
    """A returned refusal after spend must reach Stop's committed-error handler."""
    request.addfinalizer(lambda: qt.mount(None))
    boundary, rows = attributed_sink
    answer = b"The earlier fixture answer remains inert."
    qt.mount(Respondent(qt.Reply("answered", answer)))
    earlier = qt.dispatch(boundary, tmp_path, "earlier question", candidate_event="a" * 64,
                          pre_checkpoint_sha256="b" * 64)
    assert earlier.answer_event
    slot = tmp_path / qt.SLOTS
    previous = slot.read_bytes()
    answer_file = tmp_path / qt.ANSWERS / f"{earlier.answer_sha256}.bin"
    assert answer_file.read_bytes() == answer

    respondent = Respondent(qt.Reply("answered", b"This must never be sent."))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    real_gate, real_clean = qt.owned_by, qt._clean_start
    after_worker, failed = [], []

    def no_worker(worker):
        after_worker.append(True)
        raise RuntimeError("worker unavailable")

    def fail_once():
        if after_worker and not failed:
            failed.append(fault)
            raise qt.RecoveryRefused("failed-start cleanup refusal")

    def gate(action, *args):
        if isinstance(action, tuple) and fault == f"{action[0]}-{action[1]}":
            fail_once()
        return real_gate(action, *args)

    def clean(path, intent):
        if fault == "clean":
            fail_once()
        return real_clean(path, intent)

    with monkeypatch.context() as cut:
        cut.setattr(threading.Thread, "start", no_worker)
        cut.setattr(qt, "owned_by", gate)
        cut.setattr(qt, "_clean_start", clean)
        first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)

    assert failed == [fault]
    assert (first.action, first.code) == (loop.CONTINUE, "")
    assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])
    state = control._load(tmp_path)
    assert state["status"] == "consumed" and state["decision_event"]
    assert state.get("cleanup_error") == "question_recovery_refused"
    assert not respondent.calls
    assert [r.kind for r in rows].count("question_received") == 1
    assert json.loads(slot.read_bytes())["pending"]["answer_event"] == earlier.answer_event
    assert answer_file.read_bytes() == answer

    ordinary(tmp_path, monkeypatch)
    for _ in range(2):
        assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
        assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])
        assert control._load(tmp_path)["status"] == "reconciled"  # LEAD NOTE (w2b fu5): design T17 -> T6, status reconciled
        assert not control._load(tmp_path).get("cleanup_error")
        assert slot.read_bytes() == previous
        assert json.loads(slot.read_bytes())["pending"]["answer_event"] == earlier.answer_event
        assert answer_file.read_bytes() == answer
        assert not (tmp_path / (qt.SLOTS + ".intent")).exists()
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert [r.kind for r in rows].count("question_dispatch_cancelled") == 1
    assert [r.kind for r in rows].count("question_received") == 1
    assert not respondent.calls
