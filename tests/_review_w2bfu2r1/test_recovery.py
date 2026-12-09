"""Enumerate the new open-path recovery, plus retained-copy lifetime controls."""
import json
import os
import threading
from pathlib import Path

import pytest

from g6.harness import question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401
from tests._review_w2bfu2r1.test_startup import OLD, H, ProcessCrash, send


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.mark.parametrize("mode", ["present", "absent", "fallback"])
@pytest.mark.parametrize("fault", [OSError, ProcessCrash], ids=["io_error", "crash"])
def test_each_new_open_recovery_cut(tmp_path, monkeypatch, mode, fault):
    """Start with a published rollback request but an unpublished primary rollback marker.

    Enumerate before/after every successful recovery I/O, then reopen three times.
    This adds the new completed-marker branch to review 4's mid-write recovery cuts.
    """
    previous = None if mode == "absent" else OLD

    def seed(name):
        folder = tmp_path / name
        folder.mkdir()
        slot = folder / qt.SLOTS
        if previous is not None:
            slot.write_bytes(previous)
        qt._prepare_slots(slot, previous)
        slot.write_bytes(b'{"used": 2, "interrupted": true}')
        qt._finish_slots(slot, retain_backup=True)
        # The real failed-start rollback writes its request first, then this
        # marker failure leaves the exact open-path state under review.
        with monkeypatch.context() as faults:
            faults.setattr(qt, "_mark_slots", lambda *args: (_ for _ in ()).throw(OSError("marker unavailable")))
            with pytest.raises(OSError):
                qt._restore_slots(slot, previous)
        recorded = json.loads(slot.with_name(slot.name + ".restore.state").read_bytes())
        if recorded.get("rollback") is not True:
            pytest.skip("revision predates published rollback requests")
        assert qt._slot_state(slot)["mid_write"] is False
        return folder, slot

    def recover(folder, cut):
        operations = []
        originals = {name: getattr(Path, name) for name in ("read_bytes", "write_bytes", "replace", "unlink")}
        original_atomic, original_fsync = qt._atomic_slot_file, os.fsync
        fired = False
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): fallback mode arms one transient primary restoration failure.
        transient = mode == "fallback"

        def point(label):
            nonlocal fired
            operations.append(label)
            if cut == len(operations) - 1 and not fired:
                fired = True
                raise fault("new open recovery cut: " + label)

        def invoke(label, action):
            point("before " + label)
            value = action()
            point("after " + label)
            return value

        def wrap(name):
            def operation(path, *args, **kwargs):
                def action():
                    nonlocal transient
                    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the envelope can no longer replace the primary;
                    # fail the primary's first fsynced restoration (question_slots.json.tmp -> question_slots.json)
                    # once instead, armed only while that temporary holds the exact prior bytes.
                    if (transient and name == "replace" and path.name == qt.SLOTS + ".tmp"
                            and Path(args[0]).name == qt.SLOTS and originals["read_bytes"](path) == previous):
                        transient = False
                        raise OSError("transient primary restoration failure")
                    return originals[name](path, *args, **kwargs)
                return invoke(name + " " + path.name, action)
            return operation

        with monkeypatch.context() as instrumentation:
            for name in originals:
                instrumentation.setattr(Path, name, wrap(name))
            instrumentation.setattr(qt, "_atomic_slot_file", lambda path, data:
                invoke("atomic " + path.name, lambda: original_atomic(path, data)))
            instrumentation.setattr(os, "fsync", lambda fd: invoke("fsync", lambda: original_fsync(fd)))
            try:
                opened = [qt.used(folder)]
                if mode == "fallback":
                    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the retry control. The next open retries the
                    # restoration inside the same instrumentation, so its I/O is enumerated and cut, too.
                    opened.append(qt.used(folder))
                    if cut is None:
                        assert not transient and opened == [qt.MAX_QUESTIONS, 1]
            except (OSError, ProcessCrash):
                if cut is None:
                    raise
        return operations, fired

    baseline, _ = seed("baseline")
    operations, _ = recover(baseline, None)
    if mode == "fallback":
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the first primary restoration replace fails (no "after"),
        # the retry's completes.
        assert [label for label in operations if label.endswith(" replace " + qt.SLOTS + ".tmp")] == [
            "before replace " + qt.SLOTS + ".tmp", "before replace " + qt.SLOTS + ".tmp",
            "after replace " + qt.SLOTS + ".tmp"]
    for index, label in enumerate(operations):
        folder, slot = seed("cut" + str(index))
        trace, fired = recover(folder, index)
        assert fired, (index, label, trace)
        observations = [qt.used(folder) for _ in range(3)]
        assert observations == ([0] * 3 if previous is None else [1] * 3), (index, label, observations)
        assert not slot.exists() if previous is None else slot.read_bytes() == previous
    print(f"Exercised {len(operations)} new open recovery cuts: {mode}, {fault.__name__}")


def test_recovered_request_cannot_refund_next_workers_or_restore_consumed_pending(tmp_path, sink, monkeypatch):
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    original_mark = qt._mark_slots
    respondent = Respondent(*(qt.Reply("not_stated") for _ in range(3)))
    qt.mount(respondent)
    failed_start = False

    def start(worker):
        nonlocal failed_start
        failed_start = True
        raise RuntimeError("worker capacity unavailable")

    def mark(path, state):
        if failed_start:
            raise OSError("rollback marker unavailable")
        return original_mark(path, state)

    with monkeypatch.context() as faults:
        faults.setattr(threading.Thread, "start", start)
        faults.setattr(qt, "_mark_slots", mark)
        with pytest.raises(OSError):
            send(sink[0], tmp_path)
    old_backup = slot.with_name(slot.name + ".restore").read_bytes()
    # LEAD NOTE 2026-12-09 (w2b fu2 r2, ruling 3): capture and replay the actual write-ahead intent (version 1, non-terminal 'starting') instead of the pre-intent rollback request; no skip.
    old_request = slot.with_name(slot.name + ".intent").read_bytes()
    recorded = json.loads(old_request)
    assert recorded.get("version") == 1 and recorded.get("step") == "starting", recorded
    observations = [qt.used(tmp_path) for _ in range(3)]
    assert observations == [1, 1, 1] and slot.read_bytes() == OLD, observations
    assert failed_start and not respondent.calls
    assert not [r for r in sink[1] if r.kind == "question_received"]
    assert len([r for r in sink[1] if r.kind == "question_dispatch_cancelled"]) == 1
    assert qt.checkpoint(sink[0], tmp_path, H) == "changed"
    assert send(sink[0], tmp_path).ordinal == 2
    newer = slot.read_bytes()
    # Replay actual earlier retained bytes as a stale-copy control.
    slot.with_name(slot.name + ".restore").write_bytes(old_backup)
    slot.with_name(slot.name + ".intent").write_bytes(old_request)

    # LEAD NOTE 2026-12-09 (w2b fu2 r3, ruling 1): the replayed attempt does not own the newer
    # ledger, so recovery is refused read-only: the replayed intent, backup and state bytes stay.
    def evidence():
        return {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.name.startswith(qt.SLOTS)}

    replayed = evidence()
    assert replayed[qt.SLOTS + ".intent"] == old_request
    assert replayed[qt.SLOTS + ".restore"] == old_backup
    assert qt.SLOTS + ".state" in replayed
    assert [qt.used(tmp_path) for _ in range(3)] == [2, 2, 2]
    assert slot.read_bytes() == newer and "pending" not in json.loads(newer)
    assert len([r for r in sink[1] if r.kind == "question_dispatch_cancelled"]) == 1
    assert len(respondent.calls) == 1
    assert evidence() == replayed
    # LEAD NOTE 2026-12-09 (w2b fu2 r3, ruling 1): replaces the ordinal-3 send and fourth-send cap
    # assertions. A new attempt cannot overwrite another owner's retained intent: it is refused as
    # unavailable at the used ordinal, with unchanged evidence and no new transport call.
    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling D): the triggering intent and backup are a replayed earlier
    # attempt's (a foreign owner to the current state), not an owned artifact at the cap: the refusal names
    # question_recovery_refused, sends nothing and records no new event.
    rows = len(sink[1])
    assert send(sink[0], tmp_path) == qt.Dispatch(status="unavailable", ordinal=2, result="question_recovery_refused")
    assert len(sink[1]) == rows
    assert evidence() == replayed
    assert len(respondent.calls) == 1
