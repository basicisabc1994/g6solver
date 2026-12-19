# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair-3 completion: delayed replies, reservation ordering and cancellation."""
import hashlib
import json
import threading
from pathlib import Path

import pytest

from g6.harness import question_transport as qt, session_frame
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64


@pytest.fixture(autouse=True)
def unmount():
    yield
    qt.mount(None)


def send(boundary, folder, question="inert", before=None):
    return qt.dispatch(boundary, folder, question, candidate_event=H,
                       pre_checkpoint_sha256=H, _before_dispatch=before)


def delayed_answer_after_failed_restore(folder, boundary, monkeypatch, *, replace_failure):
    """Run an actual earlier worker across a newer failed reservation/restore."""
    entered, release = threading.Event(), threading.Event()
    results, errors = [], []
    slot = folder / qt.SLOTS
    (folder / qt.ANSWERS).mkdir()

    class Delayed:
        def ask(self, *args):
            entered.set()
            assert release.wait(5)
            return qt.Reply("answered", b"the earlier inert answer")

    qt.mount(Delayed())

    def first():
        try:
            results.append(send(boundary, folder))
        except BaseException as exc:
            errors.append(exc)

    worker = threading.Thread(target=first)
    event, atomic, replace = session_frame.write, qt._atomic_slot_file, Path.replace

    def missing(boundary, kind, data, **kwargs):
        if kind == "question_dispatched":
            return WriteResult("missing")
        return event(boundary, kind, data, **kwargs)

    def fail_restore(path, data):
        if path == slot and json.loads(data).get("used") == 1:
            raise OSError("restoration unavailable")
        return atomic(path, data)

    def fail_replace(path, target):
        if path == slot.with_name(slot.name + ".tmp") and Path(target) == slot:
            if json.loads(path.read_bytes()).get("used") == 1:
                raise OSError("restoration replace unavailable")
        return replace(path, target)

    try:
        worker.start()
        assert entered.wait(3)
        with monkeypatch.context() as cut:
            cut.setattr(session_frame, "write", missing)
            if replace_failure:
                cut.setattr(Path, "replace", fail_replace)
            else:
                cut.setattr(qt, "_atomic_slot_file", fail_restore)
            with pytest.raises(OSError):
                send(boundary, folder)
        release.set()
        worker.join(5)
        assert not worker.is_alive() and not errors
        return results[0]
    finally:
        release.set()
        worker.join(5)


def test_b1_stale_restore_preserves_real_answer(tmp_path, sink, monkeypatch):
    result = delayed_answer_after_failed_restore(tmp_path, sink[0], monkeypatch, replace_failure=True)
    assert result.result == "answered" and result.answer_event
    before = (tmp_path / qt.SLOTS).read_bytes()
    assert json.loads(before)["pending"]["answer_event"] == result.answer_event
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert (tmp_path / qt.SLOTS).read_bytes() == before
    assert qt.checkpoint(sink[0], tmp_path, "b" * 64) == "changed"


def test_b2_answer_recovers_newer_unconfirmed_start(tmp_path, sink, monkeypatch):
    result = delayed_answer_after_failed_restore(tmp_path, sink[0], monkeypatch, replace_failure=False)
    ledger = json.loads((tmp_path / qt.SLOTS).read_bytes())
    assert ledger["pending"]["answer_event"] == result.answer_event
    assert ledger["used"] == qt.used(tmp_path) == 1
    assert not (tmp_path / (qt.SLOTS + ".intent")).exists()
    assert qt.checkpoint(sink[0], tmp_path, H) == "no_change"


def test_b3_delayed_answer_waits_for_newer_reservation(tmp_path, sink, monkeypatch):
    entered, release, reserved, resume, received = (threading.Event() for _ in range(5))
    results, errors = {}, []
    slot = tmp_path / qt.SLOTS
    initial = b'{"used": 0, "extra": [7]}'
    slot.write_bytes(initial)
    (tmp_path / qt.ANSWERS).mkdir()

    class Replies:
        def ask(self, question, binding):
            if question == "first":
                entered.set()
                assert release.wait(5)
                return qt.Reply("answered", b"delayed inert answer")
            return qt.Reply("not_stated")

    write, event = Path.write_bytes, session_frame.write

    def reserve(path, data):
        if path == slot and threading.current_thread().name == "newer-reservation":
            reserved.set()
            assert resume.wait(5)
        return write(path, data)

    def record(boundary, kind, data, **kwargs):
        result = event(boundary, kind, data, **kwargs)
        if kind == "question_received" and data["result"] == "answered":
            received.set()
        return result

    def run(question):
        try:
            results[question] = send(sink[0], tmp_path, question)
        except BaseException as exc:
            errors.append(exc)

    qt.mount(Replies())
    monkeypatch.setattr(Path, "write_bytes", reserve)
    monkeypatch.setattr(session_frame, "write", record)
    first = threading.Thread(target=run, args=("first",))
    second = threading.Thread(target=run, args=("second",), name="newer-reservation")
    try:
        first.start()
        assert entered.wait(3)
        second.start()
        assert reserved.wait(3)
        release.set()
        assert received.wait(3)
        resume.set()
        first.join(5)
        second.join(5)
        assert not first.is_alive() and not second.is_alive() and not errors
        assert (results["first"].ordinal, results["second"].ordinal) == (1, 2)
        assert json.loads(slot.read_bytes()) == {
            "used": 2, "extra": [7], "generation": 3,
            "record_id": hashlib.sha256(initial).hexdigest(),
            "pending": {"answer_event": results["first"].answer_event, "pre": H}}
    finally:
        release.set()
        resume.set()
        first.join(5)
        if second.ident is not None:
            second.join(5)


def test_b4_successful_reservation_keeps_answer_extensions_and_generation(tmp_path, sink):
    slot = tmp_path / qt.SLOTS
    initial = b'{"used": 0, "extra": {"retained": [7]}}'
    slot.write_bytes(initial)
    (tmp_path / qt.ANSWERS).mkdir()
    qt.mount(Respondent(qt.Reply("answered", b"inert answer"), qt.Reply("not_stated")))
    first = send(sink[0], tmp_path)
    assert send(sink[0], tmp_path).ordinal == 2
    assert json.loads(slot.read_bytes()) == {
        "used": 2, "extra": {"retained": [7]}, "generation": 3,
        "record_id": hashlib.sha256(initial).hexdigest(),
        "pending": {"answer_event": first.answer_event, "pre": H}}
    assert qt.checkpoint(sink[0], tmp_path, H) == "no_change"


@pytest.mark.parametrize("failure", ["missing", "raise"])
def test_b5_failed_start_cancellation_surfaces_and_retries(tmp_path, sink, monkeypatch, failure):
    slot = tmp_path / qt.SLOTS
    previous = b'{ "used": 1, "extra": [7] }\n'
    slot.write_bytes(previous)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    event = session_frame.write

    def committed(proceed):
        assert proceed
        return event(sink[0], "control_decision", {"action": "ask"}).status == "written"

    def no_worker(worker):
        raise RuntimeError("no worker capacity")

    def cancel(boundary, kind, data, **kwargs):
        if kind == "question_dispatch_cancelled":
            assert slot.read_bytes() == previous
            if failure == "missing":
                return WriteResult("missing")
            raise OSError("cancellation unavailable")
        return event(boundary, kind, data, **kwargs)

    with monkeypatch.context() as cut:
        cut.setattr(threading.Thread, "start", no_worker)
        cut.setattr(session_frame, "write", cancel)
        with pytest.raises(OSError):
            send(sink[0], tmp_path, before=committed)
    assert not respondent.calls
    assert not [r for r in sink[1] if r.kind == "question_received"]
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert slot.read_bytes() == previous
    cancelled = [r for r in sink[1] if r.kind == "question_dispatch_cancelled"]
    sent = [r for r in sink[1] if r.kind == "question_dispatched"]
    assert len(cancelled) == len(sent) == 1
    assert cancelled[0].data == {"dispatch_event": sent[0].event_id, "reason": "worker_not_started"}
