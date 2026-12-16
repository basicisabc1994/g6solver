"""Fault-injected persistence through the real Stop/advance and dispatch paths."""
from pathlib import Path
from types import SimpleNamespace
import hashlib
import json

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt, session_frame
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_stop_ask import ADMITTED, Respondent
from tests.harness.test_stop_ask_repair1 import candidate
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask_fu import question_files  # LEAD NOTE 2026-12-10 (w2b fu4 r3, notes 1-2).
from tests.harness.test_stop_ask_fu import next_sidecar, slot_state, start_owners, unsent_sidecar  # LEAD NOTE 2026-12-10 (sidecar ruling)


@pytest.fixture
def stop(tmp_path, monkeypatch):
    rows = []

    class Boundary:
        session_id = "b" * 64
        task = "c" * 64
        run = "1" * 32
        # LEAD NOTE (w2b fu4 r1, 2026-12-10): the observer double lacked `record`, so recovery of an
        # unacknowledged publication raised AttributeError (a test-double gap, not product behaviour). A
        # minimal real-shaped events store: recovery looks up its preallocated dispatch event by id and kind.
        record = SimpleNamespace(project="p" * 64, events=lambda task=None: list(rows))

        def write(self, kind, data, **kwargs):
            from g6.harness.workflow.record import event_id
            occurrence = kwargs.get("occurrence_id", hashlib.sha256(str(len(rows)).encode()).hexdigest())
            ident = event_id(self.run, kind, occurrence)
            rows.append(SimpleNamespace(kind=kind, data=dict(data), event_id=ident))
            return WriteResult("written", ident)

    boundary = Boundary()
    monkeypatch.setattr(session_frame, "write", lambda boundary, kind, data, **kw: boundary.write(kind, data, **kw))
    monkeypatch.setattr(control, "_frame", lambda: SimpleNamespace(boundary=boundary))
    monkeypatch.setattr(loop, "settle", lambda: None)
    monkeypatch.setattr(loop, "_patch_now", lambda *args: "a" * 64)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)

    def advance(*args):
        chosen = candidate()
        decided = control.decide({"outside_scope": True, "contradiction": True}, None, "defect_detected",
                                 admitted=ADMITTED, continuable=True, candidates=[chosen])
        assert decided["action"] == "ask"
        control._STOP.get()[2].update(review_event="d" * 64, boundary=boundary, candidates=[chosen],
                                    review={"root": tmp_path, "base": "HEAD"})
        control._save(tmp_path, {"action": "ask", "calibrated": True, "used": 0, "pending": True,
                                "review_event": "d" * 64, "decided": decided, "artifact": "e" * 64,
                                "links": {"competence_event": "f" * 64}})
        return loop.Step(loop.STOP, "report")

    monkeypatch.setattr(loop, "_advance", advance)
    yield SimpleNamespace(folder=tmp_path, rows=rows, respondent=respondent, boundary=boundary,
                          advance=lambda: loop.advance(tmp_path, TASK, "HEAD", tmp_path))
    qt.mount(None)


def test_failed_decision_append_leaves_no_sent_event(stop, monkeypatch):
    """The reserved ask cannot be appended although the preceding dispatch write succeeds."""
    original = stop.boundary.write

    def fail_decision(kind, data, **kwargs):
        if kind == "control_decision":
            return WriteResult("missing", missing=("append_failed",))
        return original(kind, data, **kwargs)

    monkeypatch.setattr(stop.boundary, "write", fail_decision)
    # LEAD NOTE 2026-12-10 (w2b fu4 r3, notes 1-2: a pre-spend failure is unknown, nothing spent): the decision
    # append fails, so no decision is confirmed: STOP/question_recovery_unknown (was CONTINUE), nothing spent,
    # ledger bytes identical, no control_decision; the next Stop (fault removed) sends the ask.
    ledger, repairs = question_files(stop.folder), loop._load(stop.folder).get("check_repairs", 0)
    owners, before = start_owners(monkeypatch), slot_state(stop.folder)  # LEAD NOTE 2026-12-10 (sidecar ruling)
    step = stop.advance()
    assert step.action == loop.STOP and step.code == control.RECOVERY_UNKNOWN
    assert control._load(stop.folder).get("used", 0) == 0
    assert loop._load(stop.folder).get("check_repairs", 0) == repairs and question_files(stop.folder) == ledger
    assert not [r for r in stop.rows if r.kind == "control_decision"]
    assert not stop.respondent.calls
    assert qt.used(stop.folder) == 0
    # LEAD NOTE 2026-12-09 (w2b fu r1, ruling 1): ruling (1) allows a compensating record. No recorded ask, no
    # uncancelled sent dispatch; each question_dispatch_cancelled names its real earlier question_dispatched event
    # with reason decision_unrecorded; no question_received is fabricated.
    assert "ask" not in [r.data["action"] for r in stop.rows if r.kind == "control_decision"]
    sent = {r.event_id: r.data for r in stop.rows if r.kind == "question_dispatched" and r.data["status"] == "sent"}
    cancels = [r.data for r in stop.rows if r.kind == "question_dispatch_cancelled"]
    assert all(c["dispatch_event"] in sent and c["reason"] == "decision_unrecorded" for c in cancels), cancels
    uncancelled = [d for e, d in sent.items() if e not in {c["dispatch_event"] for c in cancels}]
    assert uncancelled == [], f"durable sent event without a send or recorded ask: {uncancelled}"
    assert not [r for r in stop.rows if r.kind == "question_received"]
    # LEAD NOTE 2026-12-10 (w2b fu4 r3, notes 1-2): not sticky: the next Stop, fault removed, sends the ask.
    monkeypatch.setattr(stop.boundary, "write", original)
    faulted = unsent_sidecar(stop.folder, owners, before)  # LEAD NOTE 2026-12-10 (w2b fu4 r3, sidecar ruling)
    again = stop.advance()
    next_sidecar(stop.folder, owners, faulted)  # LEAD NOTE 2026-12-10 (w2b fu4 r3, sidecar ruling)
    assert again.action == loop.CONTINUE and again.code not in (control.RECOVERY_UNKNOWN, control.RECOVERY_REFUSED)
    assert len(stop.respondent.calls) == 1
    assert [r.data["action"] for r in stop.rows if r.kind == "control_decision"] == ["ask"]


def test_slot_restore_failure_does_not_spend_unsent_slot(stop, monkeypatch):
    """Dispatch persistence and atomic replacement of the old ledger both fail."""
    slot = stop.folder / qt.SLOTS
    previous = json.dumps({"used": 1, "pending": {"answer_event": "9" * 64, "pre": "8" * 64}}).encode()
    slot.write_bytes(previous)
    original_event = session_frame.write
    original_replace = Path.replace

    def no_dispatch(boundary, kind, data, **kwargs):
        if kind == "question_dispatched":
            return WriteResult("missing", missing=("append_failed",))
        return original_event(boundary, kind, data, **kwargs)

    def no_restore(path, target):
        # LEAD NOTE (w2b fu4 r1, 2026-12-10): since fu3 r1 ruling C the `.restore` envelope never replaces the
        # primary, so the old seam never fired. Retarget it to the primary's fsynced restoration
        # (question_slots.json.tmp -> question_slots.json), armed only while that temporary holds the prior bytes.
        if path == slot.with_name(slot.name + ".tmp") and Path(target) == slot and path.read_bytes() == previous:
            fired.append(path)
            raise OSError(5, "injected restore replacement failure")
        return original_replace(path, target)

    fired = []
    monkeypatch.setattr(session_frame, "write", no_dispatch)
    monkeypatch.setattr(Path, "replace", no_restore)
    # LEAD NOTE (w2b fu4 r1, 2026-12-10): a transient restoration failure (primary and its fallback) is retryable
    # uncertainty: STOP/question_recovery_unknown, nothing spent, no decision or send, durable retry count advanced.
    first = stop.advance()
    assert first.action == loop.STOP and first.code == "question_recovery_unknown"
    assert len(fired) == 2
    held = control._load(stop.folder)
    assert held["status"] == "question_recovery_unknown" and held.get("recovery_failures", 0) == 0  # LEAD NOTE (w2b fu5 Q5): T15
    assert held.get("used", 0) == 0 and loop._load(stop.folder).get("check_repairs", 0) == 0
    assert not [r for r in stop.rows if r.kind == "control_decision"] and not stop.respondent.calls
    envelope = slot.with_name(slot.name + ".restore")
    assert bytes.fromhex(json.loads(envelope.read_bytes())["payload"]) == previous
    # LEAD NOTE (w2b fu4 r1, 2026-12-10): the NEXT Stop, with the restoration fault removed (the dispatch append
    # still fails), retries, restores the exact bytes and then reaches the original outcome below.
    monkeypatch.setattr(Path, "replace", original_replace)
    step = stop.advance()
    assert control._load(stop.folder).get("recovery_failures", 0) == 0
    assert not envelope.exists() and not slot.with_name(slot.name + ".intent").exists()
    assert step.action == loop.CONTINUE
    assert not stop.respondent.calls
    assert [r.data["action"] for r in stop.rows if r.kind == "control_decision"] == ["defer"]
    assert slot.read_bytes() == previous, f"unsent reservation overwrote prior ledger: {slot.read_bytes()!r}"


def test_question_cap_records_defer_instead_of_unsent_ask(stop):
    # Reach the cap through public dispatch rather than planting an impossible Stop state.
    for _ in range(qt.MAX_QUESTIONS):
        dispatched = qt.dispatch(stop.boundary, stop.folder, "prior question", candidate_event="7" * 64,
                                 pre_checkpoint_sha256="a" * 64)
        assert dispatched.status == "sent"
    calls_before = len(stop.respondent.calls)
    step = stop.advance()
    assert step.action == loop.CONTINUE
    assert len(stop.respondent.calls) == calls_before
    assert qt.used(stop.folder) == qt.MAX_QUESTIONS
    actions = [r.data["action"] for r in stop.rows if r.kind == "control_decision"]
    assert actions == ["defer"], f"cap-refused Stop recorded an ask without sending: {actions}"


@pytest.mark.parametrize("when", ["after-review", "checkpoint"])
def test_withdrawal_defers_without_slot_or_dispatch(stop, monkeypatch, when):
    original = loop._advance

    def advance(*args):
        result = original(*args)
        if when == "after-review":
            qt.mount(None)
        return result

    monkeypatch.setattr(loop, "_advance", advance)
    if when == "checkpoint":
        def checkpoint(*args):
            qt.mount(None)
            return "a" * 64
        monkeypatch.setattr(loop, "_patch_now", checkpoint)
    assert stop.advance().action == loop.CONTINUE
    assert not stop.respondent.calls and qt.used(stop.folder) == 0
    assert [r.data["action"] for r in stop.rows if r.kind == "control_decision"] == ["defer"]
    assert not [r for r in stop.rows if r.kind == "question_dispatched"]


@pytest.mark.parametrize("failure", ["slot-partial", "dispatch-missing", "dispatch-raise"])
def test_normal_write_failure_restores_ledger(stop, monkeypatch, failure):
    slot = stop.folder / qt.SLOTS
    previous = b'{"used": 1, "retained": "prior ledger"}'
    slot.write_bytes(previous)
    original_bytes, original_event = Path.write_bytes, session_frame.write

    def write(path, data):
        if path == slot and failure == "slot-partial":
            original_bytes(path, data[:4])
            raise OSError(28, "injected partial write")
        return original_bytes(path, data)

    def event(boundary, kind, data, **kwargs):
        if kind == "question_dispatched" and failure.startswith("dispatch"):
            if failure == "dispatch-raise":
                raise OSError(28, "injected append failure")
            return WriteResult("missing", missing=("append_failed",))
        return original_event(boundary, kind, data, **kwargs)

    monkeypatch.setattr(Path, "write_bytes", write)
    monkeypatch.setattr(session_frame, "write", event)
    if failure != "dispatch-missing":
        # LEAD NOTE 2026-12-10 (w2b fu4 r3, notes 1-2: a pre-spend failure is unknown, nothing spent): the partial
        # slot write / raised dispatch append precedes any decision: STOP/question_recovery_unknown (was CONTINUE
        # with a spent defer), nothing spent, ledger bytes identical, no decision; the next Stop sends the ask.
        ledger, repairs = question_files(stop.folder), loop._load(stop.folder).get("check_repairs", 0)
        owners, before = start_owners(monkeypatch), slot_state(stop.folder)  # LEAD NOTE 2026-12-10 (sidecar ruling)
        step = stop.advance()
        assert step.action == loop.STOP and step.code == control.RECOVERY_UNKNOWN
        assert control._load(stop.folder).get("used", 0) == 0
        assert loop._load(stop.folder).get("check_repairs", 0) == repairs and question_files(stop.folder) == ledger
        assert not stop.respondent.calls and slot.read_bytes() == previous
        assert not [r for r in stop.rows if r.kind == "control_decision"]
        monkeypatch.setattr(Path, "write_bytes", original_bytes)
        monkeypatch.setattr(session_frame, "write", original_event)
        faulted = unsent_sidecar(stop.folder, owners, before)  # LEAD NOTE 2026-12-10 (w2b fu4 r3, sidecar ruling)
        again = stop.advance()
        next_sidecar(stop.folder, owners, faulted)  # LEAD NOTE 2026-12-10 (w2b fu4 r3, sidecar ruling)
        assert again.action == loop.CONTINUE and again.code not in (control.RECOVERY_UNKNOWN,
                                                                     control.RECOVERY_REFUSED)
        assert len(stop.respondent.calls) == 1
        assert [r.data["action"] for r in stop.rows if r.kind == "control_decision"] == ["ask"]
        return
    assert stop.advance().action == loop.CONTINUE
    assert not stop.respondent.calls
    assert slot.read_bytes() == previous
    assert [r.data["action"] for r in stop.rows if r.kind == "control_decision"] == ["defer"]
