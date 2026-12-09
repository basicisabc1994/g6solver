"""Review 4: public checkpoint recovery, using production from run.py's git archive."""
import json
from pathlib import Path

import pytest

from g6.harness import question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
OLD = (b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64
       + b'", "pre": "' + b"8" * 64 + b'"}, "extra": [7] }\n')
REFUSED = "question_recovery_refused"


class Crash(BaseException):
    """Abrupt process exit, bypassing publication's Exception rollback."""


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "inert", candidate_event=H, pre_checkpoint_sha256=H)


def evidence(slot):
    return {p.name: p.read_bytes() for p in slot.parent.iterdir()
            if p.name.startswith(qt.SLOTS)}


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.mark.parametrize("legacy", [False, True], ids=["owned", "legacy"])
@pytest.mark.parametrize("cut", ["backup_published", "restore_marker_removed", "finish_marker_removed"])
def test_own_checkpoint_cut_does_not_permanently_block_session(tmp_path, sink, monkeypatch, legacy, cut):
    """Only authentic local writes: no copied evidence, forged owner or intent."""
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"), qt.Reply("not_stated"))
    qt.mount(respondent)
    if not legacy:
        assert send(sink[0], tmp_path).status == "sent"
    prior, count = slot.read_bytes(), qt.used(tmp_path)
    assert "pending" in json.loads(prior)
    atomic, unlink, write = qt._atomic_slot_file, Path.unlink, Path.write_bytes
    fired = False

    def publish(path, data):
        nonlocal fired
        result = atomic(path, data)
        if cut == "backup_published" and path.name == qt.SLOTS + ".restore":
            fired = True
            raise Crash("own checkpoint backup durable, marker not yet published")
        return result

    def remove(path, *args, **kwargs):
        nonlocal fired
        existed = path.exists()
        result = unlink(path, *args, **kwargs)
        if cut != "backup_published" and existed and path.name == qt.SLOTS + ".restore.state":
            fired = True
            raise Crash("own checkpoint marker removed, backup not yet consumed")
        return result

    def primary_write(path, data):
        if cut == "restore_marker_removed" and path == slot:
            write(path, b'{"used":')
            raise OSError("checkpoint primary write interrupted; exercise real rollback")
        return write(path, data)

    with monkeypatch.context() as fault:
        fault.setattr(qt, "_atomic_slot_file", publish)
        fault.setattr(Path, "unlink", remove)
        fault.setattr(Path, "write_bytes", primary_write)
        with pytest.raises(Crash):
            qt.checkpoint(sink[0], tmp_path, H)
    assert fired
    assert [qt.used(tmp_path) for _ in range(3)] == [count] * 3
    if cut != "finish_marker_removed":
        assert slot.read_bytes() == prior, "own failed publication lost exact prior bytes"
        retried = qt.checkpoint(sink[0], tmp_path, H)
        assert retried == "changed", f"own recovery stuck forever: checkpoint={retried!r}; files={sorted(evidence(slot))}"
    calls = len(respondent.calls)
    result = send(sink[0], tmp_path)
    assert result.status == "sent", f"own cleanup cut blocked next send: {result}; files={sorted(evidence(slot))}"
    assert len(respondent.calls) == calls + 1


@pytest.mark.parametrize("owner", [{"request_id": "f" * 64}, "unknown"], ids=["partial", "wrong_type"])
def test_checkpoint_refuses_unknown_state_owner_without_replacing_ledger(tmp_path, sink, owner):
    """Different path from review 3's dispatch case: checkpoint -> ledger-only _prepare_slots."""
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    qt._mark_slots(slot, {"generation": 1, "mid_write": False, "owner": owner})
    before = evidence(slot)
    result = qt.checkpoint(sink[0], tmp_path, H)
    assert result == REFUSED and evidence(slot) == before and not sink[1], (
        f"unknown owner accepted by checkpoint: result={result!r}; "
        f"changed={sorted(k for k, v in evidence(slot).items() if before.get(k) != v)}; "
        f"events={[r.kind for r in sink[1]]}")
