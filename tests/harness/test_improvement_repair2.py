# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Approval holds preserve receipts; concurrent callers consume one receipt once."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier, RLock

import pytest

from g6.harness.protected_inventory import ProtectedManifest
from tests.harness import test_improvement as T
from tests.harness.test_improvement import session  # noqa: F401
from tests.harness.test_improvement_repair1 import approved
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401


@pytest.mark.parametrize("hold", ["G6_STOP", "G6_LEARNING", "G6_PROTECTED_MONITOR", "unsaved"])
def test_hold_writes_nothing_and_receipt_is_usable_after_release(session, monkeypatch, hold):
    s = session
    harness, _, decision = approved(s, record=False)
    before = s.imp._State().rows()
    with monkeypatch.context() as patch:
        if hold == "unsaved":
            patch.setattr(s.frame, "_unsaved", True)
        else:
            patch.setenv(hold, "on" if hold == "G6_STOP" else "off")
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
        assert got.status == ("stopped" if hold == "G6_STOP" else "paused")
        assert s.imp._State().rows() == before
        assert not T.typed(s, "candidate_approval")
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "approved"
    assert len(s.imp._of(s.imp._State().rows(), "approval", result="approved")) == 1
    assert len(T.typed(s, "candidate_approval")) == 1


def test_protected_hold_does_not_append_a_pin_or_approval_row(session):
    s = session
    harness, _, decision = approved(s, record=False)
    s.manifests.append(ProtectedManifest(T.H, (), "complete", ()))
    s.frame.snapshot("after")
    before = s.imp._State().rows()
    got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert (got.status, got.reason) == ("stopped", "protected")
    assert s.imp._State().rows() == before
    assert not T.typed(s, "candidate_approval")
    assert not T.typed(s, "candidate_rollback")


@pytest.mark.parametrize("hold", ["G6_STOP", "G6_LEARNING", "G6_PROTECTED_MONITOR", "stop", "unauthorized"])
def test_hold_after_harness_read_is_rechecked_before_recording(session, monkeypatch, hold):
    s = session
    harness, _, decision = approved(s, record=False)
    operation = harness._operation
    before = []

    @contextmanager
    def held_after_read():
        with operation():
            yield
        # Another caller changes the hold after the harness snapshot, before
        # approve can acquire its state write lock. No locks are nested here.
        if hold in ("stop", "unauthorized"):
            s.imp._State().add(hold, {"reason": "protected_breach" if hold == "stop" else "budget"})
        else:
            monkeypatch.setenv(hold, "on" if hold == "G6_STOP" else "off")
        before[:] = s.imp._State().rows()

    with monkeypatch.context() as patch:
        patch.setattr(harness, "_operation", held_after_read)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert got.status == ("paused" if hold in ("G6_LEARNING", "G6_PROTECTED_MONITOR") else "stopped")
    assert s.imp._State().rows() == before
    assert not T.typed(s, "candidate_approval")


def test_real_threads_record_one_approved_outcome_and_event(session, monkeypatch):
    from g6.harness.workflow import typed_writer

    s = session
    harness, _, decision = approved(s, record=False)
    operation, ready = harness._operation, Barrier(2)
    # The in-memory typed-writer fixture normally substitutes a null lock.
    # Keep that sink thread-safe; the improvement ledger still uses its real OS mutex.
    writer_lock = RLock()
    monkeypatch.setattr(typed_writer, "_locked", lambda path: writer_lock)

    @contextmanager
    def read_together():
        with operation():
            yield
        ready.wait(timeout=10)  # both callers read the same unused receipt before either writes

    monkeypatch.setattr(harness, "_operation", read_together)
    with ThreadPoolExecutor(max_workers=2) as pool:
        calls = [pool.submit(s.imp.approve, decision, frame=s.frame, harness=harness) for _ in range(2)]
        outcomes = [call.result(timeout=20) for call in calls]
    assert sorted(outcome.status for outcome in outcomes) == ["approved", "invalid"]
    rows = s.imp._State().rows()
    assert len(s.imp._of(rows, "approval", result="approved")) == 1
    assert len(s.imp._of(rows, "approval", result="invalid")) == 1
    events = T.typed(s, "candidate_approval")
    assert sorted(event.data["result"] for event in events) == ["approved", "invalid"]
