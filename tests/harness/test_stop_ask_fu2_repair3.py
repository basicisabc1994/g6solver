# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair 3: durable request/attempt ownership gates every recovery mutation."""
import hashlib
import json
import threading

import pytest

from g6.harness import question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
OLD = b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64 + b'", "pre": "' + b"8" * 64 + b'"}, "extra": [7] }\n'
REFUSED = "question_recovery_refused"


def send(boundary, folder, **kwargs):
    return qt.dispatch(boundary, folder, "inert", candidate_event=H, pre_checkpoint_sha256=H, **kwargs)


def evidence(slot):
    return {suffix: slot.with_name(slot.name + suffix).read_bytes()
            for suffix in ("", ".state", ".intent", ".restore", ".restore.state")
            if slot.with_name(slot.name + suffix).exists()}


def replay(slot, held):
    for suffix, data in held.items():
        if suffix not in ("", ".state"):
            slot.with_name(slot.name + suffix).write_bytes(data)


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.mark.parametrize("cancel", [False, True], ids=["completed", "cancelled"])
def test_owner_precedes_reservation_and_survives_terminal_state(tmp_path, sink, monkeypatch, cancel):
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    qt.mount(Respondent(qt.Reply("not_stated")))
    prepare = qt._prepare_slots
    owners = []

    def reserve(path, previous):
        intent = json.loads(qt._start_file(path).read_bytes())
        owner = intent.get("owner")
        assert isinstance(owner, dict), "durable intent has no attempt owner before reservation"
        assert owner["request_id"] == intent["request_id"] and qt._hex(owner["nonce"])
        owners.append(owner)
        return prepare(path, previous)

    monkeypatch.setattr(qt, "_prepare_slots", reserve)
    send(sink[0], tmp_path, _before_dispatch=lambda proceed: not cancel)
    state = qt._slot_state(slot)
    assert state["owner"] == owners[0]
    assert state["start_outcome"] == ("cancelled" if cancel else "started")
    assert not qt._start_file(slot).exists()
    if cancel:
        assert slot.read_bytes() == OLD
    # Every attempt gets a fresh nonce, even when the prior attempt was cancelled.
    send(sink[0], tmp_path, _before_dispatch=lambda proceed: False)
    assert owners[1]["nonce"] != owners[0]["nonce"]


def test_own_starting_replay_cannot_undo_confirmation(tmp_path, sink, monkeypatch):
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    qt.mount(Respondent(qt.Reply("not_stated")))
    captured = {}
    start = threading.Thread.start

    def observe(worker):
        captured.update(evidence(slot))
        return start(worker)

    with monkeypatch.context() as observation:
        observation.setattr(threading.Thread, "start", observe)
        assert send(sink[0], tmp_path).status == "sent"
    replay(slot, captured)
    before = evidence(slot)
    for _ in range(3):
        assert qt.used(tmp_path) == 2, "pre-confirmation replay refunded confirmed worker"
    assert evidence(slot) == before
    assert not [row for row in sink[1] if row.kind == "question_dispatch_cancelled"]


@pytest.mark.parametrize("terminal", [False, True], ids=["starting", "cancelled"])
def test_foreign_intent_is_refused_without_any_mutation(tmp_path, sink, monkeypatch, terminal):
    donor, recipient = tmp_path / "donor", tmp_path / "recipient"
    donor.mkdir()
    recipient.mkdir()
    donor_slot, slot = donor / qt.SLOTS, recipient / qt.SLOTS
    donor_slot.write_bytes(OLD)
    slot.write_bytes(OLD.replace(b"[7]", b"[42]"))
    qt.mount(Respondent(qt.Reply("not_stated"), qt.Reply("not_stated")))
    captured = {}
    if terminal:
        clean = qt._clean_start

        def observe(path, intent):
            captured.update(evidence(path))
            return clean(path, intent)

        with monkeypatch.context() as observation:
            observation.setattr(qt, "_clean_start", observe)
            send(sink[0], donor, _before_dispatch=lambda proceed: False)
    else:
        start = threading.Thread.start

        def observe(worker):
            captured.update(evidence(donor_slot))
            return start(worker)

        with monkeypatch.context() as observation:
            observation.setattr(threading.Thread, "start", observe)
            send(sink[0], donor)
    send(sink[0], recipient)
    replay(slot, captured)
    before = evidence(slot)
    for _ in range(3):
        assert qt._recover_start(slot) == REFUSED, "foreign intent was accepted"
        assert qt.used(recipient) == 2
        assert evidence(slot) == before
    assert send(sink[0], recipient).status == "unavailable"
    assert evidence(slot) == before


@pytest.mark.parametrize("legacy", [False, True], ids=["foreign_owner", "no_owner"])
def test_legacy_rollback_requires_owner_and_preserves_readability(tmp_path, sink, legacy):
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    qt.mount(Respondent(qt.Reply("not_stated")))
    send(sink[0], tmp_path)
    state = qt._slot_state(slot)
    marker = dict(state, mid_write=True, rollback=True, absent=False,
                  restore_sha256=hashlib.sha256(OLD).hexdigest())
    if legacy:
        marker.pop("owner", None)
        state.pop("owner", None)
        qt._mark_slots(slot, state)
    else:
        marker["owner"] = {"request_id": "f" * 64, "nonce": "e" * 64}
    slot.with_name(slot.name + ".restore").write_bytes(OLD)
    slot.with_name(slot.name + ".restore.state").write_bytes(json.dumps(marker).encode())
    before = evidence(slot)
    for _ in range(3):
        assert qt.used(tmp_path) == 2, "foreign rollback replaced readable primary"
        assert evidence(slot) == before
        with pytest.raises(OSError, match=REFUSED):
            qt._restore_slots(slot, OLD)
        assert evidence(slot) == before
    rows = len(sink[1])
    assert send(sink[0], tmp_path).status == "unavailable"
    assert qt.checkpoint(sink[0], tmp_path, H) == REFUSED
    assert evidence(slot) == before and len(sink[1]) == rows


def test_own_unconfirmed_start_recovers_with_retained_owner(tmp_path, sink, monkeypatch):
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)

    def fail(worker):
        raise RuntimeError("no worker")

    with monkeypatch.context() as failure:
        failure.setattr(threading.Thread, "start", fail)
        failure.setattr(qt, "_recover_start", lambda path: None)
        assert send(sink[0], tmp_path).status == "unavailable"
    intent = json.loads(qt._start_file(slot).read_bytes())
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert qt._slot_state(slot).get("owner") == intent.get("owner") is not None
    assert qt._slot_state(slot)["start_outcome"] == "cancelled"
    assert slot.read_bytes() == OLD and not respondent.calls
