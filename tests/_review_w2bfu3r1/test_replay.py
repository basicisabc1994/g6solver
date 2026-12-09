"""Authentic byte replays; no owner/nonce/ledger identity is forged."""
import json
import threading

import pytest

from g6.harness import question_transport as qt
from tests.harness.test_stop_ask import Respondent

H = "a" * 64
OLD = (b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64
       + b'", "pre": "' + b"8" * 64 + b'"}, "extra": [7] }\n')
REFUSED = "question_recovery_refused"


class Crash(BaseException):
    pass


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "inert", candidate_event=H, pre_checkpoint_sha256=H)


def evidence(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir()
            if p.name.startswith(qt.SLOTS) and not p.name.endswith(".tmp")}


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.fixture
def sink(tmp_path, monkeypatch):
    from g6.harness.workflow.record import ProjectRecord
    from g6.harness.workflow_boundary import EventBoundary
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    record = ProjectRecord("b" * 64)
    run = record.start_run("c" * 64, "tool_calls", "fu3-replay", baseline_sha256=H)
    boundary = EventBoundary(record, "c" * 64, run, "d" * 64, "repair")

    class Rows:
        def __len__(self):
            return len(record.events(task=boundary.task))

    return boundary, Rows()


@pytest.mark.parametrize("protocol", ["checkpoint", "start"])
def test_replayed_prior_attempt_cannot_refund_confirmed_send(tmp_path, sink, monkeypatch, protocol):
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(*[qt.Reply("not_stated") for _ in range(4)])
    qt.mount(respondent)
    if protocol == "checkpoint":
        original_prepare = qt._prepare_slots

        def prepared(*args):
            original_prepare(*args)
            raise Crash("legitimate checkpoint prepared, primary not yet written")

        with monkeypatch.context() as fault:
            fault.setattr(qt, "_prepare_slots", prepared)
            with pytest.raises(Crash):
                qt.checkpoint(sink[0], tmp_path, H)
        captured = evidence(tmp_path)
        captured.pop(qt.SLOTS)
    else:
        with monkeypatch.context() as fault:
            fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
            fault.setattr(qt, "_recover_start", lambda path: None)
            assert send(sink[0], tmp_path).status == "unavailable"
        captured = evidence(tmp_path)
        captured.pop(qt.SLOTS)
    assert qt.used(tmp_path) == 1
    assert send(sink[0], tmp_path).status == "sent"
    assert qt.used(tmp_path) == 2 and len(respondent.calls) == 1
    confirmed = slot.read_bytes()
    # Reinstall only the authentic earlier recovery set at its original ledger path.
    for name, data in captured.items():
        (tmp_path / name).write_bytes(data)
    replayed, rows = evidence(tmp_path), len(sink[1])
    observed = [qt.used(tmp_path) for _ in range(3)]
    assert observed == [2, 2, 2] and slot.read_bytes() == confirmed, (
        f"stale {protocol} recovery refunded a confirmed send: used={observed}; "
        f"primary_changed={slot.read_bytes() != confirmed}; new_events={len(sink[1]) - rows}")
    assert send(sink[0], tmp_path).result == REFUSED
    assert evidence(tmp_path) == replayed and len(sink[1]) == rows
    assert len(respondent.calls) == 1
