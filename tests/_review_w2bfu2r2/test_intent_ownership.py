"""Replay real startup evidence against archived production; no fabricated intent fields."""
import json
import threading

import pytest

from g6.harness import question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
OLD = (b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64
       + b'", "pre": "' + b"8" * 64 + b'"}, "extra": [7] }\n')


def send(boundary, folder, **kwargs):
    return qt.dispatch(boundary, folder, "inert question", candidate_event=H,
                       pre_checkpoint_sha256=H, **kwargs)


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.fixture
def real_boundary(tmp_path, monkeypatch):
    from g6.harness.workflow import record
    from g6.harness.workflow_boundary import EventBoundary

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    held = record.ProjectRecord("b" * 64)
    run = held.start_run("c" * 64, "tool_calls", "review-intent-ownership", baseline_sha256=H)
    boundary = EventBoundary(held, "c" * 64, run, "d" * 64, "repair")
    return boundary, held


def capture_start(monkeypatch, boundary, folder):
    """Copy the real evidence just before worker.start, then let startup complete."""
    original = threading.Thread.start
    captured = {}

    def start(worker):
        for suffix in (".intent", ".restore", ".restore.state"):
            path = folder / (qt.SLOTS + suffix)
            if path.exists():
                captured[suffix] = path.read_bytes()
        return original(worker)

    with monkeypatch.context() as observation:
        observation.setattr(threading.Thread, "start", start)
        assert send(boundary, folder).status == "sent"
    assert ".restore" in captured
    return captured


def replay(folder, captured):
    for suffix, data in captured.items():
        (folder / (qt.SLOTS + suffix)).write_bytes(data)


def test_replayed_starting_intent_cannot_refund_its_confirmed_worker(tmp_path, real_boundary, monkeypatch):
    """A delayed copy of this request's pre-confirmation intent must not undo confirmation."""
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    boundary, held = real_boundary
    captured = capture_start(monkeypatch, boundary, tmp_path)
    completed = slot.read_bytes()
    assert len(respondent.calls) == 1 and qt.used(tmp_path) == 2
    assert len([r for r in held.events(task=boundary.task) if r.kind == "question_received"]) == 1
    replay(tmp_path, captured)
    observed = [qt.used(tmp_path) for _ in range(3)]
    rows = held.events(task=boundary.task)
    corrections = [r for r in rows if r.kind == "question_dispatch_cancelled"]
    assert observed == [2, 2, 2], (
        f"replayed pre-confirmation intent refunded a real send: {observed}; "
        f"ledger={slot.read_bytes()!r}; cancellations={len(corrections)}")
    assert slot.read_bytes() == completed
    assert not [r for r in held.events(task=boundary.task) if r.kind == "question_dispatch_cancelled"]


@pytest.mark.parametrize("terminal", [False, True], ids=["starting", "cancelled"])
def test_foreign_intent_cannot_replace_completed_ledger(tmp_path, real_boundary, monkeypatch, terminal):
    """Equal generation numbers in two independent ledgers do not establish ownership."""
    if terminal and not hasattr(qt, "_clean_start"):
        pytest.skip("revision predates terminal intents; starting and legacy cases compare both revisions")
    donor = tmp_path / "donor"
    recipient = tmp_path / "recipient"
    donor.mkdir()
    recipient.mkdir()
    (donor / qt.SLOTS).write_bytes(OLD)
    own = OLD.replace(b'"extra": [7]', b'"extra": [42]').replace(b"9" * 64, b"6" * 64)
    slot = recipient / qt.SLOTS
    slot.write_bytes(own)
    respondent = Respondent(qt.Reply("not_stated"), qt.Reply("not_stated"))
    qt.mount(respondent)
    boundary, held = real_boundary
    from g6.harness.workflow_boundary import EventBoundary
    recipient_run = held.start_run("e" * 64, "tool_calls", "other-session", baseline_sha256=H)
    recipient_boundary = EventBoundary(held, "e" * 64, recipient_run, "f" * 64, "repair")
    if terminal:
        captured = {}
        original = qt._clean_start

        def clean(path, intent):
            if path.parent == donor:
                for suffix in (".intent", ".restore", ".restore.state"):
                    evidence = path.with_name(path.name + suffix)
                    if evidence.exists():
                        captured[suffix] = evidence.read_bytes()
            return original(path, intent)

        with monkeypatch.context() as observation:
            observation.setattr(qt, "_clean_start", clean)
            # An ordinary decision failure creates an authentic terminal cancellation.
            assert send(boundary, donor, _before_dispatch=lambda proceed: False).status == "unavailable"
        assert json.loads(captured[".intent"])["step"] == "cancelled"
    else:
        captured = capture_start(monkeypatch, boundary, donor)
    assert send(recipient_boundary, recipient).status == "sent"
    completed = slot.read_bytes()
    assert qt.used(recipient) == 2
    replay(recipient, captured)
    observed = [qt.used(recipient) for _ in range(3)]
    assert observed == [2, 2, 2], (
        f"another ledger's intent refunded this ledger: {observed}; ledger={slot.read_bytes()!r}")
    assert slot.read_bytes() == completed, "foreign backup replaced our pending answer or other fields"


@pytest.mark.xfail(strict=True, reason="w2b reviewer limit; 0.5.0 known limit")
def test_status_read_during_decision_does_not_recover_live_start(tmp_path, sink):
    """The callback already runs under an RLock; reading public status must not cancel it."""
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    observations = []

    def decide(proceed):
        observations.append((proceed, qt.used(tmp_path)))
        return True

    assert send(sink[0], tmp_path, _before_dispatch=decide).status == "sent"
    assert len(respondent.calls) == 1
    assert qt.used(tmp_path) == 2, f"status read rolled back a live reservation: {observations}"
    assert not [r for r in sink[1] if r.kind == "question_dispatch_cancelled"]
