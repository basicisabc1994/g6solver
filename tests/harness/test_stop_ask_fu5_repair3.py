# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair 3: write-ahead answers, missing live evidence and operator recovery."""
import json
from pathlib import Path

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink, real_sink  # noqa: F401
from tests.harness.test_stop_ask_fu4_repair1 import ordinary
from tests.harness.test_stop_ask_fu4_repair2 import spent
from tests.harness.test_stop_ask_fu5_repair2 import run, unknown
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


def start_with_owed_write_fault(folder, boundary, rows, monkeypatch):
    pending_stop(folder, boundary, monkeypatch)
    assert control._load(folder).get("used", 0) == 0
    qt.mount(Respondent(qt.Reply("answered", b"intended fixture")))
    real = qt._atomic_slot_file
    faults = []

    def fail(path, data):
        if path.name == qt.SLOTS + ".state" and b"owed_answer" in data:
            faults.append(path)
            raise OSError("owed record write unavailable")
        return real(path, data)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_atomic_slot_file", fail)
        first = run(folder)
    assert faults
    assert (first.action, first.code) == (loop.CONTINUE, "")
    state = control._load(folder)
    assert state["cleanup_error"] == control.RECOVERY_UNKNOWN
    assert state.get("recovery_failures", 0) == 0
    assert spent(folder, rows) == (1, 1, [("ask", 1)])
    return next(r for r in rows if r.kind == "question_received")


def test_write_ahead_intent_survives_owed_write_fault(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    received = start_with_owed_write_fault(tmp_path, boundary, rows, monkeypatch)
    intent = json.loads((tmp_path / (qt.SLOTS + ".intent")).read_bytes())
    owed = dict(answer_event=received.event_id, pre=H, ordinal=1, owner=intent["owner"])
    assert intent.get("owed_answer") == owed
    assert not json.loads((tmp_path / (qt.SLOTS + ".state")).read_bytes()).get("owed_answer")
    ordinary(tmp_path, monkeypatch)
    real = qt._atomic_slot_file

    def fail(path, data):
        if path.name == qt.SLOTS + ".state" and b"owed_answer" in data:
            raise OSError("still unavailable")
        return real(path, data)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_atomic_slot_file", fail)
        for _ in range(control.MAX_RECOVERY_FAILURES + 1):
            unknown(run(tmp_path))
            assert control._load(tmp_path).get("recovery_failures", 0) == 0
            assert json.loads((tmp_path / (qt.SLOTS + ".intent")).read_bytes())["owed_answer"] == owed
    following = run(tmp_path)
    assert following.code == "" and following.text == "report"
    assert json.loads((tmp_path / qt.SLOTS).read_bytes())["pending"] == {"answer_event": received.event_id, "pre": H}
    assert not (tmp_path / (qt.SLOTS + ".intent")).exists()
    assert not control._load(tmp_path).get("cleanup_error")
    assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])


def test_unreadable_intent_uses_recorded_reply_fallback(tmp_path, real_sink, monkeypatch):
    boundary, events = real_sink
    pending_stop(tmp_path, boundary, monkeypatch)
    qt.mount(Respondent(qt.Reply("answered", b"intended fixture")))
    atomic = qt._atomic_slot_file

    def failed_write(path, data):
        if path.name == qt.SLOTS + ".state" and b"owed_answer" in data:
            raise OSError("owed write unavailable")
        return atomic(path, data)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_atomic_slot_file", failed_write)
        first = run(tmp_path)
    assert (first.action, first.code) == (loop.CONTINUE, "")
    rows = events()
    received = next(r for r in rows if r.kind == "question_received")
    assert not json.loads((tmp_path / (qt.SLOTS + ".state")).read_bytes()).get("owed_answer")
    ordinary(tmp_path, monkeypatch)
    real = qt._evidence_bytes
    faults = []

    def unread(path):
        if Path(path).name == qt.SLOTS + ".intent":
            faults.append(path)
            raise qt.RecoveryUnknown("intent temporarily unreadable")
        return real(path)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_evidence_bytes", unread)
        unknown(run(tmp_path))
    assert faults
    # LEAD NOTE (fu6 one carrier): an unreadable intent writes nothing; the intent keeps the debt.
    assert not json.loads((tmp_path / (qt.SLOTS + ".state")).read_bytes()).get("owed_answer")
    intent = json.loads((tmp_path / (qt.SLOTS + ".intent")).read_bytes())
    assert intent["owed_answer"]["answer_event"] == received.event_id
    assert control._load(tmp_path).get("recovery_failures", 0) == 0
    assert run(tmp_path).code == ""
    assert json.loads((tmp_path / qt.SLOTS).read_bytes())["pending"] == {"answer_event": received.event_id, "pre": H}
    assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])


def test_missing_live_state_is_unknown_and_keeps_answer(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    pending_stop(tmp_path, boundary, monkeypatch)
    record = tmp_path / (qt.SLOTS + ".state")

    class RemovingRespondent:
        def ask(self, question, binding):
            state = json.loads(record.read_bytes())
            assert state["start_outcome"] == "started"
            assert not state.get("owed_answer")
            record.unlink()
            return qt.Reply("answered", b"intended fixture")

    qt.mount(RemovingRespondent())
    first = run(tmp_path)
    assert (first.action, first.code) == (loop.CONTINUE, "")
    assert not record.exists(), "the live mirror must not resurrect deleted evidence"
    received = next(r for r in rows if r.kind == "question_received")
    intent = json.loads((tmp_path / (qt.SLOTS + ".intent")).read_bytes())
    assert intent["owed_answer"]["answer_event"] == received.event_id
    ordinary(tmp_path, monkeypatch)
    unknown(run(tmp_path))
    assert control._load(tmp_path).get("recovery_failures", 0) == 0
    assert not record.exists()
    assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])


def test_refused_merge_repays_answer_before_operator_removes_sidecars(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    pending_stop(tmp_path, boundary, monkeypatch)
    qt.mount(Respondent(qt.Reply("answered", b"intended fixture")))
    real = qt.merge_owed_answer

    def fail(folder):
        raise OSError("merge temporarily unavailable")

    with monkeypatch.context() as cut:
        cut.setattr(qt, "merge_owed_answer", fail)
        assert run(tmp_path).action == loop.CONTINUE
        ordinary(tmp_path, monkeypatch)
        for count in range(1, control.MAX_RECOVERY_FAILURES + 1):
            step = run(tmp_path)
            assert control._load(tmp_path)["recovery_failures"] == count
        assert step.code == control.RECOVERY_REFUSED
        assert "Archive" in step.note + step.gate
    record = tmp_path / (qt.SLOTS + ".state")
    owed = json.loads(record.read_bytes())["owed_answer"]
    received = next(r for r in rows if r.kind == "question_received")
    assert owed["answer_event"] == received.event_id
    assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])
    assert real is qt.merge_owed_answer
    refused = run(tmp_path)
    assert refused.code == control.RECOVERY_REFUSED
    assert "Archive" in refused.note + refused.gate
    assert json.loads((tmp_path / qt.SLOTS).read_bytes()).get("pending") == {
        "answer_event": received.event_id, "pre": H}
    assert not json.loads(record.read_bytes()).get("owed_answer")
    # The documented operator step removes only reconciled recovery sidecars.
    primary = (tmp_path / qt.SLOTS).read_bytes()
    record.unlink()
    assert run(tmp_path).code == ""
    assert (tmp_path / qt.SLOTS).read_bytes() == primary
    assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])
