# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair 2: delayed replies, spent observations, and retryable receipt recovery.

The Stop proof keeps the real OS session mutex. Publication/read faults are at
Path.replace/Path.read_bytes, never synthetic reader results.
"""
import importlib
import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink, real_sink  # noqa: F401
from tests.harness.test_stop_ask_fu4_repair1 import ordinary
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


class Gated:
    def __init__(self):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.calls = 0

    def ask(self, question, binding):
        self.calls += 1
        if self.calls == 1:
            self.entered.set()
            self.release.wait(25)
            return qt.Reply("answered", b"older answer")
        return qt.Reply("answered", b"newer answer")


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "inert", candidate_event=H, pre_checkpoint_sha256=H)


def test_delayed_reply_after_newer_checkpoint_is_fenced(tmp_path, real_sink):
    """Removing the published answer ordinal resurrects the older reply."""
    boundary, events = real_sink
    transport = Gated()
    qt.mount(transport)
    results = []
    worker = threading.Thread(target=lambda: results.append(send(boundary, tmp_path)), daemon=True)
    worker.start()
    try:
        assert transport.entered.wait(5)
        newer = send(boundary, tmp_path)
        assert (newer.status, newer.result, newer.ordinal) == ("sent", "answered", 2)
        assert qt.checkpoint(boundary, tmp_path, "b" * 64) == "changed"
    finally:
        transport.release.set()
        worker.join(15)
    assert not worker.is_alive() and len(results) == 1
    assert (results[0].status, results[0].result, results[0].ordinal) == ("sent", "answered", 1)
    importlib.reload(qt)
    assert qt.checkpoint(boundary, tmp_path, "c" * 64) == ""
    assert [e.data["answer_event"] for e in events() if e.kind == "answer_checkpoint"] == [newer.answer_event]


def test_real_stop_mutex_excludes_newer_dispatch_until_older_reply(tmp_path, attributed_sink, monkeypatch):
    """Removing advance's OS session mutex admits the competing process's review."""
    boundary, rows = attributed_sink
    monkeypatch.setattr(qt, "MAX_SECONDS", 30)
    transport = Gated()
    qt.mount(transport)
    pending_stop(tmp_path, boundary, monkeypatch)
    results = []
    worker = threading.Thread(
        target=lambda: results.append(loop.advance(tmp_path, TASK, "HEAD", tmp_path)), daemon=True)
    worker.start()
    try:
        assert transport.entered.wait(5)
        # A separate interpreter cannot inherit control._HELD or the Python lock.
        script = """
import json, sys
from pathlib import Path
from g6.harness import completion_loop as loop
folder = Path(sys.argv[1])
loop.settle = lambda: None
entered = []
def review(*args):
    entered.append(True)
    return loop.Step(loop.STOP, 'review entered')
loop._advance = review
step = loop.advance(folder, 'inert task', 'HEAD', folder)
print(json.dumps([step.action, step.code, entered]))
"""
        child = subprocess.run([sys.executable, "-B", "-c", script, str(tmp_path)],
                               capture_output=True, text=True, timeout=15, check=True)
        action, code, entered = json.loads(child.stdout)
        assert (action, entered) == (loop.WAIT, [])
        assert code and transport.calls == 1
        assert not [e for e in rows if e.kind == "answer_checkpoint"]
    finally:
        transport.release.set()
        worker.join(15)
    assert not worker.is_alive() and results[0].action == loop.CONTINUE
    older = next(e.event_id for e in rows if e.kind == "question_received")

    # Checkpoint the first answer within the next real Stop before its new ask.
    review = loop._advance

    def next_review(*args):
        assert qt.checkpoint(boundary, tmp_path, "b" * 64) == "changed"
        return review(*args)

    monkeypatch.setattr(loop, "_advance", next_review)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).action == loop.CONTINUE
    received = [e.event_id for e in rows if e.kind == "question_received"]
    assert len(received) == 2 and transport.calls == 2

    def final_review(*args):
        assert qt.checkpoint(boundary, tmp_path, "c" * 64) == "changed"
        return loop.Step(loop.STOP, "report")

    monkeypatch.setattr(loop, "_advance", final_review)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
    assert [e.data["answer_event"] for e in rows if e.kind == "answer_checkpoint"] == [older, received[1]]
    assert qt.checkpoint(boundary, tmp_path, H) == ""


class NonAnswer:
    def __init__(self):
        self.replied = threading.Event()
        self.calls = 0

    def ask(self, question, binding):
        self.calls += 1
        self.replied.set()
        return qt.Reply("not_stated")


def test_one_settlement_replace_fault_survives_restart(tmp_path, attributed_sink, monkeypatch):
    """Without the bounded settlement retry an observer retains an unresolved intent."""
    boundary, _ = attributed_sink
    transport = NonAnswer()
    qt.mount(transport)
    original = Path.replace
    failed = []

    def replace(path, target):
        if transport.replied.is_set() and Path(target) == tmp_path / (qt.SLOTS + ".intent") and not failed:
            failed.append(True)
            raise OSError("one settlement publication fault")
        return original(path, target)

    with monkeypatch.context() as cut:
        cut.setattr(Path, "replace", replace)
        result = send(boundary, tmp_path)
    assert failed and result.result == "not_stated"
    importlib.reload(qt)
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    ordinary(tmp_path, monkeypatch)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
    assert not (tmp_path / (qt.SLOTS + ".intent")).exists()


def test_unsettled_spend_stays_one_until_receipt_ledger_recovers(tmp_path, real_sink, monkeypatch):
    """A receipt read outage must neither inflate spend nor become permanent refusal."""
    boundary, _ = real_sink
    transport = NonAnswer()
    qt.mount(transport)
    original_replace = Path.replace

    def replace(path, target):
        if transport.replied.is_set() and Path(target) == tmp_path / (qt.SLOTS + ".intent"):
            raise OSError("settlement publications unavailable")
        return original_replace(path, target)

    with monkeypatch.context() as cut:
        cut.setattr(Path, "replace", replace)
        with pytest.raises(OSError):
            send(boundary, tmp_path)
    importlib.reload(qt)
    intent = tmp_path / (qt.SLOTS + ".intent")
    before = intent.read_bytes()
    chain = boundary.record.run_chain(boundary.task, boundary.run).path
    original_read = Path.read_bytes

    def read(path):
        if path == chain:
            raise OSError("receipt ledger temporarily unreadable")
        return original_read(path)

    ordinary(tmp_path, monkeypatch)
    with monkeypatch.context() as cut:
        cut.setattr(Path, "read_bytes", read)
        for _ in range(control.MAX_RECOVERY_FAILURES + 2):
            assert qt.used(tmp_path) == 1
            with pytest.raises(qt.OwedWriteFailed):
                send(boundary, tmp_path)
            step = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
            assert (step.action, step.code) == (loop.STOP, control.RECOVERY_UNKNOWN)
            assert "retry Stop" in step.note
            assert control._load(tmp_path).get("recovery_failures", 0) == 0
            assert intent.read_bytes() == before
            assert transport.calls == 1
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
    assert qt.used(tmp_path) == 1 and not intent.exists()
