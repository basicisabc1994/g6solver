"""Repeated cancellation cuts and the retained pre-intent compatibility path."""
import json
import threading

import pytest

from g6.harness import question_transport as qt, session_frame
from tests.harness.test_stop_ask import Respondent
from tests._review_w2bfu2r2.test_intent_ownership import (  # noqa: F401
    H, OLD, cleanup, real_boundary, send,
)


class ProcessCrash(BaseException):
    pass


@pytest.mark.parametrize("fault", [OSError, ProcessCrash], ids=["io_error", "crash"])
def test_repeated_lost_cancellation_ack_is_idempotent(tmp_path, real_boundary, monkeypatch, fault):
    if not hasattr(qt, "_write_start"):
        pytest.skip("revision predates the intent protocol; this is a passing control, not a finding")
    boundary, held = real_boundary
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    original = session_frame.write
    attempts = []

    def publish(boundary, kind, data, **kwargs):
        result = original(boundary, kind, data, **kwargs)
        if kind == "question_dispatch_cancelled":
            attempts.append((kwargs.get("occurrence_id"), result.status))
            assert slot.read_bytes() == OLD
            raise fault("lost durable cancellation acknowledgement")
        return result

    def unavailable(worker):
        raise RuntimeError("no worker capacity")

    real_start = threading.Thread.start
    with monkeypatch.context() as cuts:
        cuts.setattr(session_frame, "write", publish)
        cuts.setattr(threading.Thread, "start", unavailable)
        with pytest.raises(fault):
            send(boundary, tmp_path)
        for _ in range(3):
            if fault is ProcessCrash:
                with pytest.raises(ProcessCrash):
                    qt.used(tmp_path)
            else:
                # LEAD NOTE 14 December 2026 (owner decision 9): the question was never sent, so status
                # reports the prior spend; dispatch stays refused while the cancellation acknowledgement is unresolved.
                assert qt.used(tmp_path) == 1
            assert slot.read_bytes() == OLD
            # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling A): the backup is an owned envelope; its decoded
            # payload is the same exact OLD bytes, bound to this session's own intent owner and ledger identity.
            envelope = json.loads(slot.with_name(slot.name + ".restore").read_bytes())
            own = json.loads(slot.with_name(slot.name + ".intent").read_bytes())
            assert bytes.fromhex(envelope["payload"]) == OLD
            assert (envelope["owner"], envelope["ledger_id"]) == (own["owner"], own["ledger_id"])
            assert json.loads(slot.with_name(slot.name + ".intent").read_bytes())["step"] == "restored"
        if fault is OSError:
            retained_intent = slot.with_name(slot.name + ".intent").read_bytes()
            rows_before_retry = held.events(task=boundary.task)
            worker_starts = []

            def retry_start(worker):
                worker_starts.append(worker)
                return real_start(worker)

            def unresolved_ack(boundary, kind, data, **kwargs):
                # Keep this dispatch probe separate from the status replay count above.
                if kind == "question_dispatch_cancelled":
                    raise OSError("lost durable cancellation acknowledgement")
                return original(boundary, kind, data, **kwargs)

            with monkeypatch.context() as retry:
                retry.setattr(threading.Thread, "start", retry_start)
                retry.setattr(session_frame, "write", unresolved_ack)
                with pytest.raises(qt.RecoveryUnknown, match=(
                        r"^question_recovery_unknown: question_recovery_unknown: "
                        r"lost durable cancellation acknowledgement$")):
                    send(boundary, tmp_path)
            assert not worker_starts
            assert not respondent.calls
            assert not [r for r in held.events(task=boundary.task) if r.kind == "question_received"]
            assert held.events(task=boundary.task) == rows_before_retry
            assert slot.read_bytes() == OLD
            assert slot.with_name(slot.name + ".intent").read_bytes() == retained_intent
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert len(attempts) == 4 and len({identity for identity, _ in attempts}) == 1
    assert [status for _, status in attempts] == ["written", "duplicate", "duplicate", "duplicate"]
    rows = held.events(task=boundary.task)
    assert len([r for r in rows if r.kind == "question_dispatch_cancelled"]) == 1
    assert not [r for r in rows if r.kind == "question_received"]
    assert not respondent.calls


def test_foreign_legacy_rollback_cannot_replace_completed_ledger(tmp_path, real_boundary, monkeypatch):
    """An authentic pre-intent rollback request must belong to this ledger, not merely its generation."""
    boundary, _ = real_boundary
    donor = tmp_path / "old-format"
    recipient = tmp_path / "current"
    donor.mkdir()
    recipient.mkdir()
    donor_slot = donor / qt.SLOTS
    donor_slot.write_bytes(OLD)
    qt._prepare_slots(donor_slot, OLD)
    donor_slot.write_bytes(b'{"used": 2, "interrupted": true}')
    qt._finish_slots(donor_slot, retain_backup=True)

    def no_marker(*args):
        raise OSError("interrupted legacy primary rollback marker")

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_mark_slots", no_marker)
        with pytest.raises(OSError):
            qt._restore_slots(donor_slot, OLD)
    marker = donor_slot.with_name(qt.SLOTS + ".restore.state").read_bytes()
    assert json.loads(marker)["rollback"] is True
    backup = donor_slot.with_name(qt.SLOTS + ".restore").read_bytes()

    slot = recipient / qt.SLOTS
    slot.write_bytes(OLD.replace(b'"extra": [7]', b'"extra": [42]').replace(b"9" * 64, b"6" * 64))
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    assert send(boundary, recipient).status == "sent"
    completed = slot.read_bytes()
    slot.with_name(qt.SLOTS + ".restore.state").write_bytes(marker)
    slot.with_name(qt.SLOTS + ".restore").write_bytes(backup)
    observed = [qt.used(recipient) for _ in range(3)]
    assert observed == [2, 2, 2] and slot.read_bytes() == completed, (
        f"foreign legacy rollback replaced a completed ledger: {observed}; ledger={slot.read_bytes()!r}")
