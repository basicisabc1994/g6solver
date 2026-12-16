"""Review 3 of w2b fu3: sticky refusal versus owned crash-cut recovery.

A valid OWNED unconfirmed start (repair-1/2 guarantee: it recovers on the next open) meets one
transient failure: the cancellation event is not stored once. dispatch's admission then reports
question_recovery_refused for the still-blocked, admitted evidence, and repair 3 makes that refusal
sticky. control._question_recovery_refused itself says valid owned evidence awaiting a retry of a
failed restore must not become a refusal. Once the failure has passed, the next Stop must retry
recovery (no operator step), not refuse forever. Same-process helpers only; no model, no network.
"""
import threading

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
REFUSED = "question_recovery_refused"
OLD = b'{ "used": 1, "extra": [7] }\n'


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "inert", candidate_event=H, pre_checkpoint_sha256=H)


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.fixture
def attributed(sink):  # noqa: F811
    boundary, rows = sink
    boundary.record = type("Record", (), {"project": "b" * 64})()
    boundary.run = "c" * 64
    boundary.phase = "repair"
    boundary.invocation_id = None
    return boundary, rows


def test_transient_recovery_failure_is_retried_on_the_next_stop(tmp_path, attributed, monkeypatch):
    boundary, rows = attributed
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    # A real owned, unconfirmed start: the worker never started and recovery was interrupted.
    with monkeypatch.context() as fault:
        fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
        fault.setattr(qt, "_recover_start", lambda path: None)
        assert send(boundary, tmp_path).status == "unavailable"
    assert (tmp_path / (qt.SLOTS + ".intent")).exists()
    qt.owned_by("inventory", slot, None)          # admitted: valid owned evidence

    # One transient failure: the cancellation correction is not stored on the first try.
    real = type(boundary).write
    failures = []

    def flaky(self, kind, data, **kwargs):
        if kind == "question_dispatch_cancelled" and not failures:
            failures.append(kind)
            return WriteResult("missing")
        return real(self, kind, data, **kwargs)

    monkeypatch.setattr(type(boundary), "write", flaky)
    pending_stop(tmp_path, boundary, monkeypatch)
    first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert failures, "the transient failure was not reached"

    # The failure has passed. Nothing was archived or reconciled by hand.
    pending_stop(tmp_path, boundary, monkeypatch)
    second = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert second.code != REFUSED, (
        f"owned evidence never retried: first={first}, second={second}; control={control._load(tmp_path)}; "
        f"sidecars={sorted(p.name for p in tmp_path.iterdir() if p.name.startswith(qt.SLOTS + '.'))}")
    assert not (tmp_path / (qt.SLOTS + ".intent")).exists()
    assert [r.kind for r in rows].count("question_dispatch_cancelled") == 1
