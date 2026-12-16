# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""One owed carrier, admitted receipt replay, and durable consumption fences.

Removing promotion, the delivered fence, atomic primary publication or the
checkpoint occurrence id breaks the corresponding user-visible assertion.
Faults select actual disk I/O/publication boundaries, never fabricate reads.
"""
import importlib
import json
import sys
from pathlib import Path

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink, real_sink  # noqa: F401
from tests.harness.test_stop_ask_fu4_repair1 import ordinary
from tests.harness.test_stop_ask_fu5_repair2 import run, unknown
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


def read(folder, suffix=""):
    return json.loads((folder / (qt.SLOTS + suffix)).read_bytes())


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "inert", candidate_event=H, pre_checkpoint_sha256=H)


def broken_owe(folder, boundary, monkeypatch, *, both=False):
    pending_stop(folder, boundary, monkeypatch)
    qt.mount(Respondent(qt.Reply("answered", b"intended fixture")))
    atomic = qt._atomic_slot_file
    failed = set()

    def fail(path, data):
        kind = path.name.rsplit(".", 1)[-1]
        if kind in (("intent", "state") if both else ("state",)) and b"owed_answer" in data:
            failed.add(kind)
            raise OSError("owed publication unavailable")
        return atomic(path, data)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_atomic_slot_file", fail)
        first = run(folder)
    assert failed == ({"intent", "state"} if both else {"state"})
    assert (first.action, first.code) == (loop.CONTINUE, "")
    ordinary(folder, monkeypatch)


def test_unreadable_new_intent_cannot_resurrect_consumed_answer(tmp_path, real_sink, monkeypatch):
    boundary, events = real_sink
    qt.mount(Respondent(qt.Reply("answered", b"first"), qt.Reply("answered", b"second")))
    first = send(boundary, tmp_path)
    assert qt.checkpoint(boundary, tmp_path, "b" * 64) == "changed"
    original = Path.read_bytes
    failed = []

    def unread(path):
        # Only the inventory read, after the writer has verified its publication.
        if (path.name == qt.SLOTS + ".intent" and path.exists() and not failed
                and sys._getframe(2).f_code.co_name == "owned_by"):
            failed.append(True)
            raise OSError("new intent read unavailable")
        return original(path)

    with monkeypatch.context() as cut:
        cut.setattr(Path, "read_bytes", unread)
        try:
            send(boundary, tmp_path)
        except OSError:
            pass
    assert failed
    assert "owed_answer" not in read(tmp_path, ".state")
    qt.merge_owed_answer(tmp_path)
    qt.checkpoint(boundary, tmp_path, "c" * 64)
    assert [e.data["answer_event"] for e in events() if e.kind == "answer_checkpoint"] == [first.answer_event]


def test_unreadable_intent_writes_nothing(tmp_path, real_sink, monkeypatch):
    boundary, _ = real_sink
    broken_owe(tmp_path, boundary, monkeypatch)
    before = {p: p.read_bytes() for p in tmp_path.glob(qt.SLOTS + "*") if p.is_file()}
    original = Path.read_bytes

    def unread(path):
        if path.name == qt.SLOTS + ".intent":
            raise OSError("intent read unavailable")
        return original(path)

    with monkeypatch.context() as cut:
        cut.setattr(Path, "read_bytes", unread)
        with pytest.raises(qt.RecoveryUnknown):
            qt.owned_by("inventory", tmp_path / qt.SLOTS, None)
    assert {p: p.read_bytes() for p in before} == before
    assert run(tmp_path).code == ""
    assert read(tmp_path)["pending"]["answer_event"]


@pytest.mark.parametrize("still_failing", [False, True])
def test_refused_promotes_intent_debt_before_operator_step(tmp_path, attributed_sink, monkeypatch, still_failing):
    boundary, rows = attributed_sink
    broken_owe(tmp_path, boundary, monkeypatch)
    received = next(e for e in rows if e.kind == "question_received")
    state = control._load(tmp_path)
    state["status"] = control.RECOVERY_REFUSED
    assert control._save(tmp_path, state)
    before = (tmp_path / control.STATE).read_bytes()
    intent_before = (tmp_path / (qt.SLOTS + ".intent")).read_bytes()
    atomic = qt._atomic_slot_file

    def fail(path, data):
        if still_failing and path.name == qt.SLOTS + ".state" and b"owed_answer" in data:
            raise OSError("still unavailable")
        return atomic(path, data)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_atomic_slot_file", fail)
        assert run(tmp_path).code == control.RECOVERY_REFUSED
    assert (tmp_path / control.STATE).read_bytes() == before
    if still_failing:
        assert (tmp_path / (qt.SLOTS + ".intent")).read_bytes() == intent_before
        assert read(tmp_path, ".intent")["owed_answer"]["answer_event"] == received.event_id
    else:
        assert read(tmp_path)["pending"] == {"answer_event": received.event_id, "pre": H}
        assert not read(tmp_path, ".state").get("owed_answer")
        primary = (tmp_path / qt.SLOTS).read_bytes()
        (tmp_path / (qt.SLOTS + ".state")).unlink()
        assert run(tmp_path).code == ""
        assert (tmp_path / qt.SLOTS).read_bytes() == primary


@pytest.mark.parametrize("ledger_transient", [False, True])
def test_double_owed_write_fault_replays_own_receipt(tmp_path, real_sink, monkeypatch, ledger_transient):
    boundary, events = real_sink
    broken_owe(tmp_path, boundary, monkeypatch, both=True)
    received = next(e for e in events() if e.kind == "question_received")
    intent_path = tmp_path / (qt.SLOTS + ".intent")
    before = intent_path.read_bytes()
    if ledger_transient:
        chain = boundary.record.run_chain(boundary.task, boundary.run).path
        original = Path.read_bytes

        def unread(path):
            if path == chain:
                raise OSError("ledger unavailable")
            return original(path)

        with monkeypatch.context() as cut:
            cut.setattr(Path, "read_bytes", unread)
            unknown(run(tmp_path))
            assert control._load(tmp_path).get("recovery_failures", 0) == 0
            assert intent_path.read_bytes() == before
    assert run(tmp_path).code == ""
    assert read(tmp_path)["pending"] == {"answer_event": received.event_id, "pre": H}


def test_refused_merge_failure_keeps_both_debt_copies(tmp_path, attributed_sink, monkeypatch):
    boundary, _ = attributed_sink
    broken_owe(tmp_path, boundary, monkeypatch)
    state = control._load(tmp_path)
    state["status"] = control.RECOVERY_REFUSED
    assert control._save(tmp_path, state)
    control_before = (tmp_path / control.STATE).read_bytes()
    intent_path = tmp_path / (qt.SLOTS + ".intent")
    intent_before = intent_path.read_bytes()
    original = Path.read_bytes

    def unread(path):
        if path.name == qt.SLOTS and sys._getframe(2).f_code.co_name == "_read_slots":
            raise OSError("merge primary read unavailable")
        return original(path)

    with monkeypatch.context() as cut:
        cut.setattr(Path, "read_bytes", unread)
        assert run(tmp_path).code == control.RECOVERY_REFUSED
    assert (tmp_path / control.STATE).read_bytes() == control_before
    assert intent_path.read_bytes() == intent_before
    assert read(tmp_path, ".state")["owed_answer"] == read(tmp_path, ".intent")["owed_answer"]
    assert run(tmp_path).code == control.RECOVERY_REFUSED
    assert read(tmp_path)["pending"]["answer_event"] == json.loads(intent_before)["owed_answer"]["answer_event"]


def test_no_readable_ledger_double_fault_is_never_silent(tmp_path, attributed_sink, monkeypatch):
    boundary, _ = attributed_sink
    broken_owe(tmp_path, boundary, monkeypatch, both=True)
    intent_before = (tmp_path / (qt.SLOTS + ".intent")).read_bytes()
    for _ in range(control.MAX_RECOVERY_FAILURES + 1):
        unknown(run(tmp_path))
        assert control._load(tmp_path).get("recovery_failures", 0) == 0
    assert (tmp_path / (qt.SLOTS + ".intent")).read_bytes() == intent_before


def test_missing_receipt_ledger_is_unknown_uncounted(tmp_path, real_sink, monkeypatch):
    boundary, _ = real_sink
    broken_owe(tmp_path, boundary, monkeypatch, both=True)
    before = (tmp_path / (qt.SLOTS + ".intent")).read_bytes()
    boundary.record.run_chain(boundary.task, boundary.run).path.unlink()
    unknown(run(tmp_path))
    assert control._load(tmp_path).get("recovery_failures", 0) == 0
    assert (tmp_path / (qt.SLOTS + ".intent")).read_bytes() == before


@pytest.mark.xfail(strict=True, reason="LIMIT: both owed writes fail and the observer has no readable ledger")
def test_no_readable_ledger_double_fault_delivery_limit(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    broken_owe(tmp_path, boundary, monkeypatch, both=True)
    received = next(e for e in rows if e.kind == "question_received")
    run(tmp_path)
    assert read(tmp_path).get("pending") == {"answer_event": received.event_id, "pre": H}


def test_5b_older_answer_cannot_return_after_newer_checkpoint(tmp_path, attributed_sink):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("answered", b"first"), qt.Reply("answered", b"second")))
    first = send(boundary, tmp_path)
    owner = qt._slot_state(tmp_path / qt.SLOTS)["owner"]
    second = send(boundary, tmp_path)
    assert qt.checkpoint(boundary, tmp_path, "b" * 64) == "changed"
    state = qt._slot_state(tmp_path / qt.SLOTS)
    state["owed_answer"] = dict(answer_event=first.answer_event, pre=H, ordinal=1, owner=owner)
    qt._atomic_slot_file(tmp_path / (qt.SLOTS + ".state"), json.dumps(state).encode())
    before = (tmp_path / qt.SLOTS).read_bytes()
    qt.merge_owed_answer(tmp_path)
    qt.merge_owed_answer(tmp_path)
    assert (tmp_path / qt.SLOTS).read_bytes() == before
    assert not qt._slot_state(tmp_path / qt.SLOTS).get("owed_answer")
    assert qt.checkpoint(boundary, tmp_path, H) == ""
    assert [r.data["answer_event"] for r in rows if r.kind == "answer_checkpoint"] == [second.answer_event]
    assert control._load(tmp_path).get("used", 0) == 0


def test_same_answer_after_restart_has_one_checkpoint(tmp_path, real_sink, monkeypatch):
    boundary, events = real_sink
    qt.mount(Respondent(qt.Reply("answered", b"first")))
    original = Path.unlink
    failed = []

    def unlink(path, *args, **kwargs):
        if path.name == qt.SLOTS + ".intent" and not failed:
            failed.append(True)
            raise OSError("intent cleanup unavailable")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as cut:
        cut.setattr(Path, "unlink", unlink)
        with pytest.raises(OSError):
            send(boundary, tmp_path)
    assert failed
    # Replay cleans the intent; checkpoint consumes pending while debt may retry.
    assert qt.checkpoint(boundary, tmp_path, "b" * 64) == "changed"
    state = read(tmp_path, ".state")
    receipt = next(e for e in events() if e.kind == "question_received")
    state["owed_answer"] = dict(answer_event=receipt.event_id, pre=H, ordinal=1, owner=state["owner"])
    qt._atomic_slot_file(tmp_path / (qt.SLOTS + ".state"), json.dumps(state).encode())
    importlib.reload(qt)  # No process-local mirror or start boundary survives.
    ordinary(tmp_path, monkeypatch)
    assert run(tmp_path).code == ""
    assert qt.checkpoint(boundary, tmp_path, "c" * 64) == ""
    assert read(tmp_path)["delivered"] == [receipt.event_id]
    assert [e.data["answer_event"] for e in events() if e.kind == "answer_checkpoint"] == [receipt.event_id]


@pytest.mark.parametrize("after_replace", [False, True])
def test_consumption_crash_preserves_pending_or_delivered(tmp_path, real_sink, monkeypatch, after_replace):
    boundary, events = real_sink
    qt.mount(Respondent(qt.Reply("answered", b"first")))
    answer = send(boundary, tmp_path)
    original = Path.replace
    failed = []

    def replace(path, target):
        if Path(target) == tmp_path / qt.SLOTS and not failed:
            failed.append(True)
            if after_replace:
                original(path, target)
            raise KeyboardInterrupt("crash at primary consumption publication")
        return original(path, target)

    with monkeypatch.context() as cut:
        cut.setattr(Path, "replace", replace)
        with pytest.raises(KeyboardInterrupt):
            qt.checkpoint(boundary, tmp_path, "b" * 64)
    assert failed
    slots = read(tmp_path)
    assert (slots.get("pending", {}).get("answer_event") == answer.answer_event
            or answer.answer_event in slots.get("delivered", []))
    importlib.reload(qt)
    ordinary(tmp_path, monkeypatch)
    assert run(tmp_path).code == ""
    qt.checkpoint(boundary, tmp_path, "b" * 64)
    assert [e.data["answer_event"] for e in events() if e.kind == "answer_checkpoint"] == [answer.answer_event]
    assert read(tmp_path)["delivered"] == [answer.answer_event]


@pytest.mark.parametrize("suffix", ["restore.state", "restore"])
@pytest.mark.parametrize("delivered", [False, True], ids=["pending", "delivered"])
def test_non_answer_cleanup_failure_keeps_spend_and_carried_answer(
        tmp_path, attributed_sink, monkeypatch, suffix, delivered):
    """A non-answer's retained intent must not turn a spent slot into the cap on restart."""
    import threading

    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("answered", b"keep this answer"), qt.Reply("not_stated")))
    answer = send(boundary, tmp_path)
    if delivered:
        assert qt.checkpoint(boundary, tmp_path, "b" * 64) == "changed"
    started = threading.Event()
    original_start, original_unlink = threading.Thread.start, Path.unlink
    failed = []

    def start(worker):
        result = original_start(worker)
        started.set()
        return result

    def unlink(path, *args, **kwargs):
        if started.is_set() and path.name == qt.SLOTS + "." + suffix:
            failed.append(path)
            raise OSError("started non-answer backup cleanup unavailable")
        return original_unlink(path, *args, **kwargs)

    with monkeypatch.context() as cut:
        cut.setattr(threading.Thread, "start", start)
        cut.setattr(Path, "unlink", unlink)
        with pytest.raises(OSError):
            send(boundary, tmp_path)
    assert failed
    importlib.reload(qt)  # Recovery must use durable evidence, with no live waiter.
    assert [qt.used(tmp_path) for _ in range(3)] == [2, 2, 2]
    if delivered:
        assert read(tmp_path)["delivered"] == [answer.answer_event]
        assert "pending" not in read(tmp_path)
        assert qt.checkpoint(boundary, tmp_path, "c" * 64) == ""
    else:
        assert read(tmp_path)["pending"] == {"answer_event": answer.answer_event, "pre": H}
        assert qt.checkpoint(boundary, tmp_path, "b" * 64) == "changed"
    assert [r.data["answer_event"] for r in rows if r.kind == "answer_checkpoint"] == [answer.answer_event]
    assert not [r for r in rows if r.kind == "question_dispatch_cancelled"]
