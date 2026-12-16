"""Reservation/answer/checkpoint ordering and retained-copy controls."""
import hashlib  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling B): derives the expected record_id.
import json
import threading
from pathlib import Path

import pytest

from g6.harness import question_transport as qt, session_frame
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401
from tests._review_w2bfur4.test_startup import H, send


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


def test_consumed_pending_is_not_resurrected_by_later_reservation(tmp_path, sink):
    (tmp_path / qt.ANSWERS).mkdir()
    qt.mount(Respondent(qt.Reply("answered", b"inert first answer"), qt.Reply("not_stated")))
    first = send(sink[0], tmp_path)
    assert first.answer_event and qt.checkpoint(sink[0], tmp_path, H) == "no_change"
    second = send(sink[0], tmp_path)
    assert second.ordinal == 2 and qt.used(tmp_path) == 2
    assert "pending" not in json.loads((tmp_path / qt.SLOTS).read_bytes())
    assert qt.checkpoint(sink[0], tmp_path, H) == ""
    assert len([r for r in sink[1] if r.kind == "answer_checkpoint"]) == 1


def test_older_answer_waits_for_reservation_and_keeps_newer_ordinal(tmp_path, sink, monkeypatch):
    """A late ordinal-1 answer publishes after ordinal-2 snapshots/writes the ledger."""
    entered, release_answer, received, inside_reservation, release_reservation = (threading.Event() for _ in range(5))
    results, errors = {}, []
    (tmp_path / qt.ANSWERS).mkdir()
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(b'{"used": 0, "extra": [7]}')

    class Respond:
        def ask(self, question, binding):
            if question == "first":
                entered.set()
                assert release_answer.wait(5)
                return qt.Reply("answered", b"inert delayed answer")
            return qt.Reply("not_stated")

    original_write, original_event = Path.write_bytes, session_frame.write

    def write(path, data):
        if path == slot and threading.current_thread().name == "second-dispatch":
            inside_reservation.set()
            assert release_reservation.wait(5)
        return original_write(path, data)

    def event(boundary, kind, data, **kwargs):
        result = original_event(boundary, kind, data, **kwargs)
        if kind == "question_received" and data["result"] == "answered":
            received.set()
        return result

    def run(question):
        try:
            results[question] = qt.dispatch(sink[0], tmp_path, question, candidate_event=H, pre_checkpoint_sha256=H)
        except BaseException as exc:
            errors.append(exc)

    qt.mount(Respond())
    monkeypatch.setattr(Path, "write_bytes", write)
    monkeypatch.setattr(session_frame, "write", event)
    first = threading.Thread(target=run, args=("first",), name="first-dispatch")
    second = threading.Thread(target=run, args=("second",), name="second-dispatch")
    try:
        first.start()
        assert entered.wait(3)
        second.start()
        assert inside_reservation.wait(3)
        release_answer.set()
        assert received.wait(3)
        release_reservation.set()
        first.join(5)
        second.join(5)
        assert not first.is_alive() and not second.is_alive() and not errors
        ledger = json.loads(slot.read_bytes())
        assert ledger == {"used": 2, "extra": [7],
                          "pending": {"answer_event": results["first"].answer_event, "pre": H},
                          # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling B): SHA-256 of the initial legacy primary bytes.
                          "record_id": hashlib.sha256(b'{"used": 0, "extra": [7]}').hexdigest(),
                          # LEAD NOTE 2026-12-09 (w2b fu3 r2, ruling 1): three primary transactions (two
                          # reservations, then the delayed answer publication): generation exactly 3.
                          "generation": 3}
        assert results["first"].ordinal == 1 and results["second"].ordinal == 2
        assert qt.checkpoint(sink[0], tmp_path, "b" * 64) == "changed"
        assert qt.used(tmp_path) == 2
    finally:
        release_answer.set()
        release_reservation.set()
        if first.ident is not None:
            first.join(5)
        if second.ident is not None:
            second.join(5)


@pytest.mark.parametrize("cut", ["restore.state", "restore"])
def test_started_workers_are_not_rolled_back_after_backup_cleanup_error(tmp_path, sink, monkeypatch, cut):
    """A retained but completed reservation copy must not be applied after a worker started."""
    started = threading.Event()

    class ObservedRespondent(Respondent):
        def ask(self, *args):
            result = super().ask(*args)
            started.set()
            return result

    respondent = ObservedRespondent(*(qt.Reply("not_stated") for _ in range(4)))
    qt.mount(respondent)
    original_unlink = Path.unlink
    fired = False

    def unlink(path, *args, **kwargs):
        nonlocal fired
        if not fired and path.name == qt.SLOTS + "." + cut and qt._slot_state(tmp_path / qt.SLOTS)["generation"] > 0:
            fired = True
            raise OSError("injected accepted-worker cleanup error")
        return original_unlink(path, *args, **kwargs)

    with monkeypatch.context() as faults:
        faults.setattr(Path, "unlink", unlink)
        with pytest.raises(OSError):
            send(sink[0], tmp_path)
    assert fired and started.wait(3) and len(respondent.calls) == 1
    assert qt.used(tmp_path) == 1
    assert send(sink[0], tmp_path).ordinal == 2
    assert send(sink[0], tmp_path).ordinal == 3
    assert send(sink[0], tmp_path).status == "cap_refused"
    assert len(respondent.calls) == 3 and qt.used(tmp_path) == 3
    assert not [r for r in sink[1] if r.kind == "question_dispatch_cancelled"]
