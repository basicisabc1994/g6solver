# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Follow-up repair 1: failed startup retains generation-bound rollback ownership."""
import hashlib  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling B): derives the expected record_id.
import json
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
    """Bypass ordinary exception handlers at a publication boundary."""


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "question", candidate_event=H, pre_checkpoint_sha256=H)


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.mark.parametrize("fault", [OSError, ProcessCrash], ids=["io_error", "crash"])
@pytest.mark.parametrize("hold_marker", [False, True], ids=["reopen", "retain_until_published"])
def test_failed_start_marker_fault_preserves_rollback(tmp_path, sink, monkeypatch, fault, hold_marker):
    """Discarding a completed reservation's rollback evidence permanently charges an unstarted worker."""
    slot = tmp_path / qt.SLOTS
    restore = slot.with_name(slot.name + ".restore")
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    original_open = Path.open
    failed_start = marker_failures = 0

    def fail_start(self):
        nonlocal failed_start
        failed_start += 1
        raise RuntimeError("no worker capacity")

    def open_file(path, mode="r", *args, **kwargs):
        nonlocal marker_failures
        if failed_start and path == slot.with_name(slot.name + ".state.tmp") and "w" in mode:
            marker_failures += 1
            raise fault("rollback marker publication failed")
        return original_open(path, mode, *args, **kwargs)

    with monkeypatch.context() as faults:
        faults.setattr(threading.Thread, "start", fail_start)
        faults.setattr(Path, "open", open_file)
        with pytest.raises(fault):
            send(sink[0], tmp_path)
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling A): decode the owned envelope (same exact OLD bytes) and bind it to this session's intent.
        assert bytes.fromhex(json.loads(restore.read_bytes())["payload"]) == OLD
        assert (json.loads(restore.read_bytes())["owner"], json.loads(restore.read_bytes())["ledger_id"]) == (json.loads(slot.with_name(slot.name + ".intent").read_bytes())["owner"], json.loads(slot.with_name(slot.name + ".intent").read_bytes())["ledger_id"])
        if hold_marker:
            for _ in range(2):
                try:
                    assert qt.used(tmp_path) == 3  # Unpublishable recovery fails closed.
                except ProcessCrash:
                    assert fault is ProcessCrash
                # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling A): decode the owned envelope and bind it to this session's intent.
                assert bytes.fromhex(json.loads(restore.read_bytes())["payload"]) == OLD, "backup consumed before durable rollback marker"
                assert (json.loads(restore.read_bytes())["owner"], json.loads(restore.read_bytes())["ledger_id"]) == (json.loads(slot.with_name(slot.name + ".intent").read_bytes())["owner"], json.loads(slot.with_name(slot.name + ".intent").read_bytes())["ledger_id"])
    assert failed_start == 1 and marker_failures >= 1
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert slot.read_bytes() == OLD
    assert not restore.exists()
    sent = [row for row in sink[1] if row.kind == "question_dispatched"]
    cancelled = [row for row in sink[1] if row.kind == "question_dispatch_cancelled"]
    assert len(sent) == len(cancelled) == 1
    assert cancelled[0].data == {"dispatch_event": sent[0].event_id, "reason": "worker_not_started"}
    assert not respondent.calls
    assert not [row for row in sink[1] if row.kind == "question_received"]
    assert qt.checkpoint(sink[0], tmp_path, H) == "changed"
    assert [row for row in sink[1] if row.kind == "answer_checkpoint"][0].data["answer_event"] == "9" * 64


@pytest.mark.parametrize("suffix", ["restore.state", "restore"])
def test_started_worker_cleanup_error_keeps_spent_slot(tmp_path, sink, monkeypatch, suffix):
    """Treating every completed backup as a rollback request would refund a started worker."""
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    started = threading.Event()

    class ObservedRespondent(Respondent):
        def ask(self, *args):
            result = super().ask(*args)
            started.set()
            return result

    respondent = ObservedRespondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    original_unlink = Path.unlink
    # LEAD NOTE 2026-12-09 (w2b fu2 review 1, mis-injection): the fault was armed from the first status read,
    # before startup, so the dispatch was cap-refused and never reached cleanup. Arm it only once the worker
    # thread has started, so it hits the started worker's backup cleanup. Assertions unchanged.
    worker_started = threading.Event()
    original_start = threading.Thread.start

    def start(worker):
        result = original_start(worker)
        worker_started.set()
        return result

    def unlink(path, *args, **kwargs):
        if path == slot.with_name(slot.name + "." + suffix) and worker_started.is_set():
            raise OSError("accepted worker backup cleanup failed")
        return original_unlink(path, *args, **kwargs)

    with monkeypatch.context() as faults:
        faults.setattr(threading.Thread, "start", start)
        faults.setattr(Path, "unlink", unlink)
        with pytest.raises(OSError):
            send(sink[0], tmp_path)
    assert started.wait(3) and len(respondent.calls) == 1
    assert [qt.used(tmp_path) for _ in range(3)] == [2, 2, 2]
    ledger = json.loads(slot.read_bytes())
    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling B): record_id is the SHA-256 of the initial legacy primary bytes.
    assert ledger == {"used": 2, "pending": {"answer_event": "9" * 64, "pre": "8" * 64}, "extra": [7],
                      "record_id": hashlib.sha256(OLD).hexdigest(),
                      # LEAD NOTE 2026-12-09 (w2b fu3 r2, ruling 1): primary transaction generation, exactly 1 here.
                      "generation": 1}
    assert not [row for row in sink[1] if row.kind == "question_dispatch_cancelled"]


def test_old_generation_rollback_request_cannot_replace_new_completed_ledger(tmp_path, sink):
    """An explicit but stale rollback request must not resurrect an older pending answer."""
    slot = tmp_path / qt.SLOTS
    restore = slot.with_name(slot.name + ".restore")
    recovery_state = slot.with_name(slot.name + ".restore.state")
    slot.write_bytes(OLD)
    qt._prepare_slots(slot, OLD)
    recorded = json.loads(recovery_state.read_bytes())
    recorded["rollback"] = True
    old_marker = json.dumps(recorded).encode("utf-8")
    qt._restore_slots(slot, OLD)
    qt.mount(Respondent(qt.Reply("not_stated")))
    assert send(sink[0], tmp_path).ordinal == 2
    assert qt.checkpoint(sink[0], tmp_path, H) == "changed"
    newer = slot.read_bytes()
    restore.write_bytes(OLD)
    recovery_state.write_bytes(old_marker)
    assert [qt.used(tmp_path) for _ in range(3)] == [2, 2, 2]
    assert slot.read_bytes() == newer and "pending" not in json.loads(newer)
    # LEAD NOTE 2026-12-09 (w2b fu2 r3, ruling 5): an unowned stale rollback marker is refused by the owner-id
    # rule (was ""); the newer primary, the evidence bytes and the stale marker all stay, nothing pending.
    evidence = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.name.startswith(qt.SLOTS)}
    assert qt.checkpoint(sink[0], tmp_path, H) == "question_recovery_refused"
    assert [qt.used(tmp_path) for _ in range(3)] == [2, 2, 2]
    assert slot.read_bytes() == newer and "pending" not in json.loads(newer)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.name.startswith(qt.SLOTS)} == evidence
    assert recovery_state.read_bytes() == old_marker and restore.read_bytes() == OLD
