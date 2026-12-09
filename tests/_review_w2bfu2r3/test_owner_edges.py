"""New review probes. All production imports come from run.py's named git archive."""
import json
import threading

import pytest

from g6.harness import question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
OLD = (b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64
       + b'", "pre": "' + b"8" * 64 + b'"}, "extra": [7] }\n')
REFUSED = "question_recovery_refused"


class Crash(BaseException):
    pass


def send(boundary, folder, **kwargs):
    return qt.dispatch(boundary, folder, "inert", candidate_event=H,
                       pre_checkpoint_sha256=H, **kwargs)


def evidence(slot):
    return {p.name: p.read_bytes() for p in slot.parent.iterdir()
            if p.name.startswith(qt.SLOTS)}


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.mark.parametrize("terminal", ["started", "cancelled"])
def test_terminal_cleanup_refuses_foreign_backup_marker(tmp_path, sink, monkeypatch, terminal):
    """A valid own intent does not confer ownership of another attempt's backup marker."""
    donor, recipient = tmp_path / "donor", tmp_path / "recipient"
    donor.mkdir()
    recipient.mkdir()
    donor_slot, slot = donor / qt.SLOTS, recipient / qt.SLOTS
    donor_slot.write_bytes(OLD)
    slot.write_bytes(OLD)
    # The real ledger write path supplies a different owner and its matching backup.
    qt._prepare_slots(donor_slot, OLD)
    foreign = {suffix: donor_slot.with_name(donor_slot.name + suffix).read_bytes()
               for suffix in (".restore", ".restore.state")}
    completed_call = threading.Event()

    class ObservedRespondent(Respondent):
        def ask(self, *args):
            result = super().ask(*args)
            completed_call.set()
            return result

    respondent = ObservedRespondent(qt.Reply("not_stated"))
    qt.mount(respondent)

    def stop_cleanup(*args):
        raise Crash("terminal intent durable; cleanup not run")

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_clean_start", stop_cleanup)
        with pytest.raises(Crash):
            send(sink[0], recipient, _before_dispatch=lambda proceed: terminal == "started")
    intent = json.loads(qt._start_file(slot).read_bytes())
    assert intent["step"] == terminal
    if terminal == "started":
        assert completed_call.wait(3), "previously confirmed transport did not finish"
    marker = json.loads(foreign[".restore.state"])
    assert marker.get("owner") != intent.get("owner") or "owner" not in marker
    for suffix, data in foreign.items():
        slot.with_name(slot.name + suffix).write_bytes(data)
    before, rows, calls = evidence(slot), len(sink[1]), len(respondent.calls)
    result = qt._recover_start(slot)
    after = evidence(slot)
    removed = sorted(before.keys() - after.keys())
    changed = sorted(key for key in before.keys() & after.keys() if before[key] != after[key])
    assert result == REFUSED and after == before, (
        f"foreign evidence accepted: result={result!r}, removed={removed}, changed={changed}")
    assert len(sink[1]) == rows and len(respondent.calls) == calls


@pytest.mark.parametrize("owner", [{"request_id": "f" * 64}, "unknown"], ids=["partial", "wrong_type"])
def test_unknown_state_owner_is_refused_before_dispatch(tmp_path, sink, owner):
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    qt._mark_slots(slot, {"generation": 1, "mid_write": False, "owner": owner})
    before = evidence(slot)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    result = send(sink[0], tmp_path)
    assert result.status == "unavailable", (
        f"unknown state owner accepted: status={result.status}, transport_calls={len(respondent.calls)}, "
        f"changed_files={sorted(key for key, data in evidence(slot).items() if before.get(key) != data)}")
    assert evidence(slot) == before
    assert not respondent.calls and not sink[1]


def test_copied_legacy_sidecars_cannot_refund_another_ledger(tmp_path, sink, monkeypatch):
    """Copy only authentic recovery sidecars, leaving the recipient primary untouched."""
    donor, recipient = tmp_path / "donor", tmp_path / "recipient"
    donor.mkdir()
    recipient.mkdir()
    donor_slot, slot = donor / qt.SLOTS, recipient / qt.SLOTS
    donor_slot.write_bytes(OLD)
    qt._prepare_slots(donor_slot, OLD)
    donor_slot.write_bytes(b'{"used": 2}')
    qt._finish_slots(donor_slot, retain_backup=True)

    def interrupt_marker(*args):
        raise Crash("legacy rollback marker durable; primary state not rebound")

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_mark_slots", interrupt_marker)
        with pytest.raises(Crash):
            qt._restore_slots(donor_slot, OLD)
    marker = json.loads(donor_slot.with_name(qt.SLOTS + ".restore.state").read_bytes())
    assert marker["rollback"] is True
    slot.write_bytes(OLD.replace(b"[7]", b"[42]"))
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    assert send(sink[0], recipient).status == "sent"
    primary = slot.read_bytes()
    for suffix in (".state", ".restore", ".restore.state"):
        slot.with_name(slot.name + suffix).write_bytes(donor_slot.with_name(donor_slot.name + suffix).read_bytes())
    before = evidence(slot)
    observed = [qt.used(recipient) for _ in range(3)]
    assert observed == [2, 2, 2], (
        f"copied foreign sidecars refunded a confirmed send: used={observed}; "
        f"recipient_primary_replaced={slot.read_bytes() != primary}")
    assert slot.read_bytes() == primary and evidence(slot) == before


def test_unconfirmed_replay_refuses_foreign_backup_marker(tmp_path, sink, monkeypatch):
    """An unconfirmed own intent must not consume another owner's restore record."""
    donor, recipient = tmp_path / "donor", tmp_path / "recipient"
    donor.mkdir()
    recipient.mkdir()
    donor_slot, slot = donor / qt.SLOTS, recipient / qt.SLOTS
    donor_slot.write_bytes(OLD)
    slot.write_bytes(OLD)
    qt._prepare_slots(donor_slot, OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)

    def no_worker(worker):
        raise RuntimeError("worker capacity unavailable")

    with monkeypatch.context() as cut:
        cut.setattr(threading.Thread, "start", no_worker)
        cut.setattr(qt, "_recover_start", lambda path: None)
        assert send(sink[0], recipient).status == "unavailable"
    assert json.loads(qt._start_file(slot).read_bytes())["step"] == "starting"
    for suffix in (".restore", ".restore.state"):
        slot.with_name(slot.name + suffix).write_bytes(donor_slot.with_name(donor_slot.name + suffix).read_bytes())
    before, rows = evidence(slot), len(sink[1])
    result = qt._recover_start(slot)
    after = evidence(slot)
    assert result == REFUSED and after == before and len(sink[1]) == rows, (
        f"foreign evidence accepted during refund: result={result!r}; "
        f"removed={sorted(before.keys() - after.keys())}; cancellation_rows={len(sink[1]) - rows}")
    assert not respondent.calls
