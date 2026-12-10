# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Fu5 repair 2: recorded answers, retry ownership and monotonic recovery.

Each regression names the production behavior whose removal breaks its assertions.
Fault seams choose an event; persisted bytes, Step output and spend are observed.
"""
import json
import threading
from pathlib import Path

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink  # noqa: F401
from tests.harness.test_stop_ask_fu4_repair1 import ordinary, unspent
from tests.harness.test_stop_ask_fu4_repair2 import spent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64


@pytest.fixture(autouse=True)
def unmount():
    yield
    qt.mount(None)


def run(folder):
    return loop.advance(folder, TASK, "HEAD", folder)


def unknown(step):
    assert (step.action, step.code) == (loop.STOP, control.RECOVERY_UNKNOWN)
    assert "retry Stop" in step.note + step.gate


def test_F1_owed_record_precedes_transient_read_and_retries(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    pending_stop(tmp_path, boundary, monkeypatch)
    respondent = Respondent(qt.Reply("answered", b"intended fixture"))
    qt.mount(respondent)
    record = tmp_path / (qt.SLOTS + ".state")
    real = qt._evidence_bytes
    failed = []

    def unread(path):
        if path == record and any(r.kind == "question_received" for r in rows):
            failed.append(True)
            raise qt.RecoveryUnknown("temporary sidecar read")
        return real(path)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_evidence_bytes", unread)
        first = run(tmp_path)
        assert (first.action, first.code) == (loop.CONTINUE, "")
        received = next(r for r in rows if r.kind == "question_received")
        owed = json.loads(record.read_bytes()).get("owed_answer")
        assert owed and owed["answer_event"] == received.event_id
        assert failed and len(respondent.calls) == 1
        assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])
        ordinary(tmp_path, monkeypatch)
        unknown(run(tmp_path))
        assert json.loads(record.read_bytes())["owed_answer"] == owed
        assert control._load(tmp_path).get("recovery_failures", 0) == 0
    assert run(tmp_path).code == ""
    assert not json.loads(record.read_bytes()).get("owed_answer")
    assert json.loads((tmp_path / qt.SLOTS).read_bytes())["pending"] == {
        "answer_event": received.event_id, "pre": H}
    assert not control._load(tmp_path).get("cleanup_error")
    qt.merge_owed_answer(tmp_path)
    assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])


def test_F2_cleanup_bound_enters_refused_once(tmp_path, attributed_sink, monkeypatch):
    _, rows = attributed_sink
    ordinary(tmp_path, monkeypatch)
    control._save(tmp_path, {"used": 1, "status": "consumed", "pending": False,
                             "decision_event": H, "cleanup_error": control.RECOVERY_UNKNOWN})
    record = tmp_path / (qt.SLOTS + ".state")
    record.write_bytes(b'{"generation":0,"mid_write":false}')
    real = qt.owned_by
    calls = []

    def failure(action, *args):
        if action == "inventory":
            calls.append(True)
            raise OSError("owned inventory attempt unavailable")
        return real(action, *args)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "owned_by", failure)
        for count in range(1, control.MAX_RECOVERY_FAILURES + 1):
            step = run(tmp_path)
            state = control._load(tmp_path)
            assert state["recovery_failures"] == count
            assert state["used"] == 1 and state["decision_event"] == H
            if count < control.MAX_RECOVERY_FAILURES:
                unknown(step)
            else:
                assert step.code == state["status"] == control.RECOVERY_REFUSED
                assert "Archive" in step.note + step.gate
        before = (tmp_path / control.STATE).read_bytes()
        assert run(tmp_path).code == control.RECOVERY_REFUSED
        assert (tmp_path / control.STATE).read_bytes() == before
        assert len(calls) == control.MAX_RECOVERY_FAILURES + 1
    assert run(tmp_path).code == control.RECOVERY_REFUSED
    assert (tmp_path / control.STATE).read_bytes() == before
    record.unlink()  # The existing operator-reconciled signal for T19.
    assert run(tmp_path).code == ""
    assert not [r for r in rows if r.kind == "control_decision"]


def test_F3_pre_spend_cleanup_is_uncounted(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    pending_stop(tmp_path, boundary, monkeypatch)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)

    def failure(path):
        raise PermissionError(13, "temporary reservation cleanup")

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_discard_slots_backup", failure)
        for _ in range(control.MAX_RECOVERY_FAILURES + 1):
            unknown(run(tmp_path))
            assert control._load(tmp_path).get("recovery_failures", 0) == 0
            unspent(tmp_path, rows)
        assert not respondent.calls
    assert run(tmp_path).action == loop.CONTINUE
    assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])


def test_inventory_sidecar_transient_is_not_T9(tmp_path, attributed_sink, monkeypatch):
    ordinary(tmp_path, monkeypatch)
    control._save(tmp_path, {"used": 0, "status": control.RECOVERY_UNKNOWN, "recovery_failures": 0})
    record = tmp_path / (qt.SLOTS + ".state")
    record.write_bytes(b'{"generation":0,"mid_write":false}')
    before = record.read_bytes()
    real = Path.read_bytes

    def unread(path):
        if path == record:
            raise OSError("temporary sidecar read")
        return real(path)

    with monkeypatch.context() as cut:
        cut.setattr(Path, "read_bytes", unread)
        for _ in range(control.MAX_RECOVERY_FAILURES + 1):
            unknown(run(tmp_path))
            assert control._load(tmp_path).get("recovery_failures", 0) == 0
    assert record.read_bytes() == before
    assert run(tmp_path).code == ""
    unspent(tmp_path, attributed_sink[1])


def test_5a_T13_pending_survives_T6_until_expiry(tmp_path, attributed_sink, monkeypatch):
    ordinary(tmp_path, monkeypatch)
    state = {"used": 0, "pending": True, "review_event": H, "action": "ask",
             "status": control.RECOVERY_UNKNOWN, "recovery_failures": 0}
    control._save(tmp_path, state)
    seen = []

    def review(*args):
        seen.append(control._load(tmp_path))
        return loop.Step(loop.STOP, "report")

    monkeypatch.setattr(loop, "_advance", review)
    assert run(tmp_path).code == ""
    assert seen[0]["pending"] is True
    assert seen[0]["status"] == "reconciled" and seen[0]["review_event"] == H
    assert control._load(tmp_path)["status"] == "expired"
    assert control._load(tmp_path)["pending"] is False
    unspent(tmp_path, attributed_sink[1])


@pytest.mark.xfail(strict=True, reason="PROPOSED LIMIT R2-5b (pre-existing): no completed-answer generation fence")
def test_5b_older_answer_cannot_return_after_newer_checkpoint(tmp_path, attributed_sink):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("answered", b"first"), qt.Reply("answered", b"second")))
    first = qt.dispatch(boundary, tmp_path, "first", candidate_event=H, pre_checkpoint_sha256=H)
    owner = qt._slot_state(tmp_path / qt.SLOTS)["owner"]
    second = qt.dispatch(boundary, tmp_path, "second", candidate_event=H, pre_checkpoint_sha256=H)
    assert qt.checkpoint(boundary, tmp_path, "b" * 64) == "changed"
    state = qt._slot_state(tmp_path / qt.SLOTS)
    state["owed_answer"] = dict(answer_event=first.answer_event, pre=H, ordinal=1, owner=owner)
    qt._atomic_slot_file(tmp_path / (qt.SLOTS + ".state"), json.dumps(state).encode())
    before = (tmp_path / qt.SLOTS).read_bytes()
    qt.merge_owed_answer(tmp_path)
    qt.merge_owed_answer(tmp_path)
    assert (tmp_path / qt.SLOTS).read_bytes() == before
    assert not qt._slot_state(tmp_path / qt.SLOTS).get("owed_answer")
    assert qt.checkpoint(boundary, tmp_path, H) == ""
    assert [r.data["answer_event"] for r in rows if r.kind == "answer_checkpoint"] == [second.answer_event]
    assert control._load(tmp_path).get("used", 0) == 0


def test_5c_owed_read_respects_recovery_lock(tmp_path, attributed_sink):
    boundary, _ = attributed_sink
    qt.mount(Respondent(qt.Reply("answered", b"inert")))
    result = qt.dispatch(boundary, tmp_path, "first", candidate_event=H, pre_checkpoint_sha256=H)
    state = qt._slot_state(tmp_path / qt.SLOTS)
    state["owed_answer"] = dict(answer_event=result.answer_event, pre=H, ordinal=1, owner=state["owner"])
    record = tmp_path / (qt.SLOTS + ".state")
    record.write_bytes(json.dumps(state).encode())
    before = record.read_bytes()
    outcomes = []

    def read():
        try:
            outcomes.append(qt.has_owed_answer(tmp_path))
        except qt.RecoveryUnknown:
            outcomes.append("busy")

    with qt.recovery_lock():
        reader = threading.Thread(target=read)
        reader.start()
        reader.join(2)
        assert not reader.is_alive()
    assert outcomes == ["busy"]
    assert record.read_bytes() == before
    assert qt.has_owed_answer(tmp_path)
    qt.merge_owed_answer(tmp_path)
    assert not qt.has_owed_answer(tmp_path)
    assert control._load(tmp_path).get("used", 0) == 0


def test_5d_lock_owner_compares_resolved_paths(tmp_path):
    alias = tmp_path / "unused" / ".."
    with control.held(alias):
        assert control._store(tmp_path, {"used": 1, "status": "consumed", "decision_event": H})
        assert control._post_spend_error(tmp_path, qt.RecoveryUnknown("cleanup")) == ""
    state = control._load(tmp_path)
    assert state["used"] == 1 and state["cleanup_error"] == control.RECOVERY_UNKNOWN
    assert state["decision_event"] == H


@pytest.mark.parametrize("site", ["unlocked", "save"])
def test_5d_skipped_post_spend_write_returns_own_error(tmp_path, monkeypatch, site):
    control._save(tmp_path, {"used": 1, "status": "consumed", "decision_event": H})
    before = (tmp_path / control.STATE).read_bytes()

    def failure(*args, **kwargs):
        raise OSError("cleanup record unavailable")

    if site == "unlocked":
        code = control._post_spend_error(tmp_path, qt.RecoveryUnknown("cleanup"))
    else:
        with control.held(tmp_path):
            monkeypatch.setattr(control, "_store", failure)
            code = control._post_spend_error(tmp_path, qt.RecoveryUnknown("cleanup"))
    assert code == control.RECOVERY_UNKNOWN
    assert (tmp_path / control.STATE).read_bytes() == before
