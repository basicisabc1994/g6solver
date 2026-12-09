"""Offline probes for refusal persistence through the real Stop entry point."""
import json
import threading

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
REFUSED = "question_recovery_refused"
OLD = b'{ "used": 1, "extra": [7] }\n'


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "inert", candidate_event=H, pre_checkpoint_sha256=H)


def evidence(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.name.startswith(qt.SLOTS)}


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


def refused_session(folder, boundary, monkeypatch):
    (folder / qt.SLOTS).write_bytes(OLD)
    qt.mount(Respondent(qt.Reply("not_stated")))
    with monkeypatch.context() as fault:
        fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
        fault.setattr(qt, "_recover_start", lambda path: None)
        assert send(boundary, folder).status == "unavailable"
    path = folder / (qt.SLOTS + ".intent")
    intent = json.loads(path.read_bytes())
    intent["owner"] = None
    path.write_bytes(json.dumps(intent).encode())
    # A real failed admission, not a mocked dispatch result.
    assert qt._recover_start(folder / qt.SLOTS) == REFUSED


def test_refused_stop_does_not_spend_a_continuation(tmp_path, sink, monkeypatch):
    refused_session(tmp_path, sink[0], monkeypatch)
    pending_stop(tmp_path, sink[0], monkeypatch)
    before = loop._load(tmp_path).get("check_repairs", 0)
    result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert loop._load(tmp_path).get("check_repairs", 0) == before, (
        f"refused Stop used a repair: result={result}")
    assert result.action == loop.STOP and result.code == REFUSED


def test_next_stop_retains_terminal_refusal(tmp_path, sink, monkeypatch):
    refused_session(tmp_path, sink[0], monkeypatch)
    pending_stop(tmp_path, sink[0], monkeypatch)
    first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    before, rows = evidence(tmp_path), len(sink[1])
    # The next Stop does not produce another review-bound question.
    # Keep real loop.advance, stopping context and stop_or_ask.
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))
    second = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert second.action == loop.STOP and second.code == REFUSED, (
        f"next Stop lost persisted refusal: first={first}, second={second}; state={control._load(tmp_path)}")
    assert evidence(tmp_path) == before and len(sink[1]) == rows


def test_repeated_refused_stop_never_falls_through_to_decision(tmp_path, sink, monkeypatch):
    refused_session(tmp_path, sink[0], monkeypatch)
    pending_stop(tmp_path, sink[0], monkeypatch)
    before, rows = evidence(tmp_path), len(sink[1])
    results = [loop.advance(tmp_path, TASK, "HEAD", tmp_path) for _ in range(loop.MAX_REPAIRS + 1)]
    assert [(r.action, r.code) for r in results] == [(loop.STOP, REFUSED)] * len(results), (
        f"refusal exhausted repair allowance: {results}; "
        f"events={[(r.kind, r.data.get('action')) for r in sink[1][rows:]]}")
    assert evidence(tmp_path) == before and len(sink[1]) == rows


@pytest.mark.parametrize("withdraw_at", ["before-stop", "checkpoint"])
def test_next_stop_after_refusal_with_withdrawn_transport(tmp_path, sink, monkeypatch, withdraw_at):
    refused_session(tmp_path, sink[0], monkeypatch)
    pending_stop(tmp_path, sink[0], monkeypatch)
    first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    before, rows = evidence(tmp_path), len(sink[1])
    pending_stop(tmp_path, sink[0], monkeypatch, withdraw_at=withdraw_at)
    second = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert second.action == loop.STOP and second.code == REFUSED
    assert evidence(tmp_path) == before and len(sink[1]) == rows
