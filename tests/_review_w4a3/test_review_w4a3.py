# Review 3 of W4a (43fdf9ea). Self-contained: temporary G6_HOME only, no real scan.
import importlib
import threading
from pathlib import Path

import pytest

H = "a" * 64
J = "b" * 64
K = "c" * 64
L = "d" * 64
TREE = Path(__file__).resolve().parents[2]


def sf():
    return importlib.import_module("g6.harness.session_frame")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.delenv("G6_PROTECTED_MONITOR", raising=False)
    monkeypatch.delenv("G6_LEARNING", raising=False)
    return tmp_path


def bind(host="HOST-R3", task="TASK-R3"):
    frame = sf().bind(host, TREE, task, "base", client="codex", phase="repair", attachments=())
    assert frame is not None, "fixture: the real workflow binding failed"
    return frame


def events(frame, kind=None):
    return [e for e in frame._events() if kind is None or e.kind == kind]


def manifest(sha=J):
    from g6.harness.protected_inventory import ManifestEntry, ProtectedManifest
    return ProtectedManifest(H, (ManifestEntry("g6/pinned.py", 0o100644, 4, sha),), "complete")


def _scans(monkeypatch, value):
    box = {"value": value}
    monkeypatch.setattr(sf().Frame, "_scan", lambda self: box["value"])
    return box


def _fail_next_snapshot_write(monkeypatch):
    module = sf()
    real, failed = module.write, []

    def flaky(boundary, kind, data, **kw):
        if kind == "protected_snapshot" and not failed:
            failed.append(1)
            return module.WriteResult("missing", missing=("append_failed",))
        return real(boundary, kind, data, **kw)

    monkeypatch.setattr(module, "write", flaky)
    return lambda: monkeypatch.setattr(module, "write", real)


# ---------------------------------------------------------------- R3-1: an observed drift that was not stored,
# then the bytes put back: the next process of the same session may learn.

def test_r3_1_unrecorded_drift_put_back_stays_held_in_the_next_process(home, monkeypatch):
    box = _scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    box["value"] = manifest(K)                               # the protected bytes change
    restore = _fail_next_snapshot_write(monkeypatch)
    seen = first.snapshot("after")
    restore()
    assert seen.snapshot.status == "missing" and seen.difference is not None and seen.difference.kinds
    assert first.learning_allowed() is False                 # held in this process: the drift was observed
    box["value"] = manifest(J)                               # the bytes are put back
    later = bind()                                           # the next hook of the same session
    assert later.learning_allowed() is False, (
        "an observed drift is forgotten by the next process once the bytes are put back")


def test_r3_1_control_recorded_drift_put_back_stays_held_in_the_next_process(home, monkeypatch):
    box = _scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    box["value"] = manifest(K)
    seen = first.snapshot("after")
    assert seen.snapshot.status == "written" and seen.breach is not None
    box["value"] = manifest(J)
    assert bind().learning_allowed() is False


def test_r3_1_control_no_drift_allows_learning_in_the_next_process(home, monkeypatch):
    _scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    assert first.snapshot("after").snapshot.status == "written"
    assert bind().learning_allowed() is True


# ---------------------------------------------------------------- R3-2: an entry interrupted before its count
# was taken still subtracts one; a later entry of the same occurrence then counts zero.

class _InterruptOnce:
    """A lock whose first acquisition is interrupted, as a signal can interrupt Lock.acquire on POSIX."""

    def __init__(self):
        self.lock, self.armed = threading.Lock(), True

    def __enter__(self):
        if self.armed:
            self.armed = False
            raise KeyboardInterrupt
        return self.lock.__enter__()

    def __exit__(self, *exc):
        return self.lock.__exit__(*exc)


def test_r3_2_entry_interrupted_before_its_count_leaves_a_replay_counted(home):
    frame = bind()
    frame._entry_lock = _InterruptOnce()
    with pytest.raises(KeyboardInterrupt):
        with frame.entry("stop", H, J, occurrence_id=K):
            pass
    with frame.entry("stop", H, J, occurrence_id=K):         # the host delivers the same occurrence again
        assert frame.close().status == "missing", "close was written while the replayed entry was active"
        assert frame.boundary.invocation_id is not None, "the replayed entry lost its invocation id"


def test_r3_2_control_entry_interrupted_after_its_count_leaves_a_replay_counted(home, monkeypatch):
    module, frame = sf(), bind()
    real, fired = module.write, []

    def interrupted(boundary, kind, data, **kw):
        if kind == "entry_started" and not fired:
            fired.append(1)
            raise KeyboardInterrupt
        return real(boundary, kind, data, **kw)

    monkeypatch.setattr(module, "write", interrupted)
    with pytest.raises(KeyboardInterrupt):
        with frame.entry("stop", H, J, occurrence_id=K):
            pass
    monkeypatch.setattr(module, "write", real)
    assert dict(frame._entries) == {}
    with frame.entry("stop", H, J, occurrence_id=K):
        assert frame.close().status == "missing"
        assert frame.boundary.invocation_id is not None


# ---------------------------------------------------------------- R3-3: contract line 193, "compare against the
# previous recorded snapshot", after a stored drift whose state save failed and a new process.

def _persist_fails_once(monkeypatch, frame):
    calls = []
    real = type(frame)._persist

    def failing(self):
        if self is frame and len(calls) < 3:
            calls.append(1)
            raise OSError("simulated save failure")
        return real(self)

    monkeypatch.setattr(type(frame), "_persist", failing)
    return calls


@pytest.mark.parametrize("save_fails", [False, True], ids=["control-save-works", "save-fails"])
def test_r3_3_next_process_compares_with_the_last_saved_snapshot_as_the_contract_states(home, monkeypatch, save_fails):
    # LEAD NOTE 2026-12-01 (ruling R3-3, stated limit): after a failed save, a later process compares with the last
    # SAVED snapshot (here the baseline), unless the bytes equal the newest recorded one; the contract now says so.
    box = _scans(monkeypatch, manifest(J))
    first = bind()
    base = first.snapshot("before")
    assert base.snapshot.status == "written"
    box["value"] = manifest(K)
    if save_fails:
        calls = _persist_fails_once(monkeypatch, first)
    drift = first.snapshot("after")
    assert drift.snapshot.status == "written"
    if save_fails:
        assert calls == [1, 1, 1] and first._unsaved
    box["value"] = manifest(L)                               # a second, different drift
    later = bind()
    later.snapshot("after")
    last = max(events(later, "protected_snapshot"), key=lambda e: e.data["seq"])
    expected = base.snapshot.event_id if save_fails else drift.snapshot.event_id
    assert last.data.get("previous_event") == expected, (save_fails, last.data.get("previous_event"))
    contract = " ".join((TREE / "docs/product_global_specs/w4_frame_contract.md").read_text(encoding="utf-8").split())
    assert ("Differences and breach kinds compare against the latest recorded snapshot whose manifest the frame holds: "
            "after a failed save, a later process compares with the last saved one unless the bytes equal the newest "
            "recorded snapshot.") in contract


# ---------------------------------------------------------------- R3-4: nested entries of one occurrence store
# the inner finish; a failed outer body is recorded as completed.

def test_r3_4_nested_entries_of_one_occurrence_store_the_inner_finish_as_the_limit_states(home):
    # LEAD NOTE 2026-12-01 (ruling R3-4, stated limit): one occurrence stores one start and one finish, the first to
    # leave (the inner); W4b must not nest two entries with one occurrence id. The contract now says so.
    frame = bind()
    with pytest.raises(RuntimeError):
        with frame.entry("stop", H, J, occurrence_id=K) as outer:
            with frame.entry("stop", H, J, occurrence_id=K):
                pass
            raise RuntimeError("the outer dispatch fails")
    assert outer.status == "error"
    finishes = events(frame, "entry_finished")
    assert [e.data["status"] for e in finishes] == ["completed"]
    contract = " ".join((TREE / "docs/product_global_specs/w4_frame_contract.md").read_text(encoding="utf-8").split())
    assert ("Limit: nested entries with one host occurrence id store one start and one finish; the finish is the first "
            "to leave (the inner), whatever the outer's status. W4b must not nest two entries with one occurrence "
            "id.") in contract


def test_r3_4_control_fresh_ids_record_the_outer_failure(home):
    frame = bind()
    with pytest.raises(RuntimeError):
        with frame.entry("stop", H, J):
            with frame.entry("stop", H, J):
                pass
            raise RuntimeError("the outer dispatch fails")
    assert sorted(e.data["status"] for e in events(frame, "entry_finished")) == ["completed", "error"]


# ---------------------------------------------------------------- Checked and found sound (pass on 43fdf9ea)

def test_ok_two_threads_one_occurrence_keep_close_refused(home):
    frame = bind()
    inside, release, seen = threading.Event(), threading.Event(), {}

    def other():
        with frame.entry("stop", H, J, occurrence_id=K):
            seen["id"] = frame.boundary.invocation_id
            inside.set()
            release.wait(30)
            seen["after"] = frame.boundary.invocation_id

    thread = threading.Thread(target=other)
    thread.start()
    assert inside.wait(30)
    with frame.entry("stop", H, J, occurrence_id=K):
        assert frame.boundary.invocation_id == seen["id"]
    assert frame.close().status == "missing"                 # the other thread's entry is active
    release.set()
    thread.join(30)
    assert seen["after"] == seen["id"] and dict(frame._entries) == {}
    assert frame.close().status == "written"


def test_ok_exception_and_interrupt_inside_a_nested_entry_balance_the_count(home):
    frame = bind()
    for error in (RuntimeError, KeyboardInterrupt):
        with pytest.raises(error):
            with frame.entry("stop", H, J, occurrence_id=K):
                with frame.entry("stop", H, J, occurrence_id=K):
                    raise error
        assert dict(frame._entries) == {}
    assert frame.close().status == "written"


def test_ok_abandoned_entry_generator_balances_the_count(home):
    frame = bind()
    manager = frame.entry("stop", H, J, occurrence_id=K)
    manager.__enter__()
    assert frame._entries[sf().digest(["g6.session_frame.invocation.v1", K])] == 1
    manager.gen.close()                                     # GeneratorExit at the yield
    assert dict(frame._entries) == {}
    assert [e.data["status"] for e in events(frame, "entry_finished")] == ["error"]


def test_ok_out_of_order_exits_of_two_occurrences(home):
    frame = bind()
    a = frame.entry("stop", H, J, occurrence_id=K)
    b = frame.entry("stop", H, J, occurrence_id=L)
    a.__enter__()
    b.__enter__()
    a.__exit__(None, None, None)                             # the first-entered leaves first
    assert frame.close().status == "missing"
    b.__exit__(None, None, None)
    assert dict(frame._entries) == {}
    assert frame.close().status == "written"


def test_ok_two_snapshots_after_one_drift_give_one_breach(home, monkeypatch):
    box = _scans(monkeypatch, manifest(J))
    frame = bind()
    frame.snapshot("before")
    box["value"] = manifest(K)
    with frame.entry("stop", H, J):
        frame.snapshot("after")
        frame.snapshot("after")
    breaches = [e for e in events(frame, "protected_breach") if e.data["action"] == "stop_improvement"]
    assert len(breaches) == 1 and frame.learning_allowed() is False


def test_ok_raising_snapshot_write_leaves_the_anchor(home, monkeypatch):
    module = sf()
    box = _scans(monkeypatch, manifest(J))
    frame = bind()
    base = frame.snapshot("before")
    anchor = frame._previous
    box["value"] = manifest(K)
    monkeypatch.setattr(module, "record_snapshot", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    assert frame.snapshot("after").snapshot.status == "missing"
    # The snapshot restores the saved state first, so the anchor is an equal copy, not the same object.
    assert frame._previous[1].event_id == anchor[1].event_id == base.snapshot.event_id
    assert frame._state_valid is False and frame.learning_allowed() is False


def test_ok_monitor_off_first_before_holds_across_processes(home, monkeypatch):
    _scans(monkeypatch, manifest(J))
    monkeypatch.setenv("G6_PROTECTED_MONITOR", "off")
    assert bind().snapshot("before").snapshot.status == "off"
    monkeypatch.setenv("G6_PROTECTED_MONITOR", "on")
    later = bind()
    assert later.snapshot("before").snapshot.status == "written"
    assert later.learning_allowed() is False and bind().learning_allowed() is False
