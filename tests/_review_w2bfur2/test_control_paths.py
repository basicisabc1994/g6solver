"""Positive and negative controls for the compensating-event ruling and cap/withdrawal branches."""
from pathlib import Path
import json

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt, session_frame
from g6.harness.workflow import typed_schema
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu import question_files  # LEAD NOTE 2026-12-10 (w2b fu4 r3, notes 1-2).
from tests.harness.test_stop_ask_fu import next_sidecar, slot_state, start_owners, unsent_sidecar  # LEAD NOTE 2026-12-10 (sidecar ruling)
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.mark.parametrize("failure", ["missing", "raise"])
def test_failed_ask_cancellation_is_real_earlier_and_unsent(tmp_path, sink, monkeypatch, failure):
    boundary, rows = sink
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    slot = tmp_path / qt.SLOTS
    previous = b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64 + b'", "pre": "' + b"8" * 64 + b'"} }\n'
    slot.write_bytes(previous)
    original = boundary.write

    def fail_ask(kind, data, **kwargs):
        if kind == "control_decision" and data["action"] == "ask":
            if failure == "raise":
                raise OSError(28, "injected ask-append failure")
            return WriteResult("missing", missing=("append_failed",))
        return original(kind, data, **kwargs)

    monkeypatch.setattr(boundary, "write", fail_ask)
    # LEAD NOTE 2026-12-10 (w2b fu4 r3, notes 1-2: a pre-spend failure is unknown, nothing spent): the ask append
    # fails, so no decision is confirmed: STOP/question_recovery_unknown (was CONTINUE), nothing spent.
    ledger, repairs = question_files(tmp_path), loop._load(tmp_path).get("check_repairs", 0)
    owners, before = start_owners(monkeypatch), slot_state(tmp_path)  # LEAD NOTE 2026-12-10 (sidecar ruling)
    step = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert step.action == loop.STOP and step.code == control.RECOVERY_UNKNOWN
    assert control._load(tmp_path).get("used", 0) == 0
    assert loop._load(tmp_path).get("check_repairs", 0) == repairs and question_files(tmp_path) == ledger
    assert not [r for r in rows if r.kind == "control_decision"]
    assert not respondent.calls and slot.read_bytes() == previous
    assert "ask" not in [r.data["action"] for r in rows if r.kind == "control_decision"]
    sent = [(i, r) for i, r in enumerate(rows) if r.kind == "question_dispatched"]
    cancelled = [(i, r) for i, r in enumerate(rows) if r.kind == "question_dispatch_cancelled"]
    assert len(sent) == len(cancelled) == 1
    (si, s), (ci, c) = sent[0], cancelled[0]
    assert si < ci and s.data["status"] == "sent"
    assert c.data == {"dispatch_event": s.event_id, "reason": "decision_unrecorded"}
    assert typed_schema.validate(c.kind, dict(c.data, w_version=1, session_id="b" * 64, seq=ci, phase="repair")) == ()
    assert not [r for r in rows if r.kind == "question_received"]
    # LEAD NOTE 2026-12-10 (w2b fu4 r3, notes 1-2): not sticky: the next Stop, fault removed, sends the ask.
    monkeypatch.setattr(boundary, "write", original)
    faulted = unsent_sidecar(tmp_path, owners, before)  # LEAD NOTE 2026-12-10 (w2b fu4 r3, sidecar ruling)
    again = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    next_sidecar(tmp_path, owners, faulted)  # LEAD NOTE 2026-12-10 (w2b fu4 r3, sidecar ruling)
    assert again.action == loop.CONTINUE and again.code not in (control.RECOVERY_UNKNOWN, control.RECOVERY_REFUSED)
    assert len(respondent.calls) == 1
    assert [r.data["action"] for r in rows if r.kind == "control_decision"] == ["ask"]


@pytest.mark.parametrize("failure", ["missing", "raise"])
def test_failed_dispatch_is_defer_without_any_cancellation(tmp_path, sink, monkeypatch, failure):
    boundary, rows = sink
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    original = session_frame.write

    def fail_dispatch(boundary, kind, data, **kwargs):
        if kind == "question_dispatched":
            if failure == "raise":
                raise OSError(28, "injected dispatch-append failure")
            return WriteResult("missing", missing=("append_failed",))
        return original(boundary, kind, data, **kwargs)

    monkeypatch.setattr(session_frame, "write", fail_dispatch)
    if failure == "raise":
        # LEAD NOTE 2026-12-10 (w2b fu4 r3, notes 1-2: a pre-spend failure is unknown, nothing spent): the raised
        # dispatch append precedes any decision: STOP/question_recovery_unknown (was CONTINUE with a spent defer),
        # nothing spent, ledger bytes identical, no decision and no cancellation; the next Stop sends the ask.
        ledger, repairs = question_files(tmp_path), loop._load(tmp_path).get("check_repairs", 0)
        owners, before = start_owners(monkeypatch), slot_state(tmp_path)  # LEAD NOTE 2026-12-10 (sidecar ruling)
        step = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
        assert step.action == loop.STOP and step.code == control.RECOVERY_UNKNOWN
        assert control._load(tmp_path).get("used", 0) == 0
        assert loop._load(tmp_path).get("check_repairs", 0) == repairs and question_files(tmp_path) == ledger
        assert not respondent.calls and qt.used(tmp_path) == 0
        assert rows == []
        monkeypatch.setattr(session_frame, "write", original)
        faulted = unsent_sidecar(tmp_path, owners, before)  # LEAD NOTE 2026-12-10 (w2b fu4 r3, sidecar ruling)
        again = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
        next_sidecar(tmp_path, owners, faulted)  # LEAD NOTE 2026-12-10 (w2b fu4 r3, sidecar ruling)
        assert again.action == loop.CONTINUE and again.code not in (control.RECOVERY_UNKNOWN,
                                                                     control.RECOVERY_REFUSED)
        assert len(respondent.calls) == 1
        assert [r.data["action"] for r in rows if r.kind == "control_decision"] == ["ask"]
        assert not [r for r in rows if r.kind == "question_dispatch_cancelled"]
        return
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).action == loop.CONTINUE
    assert not respondent.calls and qt.used(tmp_path) == 0
    assert [(r.kind, r.data["action"]) for r in rows] == [("control_decision", "defer")]


@pytest.mark.parametrize("failure", ["none", "missing", "raise"])
def test_cap_defers_without_spending_or_cancelling(tmp_path, sink, monkeypatch, failure):
    boundary, rows = sink
    respondent = Respondent(*(qt.Reply("not_stated") for _ in range(4)))
    qt.mount(respondent)
    owners = start_owners(monkeypatch)  # LEAD NOTE 2026-12-10 (sidecar ruling): the three real sends' owners.
    for _ in range(3):
        assert qt.dispatch(boundary, tmp_path, "q", candidate_event="a" * 64,
                           pre_checkpoint_sha256="b" * 64).status == "sent"
    previous = (tmp_path / qt.SLOTS).read_bytes()
    pending_stop(tmp_path, boundary, monkeypatch)
    original = session_frame.write

    def fail_cap(boundary, kind, data, **kwargs):
        if kind == "question_dispatched" and data["status"] == "cap_refused":
            if failure == "raise":
                raise OSError(28, "injected cap-append failure")
            if failure == "missing":
                return WriteResult("missing", missing=("append_failed",))
        return original(boundary, kind, data, **kwargs)

    monkeypatch.setattr(session_frame, "write", fail_cap)
    if failure == "raise":
        # LEAD NOTE 2026-12-10 (w2b fu4 r3, notes 1-2: a pre-spend failure is unknown, nothing spent): the raised
        # cap_refused append precedes any decision: STOP/question_recovery_unknown (was CONTINUE with a spent
        # defer), nothing spent, ledger bytes identical, no decision; the next Stop (fault removed) defers at cap.
        ledger, repairs = question_files(tmp_path), loop._load(tmp_path).get("check_repairs", 0)
        earlier = slot_state(tmp_path)  # LEAD NOTE 2026-12-10 (sidecar ruling): the third real send's record.
        step = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
        assert step.action == loop.STOP and step.code == control.RECOVERY_UNKNOWN
        assert control._load(tmp_path).get("used", 0) == 0
        assert loop._load(tmp_path).get("check_repairs", 0) == repairs and question_files(tmp_path) == ledger
        assert len(respondent.calls) == 3 and (tmp_path / qt.SLOTS).read_bytes() == previous
        assert not [r for r in rows if r.kind == "control_decision"]
        assert not [r for r in rows if r.kind == "question_dispatch_cancelled"]
        monkeypatch.setattr(session_frame, "write", original)
        # LEAD NOTE 2026-12-10 (w2b fu4 r3, sidecar ruling): the cap-refused Stop dispatches nothing, so it writes
        # no start intent and no .state: exactly one .state, still the third real send's (its owner, generation 3,
        # started: the truth of the earlier sends), unchanged by the faulted Stop and by the deferring next Stop.
        held = slot_state(tmp_path)
        assert held == earlier and len(owners) == 3 and held["owner"] == owners[-1], (held, owners)
        assert held["start_outcome"] == "started" and held["generation"] == 3, held
        again = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
        assert slot_state(tmp_path) == earlier and len(owners) == 3  # LEAD NOTE 2026-12-10 (sidecar ruling)
        assert again.action == loop.CONTINUE and again.code not in (control.RECOVERY_UNKNOWN,
                                                                     control.RECOVERY_REFUSED)
        assert len(respondent.calls) == 3 and (tmp_path / qt.SLOTS).read_bytes() == previous
        assert [r.data["action"] for r in rows if r.kind == "control_decision"] == ["defer"]
        return
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).action == loop.CONTINUE
    assert len(respondent.calls) == 3 and (tmp_path / qt.SLOTS).read_bytes() == previous
    assert [r.data["action"] for r in rows if r.kind == "control_decision"] == ["defer"]
    assert not [r for r in rows if r.kind == "question_dispatch_cancelled"]


@pytest.mark.parametrize("when", ["before-stop", "checkpoint"])
def test_withdrawal_defers_without_creating_a_dispatch(tmp_path, sink, monkeypatch, when):
    boundary, rows = sink
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch, withdraw_at=when)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).action == loop.CONTINUE
    assert not respondent.calls and qt.used(tmp_path) == 0
    assert [(r.kind, r.data["action"]) for r in rows] == [("control_decision", "defer")]


def test_partial_fallback_keeps_full_recovery_until_next_open(tmp_path, sink, monkeypatch):
    slot = tmp_path / qt.SLOTS
    restore = slot.with_name(slot.name + ".restore")
    previous = b'{"used": 1, "pending": {"retained": "exact prior bytes"}}\n'
    # LEAD NOTE 2026-12-09 (w2b fu2 r3, ruling 3): the original unowned fixture (primary used=2 only)
    # is refused without creating or replacing any file.
    unowned = tmp_path / "unowned"
    unowned.mkdir()
    (unowned / qt.SLOTS).write_bytes(b'{"used": 2}')

    def files():
        return {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns) for p in unowned.iterdir()}

    before = files()
    with pytest.raises(OSError, match="^question_recovery_refused$"):
        qt._restore_slots(unowned / qt.SLOTS, previous)
    assert files() == before
    # LEAD NOTE 2026-12-09 (w2b fu2 r3, ruling 3): seed authentic owner evidence through the real
    # write path before writing used=2 and arming the existing fallback cuts.
    slot.write_bytes(previous)
    qt._prepare_slots(slot, previous)
    slot.write_bytes(b'{"used": 2}')
    original_open, original_replace = Path.open, Path.replace
    temporary = slot.with_name(slot.name + ".tmp")

    def fail_replace(path, target):
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the envelope cannot replace the primary; fault the
        # primary's fsynced restoration replace (question_slots.json.tmp -> question_slots.json) of used=1.
        if path == temporary and Path(target) == slot and json.loads(path.read_bytes())["used"] == 1:
            raise OSError(5, "injected replace failure")
        return original_replace(path, target)

    class PartialStream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return self.stream.__exit__(*exc)

        def write(self, data):
            if json.loads(data)["used"] == 1:
                return self.stream.write(bytes(data)[:3])
            return self.stream.write(data)

        def __getattr__(self, name):
            return getattr(self.stream, name)

    def partial_fallback(path, mode="r", *args, **kwargs):
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the direct-fallback partial write is gone; restoring
        # used=1 is now a short write on the primary's restoration temporary stream.
        stream = original_open(path, mode, *args, **kwargs)
        return PartialStream(stream) if path == temporary and "w" in mode else stream

    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling A): the backup is an owned envelope; return its decoded payload
    # after checking its owner and ledger identity match this ledger's own marker (prepared without an intent).
    def own_backup():
        envelope = json.loads(restore.read_bytes())
        own = json.loads(slot.with_name(slot.name + ".restore.state").read_bytes())
        assert (envelope["owner"], envelope["ledger_id"]) == (own["owner"], own["ledger_id"])
        return bytes.fromhex(envelope["payload"])

    with monkeypatch.context() as faults:
        faults.setattr(Path, "replace", fail_replace)
        faults.setattr(Path, "open", partial_fallback)  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C).
        with pytest.raises(OSError):
            qt._restore_slots(slot, previous)
        assert own_backup() == previous  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling A).
        assert qt.used(tmp_path) == qt.MAX_QUESTIONS
        assert own_backup() == previous  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling A).
    assert qt.used(tmp_path) == 1
    assert slot.read_bytes() == previous and not restore.exists()
