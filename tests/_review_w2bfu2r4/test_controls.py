"""Passing controls delimiting the new review 4 failures."""
import json
import threading

import pytest

from g6.harness import question_transport as qt, session_frame
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401
from tests._review_w2bfu2r4.test_ledger_edges import H, OLD, REFUSED, cleanup, evidence, send  # noqa: F401


@pytest.mark.parametrize("sidecar", [False, True], ids=["no_sidecar", "unowned_legacy_sidecar"])
def test_ordinary_legacy_attempt_and_checkpoint_remain_usable(tmp_path, sink, sidecar):
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    if sidecar:
        qt._mark_slots(slot, {"generation": 7, "mid_write": False})
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    assert qt.used(tmp_path) == 1
    assert send(sink[0], tmp_path).status == "sent"
    assert qt.used(tmp_path) == 2 and len(respondent.calls) == 1
    assert json.loads(slot.read_bytes())["extra"] == [7]
    assert qt.checkpoint(sink[0], tmp_path, H) == "changed"
    assert qt.used(tmp_path) == 2


def test_foreign_checkpoint_recovery_marker_is_read_only(tmp_path, sink):
    if not hasattr(qt, "_owner"):
        pytest.skip("positive owner-rule control applies to repair 3")
    donor, recipient = tmp_path / "donor", tmp_path / "recipient"
    donor.mkdir()
    recipient.mkdir()
    source, slot = donor / qt.SLOTS, recipient / qt.SLOTS
    source.write_bytes(OLD)
    slot.write_bytes(OLD)
    qt._prepare_slots(source, OLD)
    qt.mount(Respondent(qt.Reply("not_stated")))
    assert send(sink[0], recipient).status == "sent"
    for suffix in (".restore", ".restore.state"):
        slot.with_name(slot.name + suffix).write_bytes(source.with_name(source.name + suffix).read_bytes())
    before, rows = evidence(slot), len(sink[1])
    assert qt.checkpoint(sink[0], recipient, H) == REFUSED
    assert evidence(slot) == before and len(sink[1]) == rows


def test_own_start_cancellation_retries_after_real_event_ack_loss(tmp_path, monkeypatch):
    if not hasattr(qt, "_recover_start"):
        pytest.skip("positive retry control applies to the intent protocol")
    from g6.harness.workflow.record import ProjectRecord
    from g6.harness.workflow_boundary import EventBoundary

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    record = ProjectRecord("b" * 64)
    run = record.start_run("c" * 64, "tool_calls", "review-4-control", baseline_sha256=H)
    boundary = EventBoundary(record, "c" * 64, run, "d" * 64, "repair")
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    original = session_frame.write
    attempts = []

    def lost_ack(boundary, kind, data, **kwargs):
        result = original(boundary, kind, data, **kwargs)
        if kind == "question_dispatch_cancelled":
            attempts.append(kwargs["occurrence_id"])
            raise OSError("durable cancellation acknowledgement lost")
        return result

    def no_worker(worker):
        raise RuntimeError("worker unavailable")

    with monkeypatch.context() as fault:
        fault.setattr(session_frame, "write", lost_ack)
        fault.setattr(threading.Thread, "start", no_worker)
        with pytest.raises(OSError):
            send(boundary, tmp_path)
        for _ in range(2):
            qt.used(tmp_path)
            assert slot.read_bytes() == OLD
            # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling A): the backup is an owned envelope; its decoded
            # payload is the same exact OLD bytes, bound to this session's own intent owner and ledger identity.
            envelope = json.loads(slot.with_name(slot.name + ".restore").read_bytes())
            own = json.loads(slot.with_name(slot.name + ".intent").read_bytes())
            assert bytes.fromhex(envelope["payload"]) == OLD
            assert (envelope["owner"], envelope["ledger_id"]) == (own["owner"], own["ledger_id"])
    assert len(attempts) == 3 and len(set(attempts)) == 1
    if hasattr(qt, "_START_BOUNDARIES"):
        qt._START_BOUNDARIES.pop(slot, None)
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert slot.read_bytes() == OLD and not respondent.calls
    rows = record.events(task=boundary.task)
    assert len([r for r in rows if r.kind == "question_dispatch_cancelled"]) == 1
    assert not [r for r in rows if r.kind == "question_received"]
