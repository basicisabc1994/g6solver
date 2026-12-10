# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair 1 completion: try primary restoration's fallback before reporting unknown."""
import json
import threading
from pathlib import Path

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu2_repair2 import OLD, send
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink  # noqa: F401
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


def ordinary_stop(monkeypatch):
    monkeypatch.setattr(loop, "settle", lambda: None)
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))


def suspend(folder, boundary, monkeypatch):
    with monkeypatch.context() as fault:
        fault.setattr(threading.Thread, "start", unavailable_worker)
        fault.setattr(qt, "_recover_start", lambda path: None)
        assert send(boundary, folder).status == "unavailable"


def unavailable_worker(worker):
    raise RuntimeError("worker unavailable")


def primary_fault(monkeypatch, slot, failures):
    replace = Path.replace
    attempts = []

    def flaky(path, target):
        if path == slot.with_name(slot.name + ".tmp") and Path(target) == slot and path.read_bytes() == OLD:
            attempts.append(path)
            if len(attempts) <= failures:
                raise OSError("transient primary restoration failure")
        return replace(path, target)

    monkeypatch.setattr(Path, "replace", flaky)
    return attempts


def restored(folder, rows, respondent):
    slot = folder / qt.SLOTS
    assert slot.read_bytes() == OLD
    assert [qt.used(folder) for _ in range(3)] == [1, 1, 1]
    assert not any((folder / (qt.SLOTS + suffix)).exists()
                   for suffix in (".intent", ".restore", ".restore.state"))
    assert not respondent.calls
    assert [row.kind for row in rows] == ["question_dispatched", "question_dispatch_cancelled"]
    assert rows[1].data == {"dispatch_event": rows[0].event_id, "reason": "worker_not_started"}


@pytest.mark.parametrize("entry", ["dispatch", "stop"])
def test_transient_primary_restoration_uses_working_fallback(tmp_path, attributed_sink, monkeypatch, entry):
    """Wrapping the first write failure before trying fallback loses base-passing recovery."""
    boundary, rows = attributed_sink
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    ordinary_stop(monkeypatch)
    if entry == "stop":
        suspend(tmp_path, boundary, monkeypatch)
    with monkeypatch.context() as fault:
        fault.setattr(threading.Thread, "start", unavailable_worker)
        attempts = primary_fault(fault, slot, failures=1)
        if entry == "dispatch":
            assert send(boundary, tmp_path).status == "unavailable"
        else:
            assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
        # Check before an observation could retry recovery and hide a failed fallback.
        assert slot.read_bytes() == OLD
        assert not (tmp_path / (qt.SLOTS + ".intent")).exists()
        assert len(attempts) >= 2
    restored(tmp_path, rows, respondent)
    assert control._load(tmp_path).get("used", 0) == 0
    assert control._load(tmp_path).get("recovery_failures", 0) == 0
    assert loop._load(tmp_path).get("check_repairs", 0) == 0


def test_failed_primary_and_fallback_use_durable_retry_then_next_stop_recovers(
        tmp_path, attributed_sink, monkeypatch):
    """A failed fallback must preserve evidence and advance the same durable counter once."""
    boundary, rows = attributed_sink
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    suspend(tmp_path, boundary, monkeypatch)
    ordinary_stop(monkeypatch)
    assert control._save(tmp_path, {"used": 1, "recovery_failures": 1})
    loop._save(tmp_path, {"check_repairs": 1})
    reserved = slot.read_bytes()
    intent = (tmp_path / (qt.SLOTS + ".intent")).read_bytes()
    backup = (tmp_path / (qt.SLOTS + ".restore")).read_bytes()
    with monkeypatch.context() as fault:
        attempts = primary_fault(fault, slot, failures=2)
        first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
        assert first.action == loop.STOP and first.code == "question_recovery_unknown"
        durable = json.loads((tmp_path / control.STATE).read_bytes())
        assert durable["status"] == "question_recovery_unknown"
        assert durable["recovery_failures"] == 2 and durable["used"] == 1
        assert loop._load(tmp_path)["check_repairs"] == 1
        assert len(attempts) == 2
        assert slot.read_bytes() == reserved
        assert (tmp_path / (qt.SLOTS + ".intent")).read_bytes() == intent
        assert (tmp_path / (qt.SLOTS + ".restore")).read_bytes() == backup
        assert [row.kind for row in rows] == ["question_dispatched"]
        assert not respondent.calls
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
    durable = json.loads((tmp_path / control.STATE).read_bytes())
    assert durable["recovery_failures"] == 0 and durable["used"] == 1
    assert loop._load(tmp_path)["check_repairs"] == 1
    restored(tmp_path, rows, respondent)
