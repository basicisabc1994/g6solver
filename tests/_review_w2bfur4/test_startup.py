"""Faults on the retained backup's transition back into rollback ownership."""
import threading
from pathlib import Path

import pytest

from g6.harness import question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
OLD = (b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64
       + b'", "pre": "' + b"8" * 64 + b'"}, "extra": [7] }\n')


class ProcessCrash(BaseException):
    pass


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "inert question", candidate_event=H, pre_checkpoint_sha256=H)


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.mark.parametrize("fault", [OSError, ProcessCrash], ids=["io_error", "crash"])
def test_failed_worker_recovers_when_rollback_marker_cannot_be_published(tmp_path, sink, monkeypatch, fault):
    """The first rollback marker write fails before atomic publication; then I/O works."""
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    original_open = Path.open
    start_failed = marker_failed = False

    def fail_start(self):
        nonlocal start_failed
        start_failed = True
        raise RuntimeError("no worker capacity")

    def open_file(path, mode="r", *args, **kwargs):
        nonlocal marker_failed
        if start_failed and not marker_failed and path == slot.with_name(slot.name + ".state.tmp") and "w" in mode:
            marker_failed = True
            raise fault("rollback marker could not be opened")
        return original_open(path, mode, *args, **kwargs)

    with monkeypatch.context() as faults:
        faults.setattr(threading.Thread, "start", fail_start)
        faults.setattr(Path, "open", open_file)
        with pytest.raises(fault):
            send(sink[0], tmp_path)
    assert start_failed and marker_failed and not respondent.calls
    assert not [r for r in sink[1] if r.kind == "question_received"]
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    observations = [qt.used(tmp_path) for _ in range(3)]
    assert observations == [1, 1, 1] and slot.read_bytes() == OLD, (
        f"unstarted worker permanently charged a slot: used={observations}, before_reopen={before!r}, "
        f"primary={slot.read_bytes()!r}")
    # LEAD NOTE 2026-12-09 (w2b fu2 r2, ruling 1): restore before cancel; the cancellation is selected and checked after the three recovery opens.
    cancelled = [r for r in sink[1] if r.kind == "question_dispatch_cancelled"]
    assert len(cancelled) == 1 and cancelled[0].data["reason"] == "worker_not_started"
    assert qt.checkpoint(sink[0], tmp_path, H) == "changed"
