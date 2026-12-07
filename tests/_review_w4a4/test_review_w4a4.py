# Review 4 of W4a (67e74604). Self-contained: temporary G6_HOME only, no real scan (Frame._scan is replaced).
import importlib
import json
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


def bind(host="HOST-R4", task="TASK-R4"):
    frame = sf().bind(host, TREE, task, "base", client="codex", phase="repair", attachments=())
    assert frame is not None, "fixture: the real workflow binding failed"
    return frame


def events(frame, kind=None):
    return [e for e in frame._events() if kind is None or e.kind == kind]


def manifest(sha=J, status="complete"):
    from g6.harness.protected_inventory import ManifestEntry, ProtectedManifest
    return ProtectedManifest(H, (ManifestEntry("g6/pinned.py", 0o100644, 4, sha),), status)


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


def _saved(frame):
    return json.loads(frame._state_path().read_bytes())


def _unstored_drift_then_put_back(monkeypatch):
    """Baseline J stored; drift K observed while its snapshot write fails; bytes put back to J."""
    box = _scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    box["value"] = manifest(K)
    restore = _fail_next_snapshot_write(monkeypatch)
    seen = first.snapshot("after")
    restore()
    assert seen.snapshot.status == "missing" and seen.difference.kinds
    assert _saved(first)["held"] is True
    box["value"] = manifest(J)
    return box, first


# ------------------------------------------------- R4-1: a process of the same session whose earlier save failed
# skips the restore and saves its own held=false over another process's held=true.

def _persist_fails_for(monkeypatch, frame, times=3):
    calls = []
    real = type(frame)._persist

    def failing(self):
        if self is frame and len(calls) < times:
            calls.append(1)
            raise OSError("simulated save failure")
        return real(self)

    monkeypatch.setattr(type(frame), "_persist", failing)
    return calls


@pytest.mark.parametrize("earlier_save_fails", [False, True], ids=["control-saves-work", "earlier-save-failed"])
def test_r4_1_held_survives_a_later_save_by_another_process_of_the_session(home, monkeypatch, earlier_save_fails):
    box = _scans(monkeypatch, manifest(J))
    starter = bind()
    assert starter.snapshot("before").snapshot.status == "written"
    server = bind()                                          # a long-lived process of the session (the MCP server)
    if earlier_save_fails:
        calls = _persist_fails_for(monkeypatch, server)
    assert server.snapshot("after").snapshot.status == "written"
    if earlier_save_fails:
        assert calls == [1, 1, 1] and server._unsaved      # the save failed: the frame holds in memory
    hook = bind()                                            # a hook process sees a drift that is not stored
    box["value"] = manifest(K)
    restore = _fail_next_snapshot_write(monkeypatch)
    seen = hook.snapshot("after")
    restore()
    assert seen.snapshot.status == "missing" and seen.difference.kinds
    assert _saved(hook)["held"] is True
    box["value"] = manifest(J)                               # the bytes are put back
    assert server.snapshot("after").snapshot.status == "written"   # the server's next save works
    assert _saved(server)["held"] is True, "a frame of the same session cleared the saved hold"
    assert bind().learning_allowed() is False, "a later process of the session learns after an observed drift"


def test_r4_1_consequence_later_process_and_server_learn(home, monkeypatch):
    # The same sequence as [earlier-save-failed], asserting only the learning outcome.
    box = _scans(monkeypatch, manifest(J))
    starter = bind()
    assert starter.snapshot("before").snapshot.status == "written"
    server = bind()
    calls = _persist_fails_for(monkeypatch, server)
    server.snapshot("after")
    assert calls == [1, 1, 1]
    hook = bind()
    box["value"] = manifest(K)
    restore = _fail_next_snapshot_write(monkeypatch)
    hook.snapshot("after")
    restore()
    box["value"] = manifest(J)
    server.snapshot("after")
    assert (server.learning_allowed(), bind().learning_allowed()) == (False, False), (
        "the server and a later process learn after a drift the session observed")


# ------------------------------------------------- R4-2: contract line 207, "removing the session's `.frame.json`
# lifts a hold that was kept only there". Observed: removing it holds learning for the rest of the session.

LIMIT = ("Limit: removing the session's `.frame.json` lifts a hold that was kept only there (a drift whose snapshot "
         "was never stored)")


def test_r4_2_removing_the_saved_state_keeps_the_hold_as_the_contract_states(home, monkeypatch):
    # LEAD NOTE 2026-12-01 (ruling R4-2): the false Limit is gone; the contract says again that removing the saved
    # state does not lift the hold, which is what this node observes.
    contract = " ".join((TREE / "docs/product_global_specs/w4_frame_contract.md").read_text(encoding="utf-8").split())
    assert LIMIT not in contract
    assert "neither does putting the bytes back or removing the saved state." in contract
    _, first = _unstored_drift_then_put_back(monkeypatch)
    first._state_path().unlink()                             # the person removes the saved state
    later = bind()
    later.snapshot("before")                                 # the next prompt hook takes its before snapshot
    assert later.learning_allowed() is False, "removing the saved state lifted the hold"


def test_r4_2_observation_removal_holds_even_a_session_without_drift(home, monkeypatch):
    # Passes: the mechanism. A second `before` can never be the session's first, so the restore rejects it.
    _scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    first._state_path().unlink()
    later = bind()
    assert later.snapshot("before").snapshot.status == "written"
    assert later.learning_allowed() is False and later._state_valid is False
    assert bind().learning_allowed() is False


def test_r4_2_control_without_removal_the_put_back_stays_held(home, monkeypatch):
    _unstored_drift_then_put_back(monkeypatch)
    later = bind()
    later.snapshot("before")
    assert later.learning_allowed() is False and later._state_valid is True and later._held is True


def test_r4_2_control_no_drift_no_removal_learns(home, monkeypatch):
    _scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    later = bind()
    later.snapshot("before")
    assert later.learning_allowed() is True and _saved(later)["held"] is False


# ------------------------------------------------- Pins for the ruled reading of the saved `held` (pass at 67e74604)

def _rewrite_state(frame, edit):
    path = frame._state_path()
    body = json.loads(path.read_bytes())
    edit(body)
    path.write_text(json.dumps(body), encoding="utf-8")


def test_pin_three_field_state_reads_as_not_held(home, monkeypatch):
    _scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    _rewrite_state(first, lambda body: body.pop("held"))
    assert set(_saved(first)) == {"schema", "baseline", "previous"}
    later = bind()
    assert later._state_valid is True and later._held is False
    assert later.learning_allowed() is True


@pytest.mark.parametrize("value", [0, 1, None, "true", [], {}], ids=["0", "1", "null", "str", "list", "dict"])
def test_pin_non_boolean_held_is_damaged_state(home, monkeypatch, value):
    _scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    _rewrite_state(first, lambda body: body.__setitem__("held", value))
    later = bind()
    assert later._state_valid is False and later.learning_allowed() is False


def test_pin_extra_field_beside_held_is_damaged_state(home, monkeypatch):
    _scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    _rewrite_state(first, lambda body: body.__setitem__("extra", False))
    later = bind()
    assert later._state_valid is False and later.learning_allowed() is False


def test_pin_held_false_in_file_does_not_clear_memory(home, monkeypatch):
    # The restore ORs: a process holding in memory keeps its hold when the file says false.
    box, first = _unstored_drift_then_put_back(monkeypatch)
    _rewrite_state(first, lambda body: body.__setitem__("held", False))
    first._restore()
    assert first._held is True and first._breached is True and first.learning_allowed() is False


# ------------------------------------------------- When `held` must NOT be set (pass at 67e74604)

def test_ok_missing_manifest_only_unstored_does_not_hold(home, monkeypatch):
    box = _scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    box["value"] = manifest(J, status="partial")
    restore = _fail_next_snapshot_write(monkeypatch)
    seen = first.snapshot("after")
    restore()
    assert seen.snapshot.status == "missing" and seen.difference.kinds == ("missing_manifest",)
    assert first._held is False and _saved(first)["held"] is False
    box["value"] = manifest(J)
    assert bind().learning_allowed() is True


def test_ok_first_before_unstored_sets_no_hold(home, monkeypatch):
    _scans(monkeypatch, manifest(J))
    restore = _fail_next_snapshot_write(monkeypatch)
    first = bind()
    assert first.snapshot("before").snapshot.status == "missing"
    restore()
    assert first._held is False and _saved(first)["held"] is False


def test_ok_new_host_session_lifts_the_hold(home, monkeypatch):
    _unstored_drift_then_put_back(monkeypatch)
    fresh = bind(host="HOST-R4-NEW")
    assert fresh.snapshot("before").snapshot.status == "written"
    assert fresh.learning_allowed() is True


def test_ok_other_task_of_same_session_keeps_the_hold(home, monkeypatch):
    _unstored_drift_then_put_back(monkeypatch)
    other = bind(task="TASK-R4-OTHER")
    other.snapshot("before")
    assert other.learning_allowed() is False


def test_observed_monitor_off_drift_put_back_is_held_after_monitor_on(home, monkeypatch):
    # Records the ruled consequence: a drift seen with the monitor off is an unstored drift and now holds.
    box = _scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    monkeypatch.setenv("G6_PROTECTED_MONITOR", "off")
    box["value"] = manifest(K)
    seen = first.snapshot("after")
    assert seen.snapshot.status == "off" and seen.difference.kinds
    monkeypatch.setenv("G6_PROTECTED_MONITOR", "on")
    box["value"] = manifest(J)
    assert _saved(first)["held"] is True and bind().learning_allowed() is False


# ------------------------------------------------- The `counted` guard (pass at 67e74604)

class _Interrupt:
    """A lock wrapper that raises KeyboardInterrupt at a chosen acquisition (1-based)."""

    def __init__(self, at):
        self.lock, self.at, self.n = threading.Lock(), at, 0

    def __enter__(self):
        self.n += 1
        if self.n == self.at:
            raise KeyboardInterrupt
        return self.lock.__enter__()

    def __exit__(self, *exc):
        return self.lock.__exit__(*exc)


def test_ok_interrupt_on_the_decrement_lock_fails_closed(home):
    # Acquisition 1 = the increment, 2 = the decrement. A lost decrement keeps close refused (fails closed).
    # Observed (pre-existing at 43fdf9ea): the interrupt also skips the context reset, so the invocation variable
    # stays set in that context. Run in a copied context so the stale value cannot reach later tests.
    import contextvars

    def body():
        frame = bind()
        frame._entry_lock = _Interrupt(2)
        with pytest.raises(KeyboardInterrupt):
            with frame.entry("stop", H, J, occurrence_id=K):
                pass
        assert sum(frame._entries.values()) == 1 and frame.close().status == "missing"
        assert sf()._INVOCATION.get() is not None           # stale: fails closed for this session's close
        assert bind().close().status == "missing"           # another frame of the session in that context

    contextvars.copy_context().run(body)
    assert sf()._INVOCATION.get() is None


def test_ok_interrupted_entry_does_not_free_another_threads_count(home):
    frame = bind()
    inside, release = threading.Event(), threading.Event()

    def other():
        with frame.entry("stop", H, J, occurrence_id=K):
            inside.set()
            release.wait(30)

    thread = threading.Thread(target=other)
    thread.start()
    assert inside.wait(30)
    real = frame._entry_lock
    wrapper = _Interrupt(1)
    wrapper.lock = real
    frame._entry_lock = wrapper
    with pytest.raises(KeyboardInterrupt):
        with frame.entry("stop", H, J, occurrence_id=K):
            pass
    frame._entry_lock = real
    assert sum(frame._entries.values()) == 1 and frame.close().status == "missing"
    release.set()
    thread.join(30)
    assert dict(frame._entries) == {} and frame.close().status == "written"


def test_ok_generator_never_entered_changes_no_count(home):
    frame = bind()
    manager = frame.entry("stop", H, J, occurrence_id=K)
    del manager
    result = frame.close()
    assert dict(frame._entries) == {} and result.status == "written", result


# ------------------------------------------------- Contract sentences changed by the repair (text present)

def test_contract_sentences_present_word_for_word():
    contract = " ".join((TREE / "docs/product_global_specs/w4_frame_contract.md").read_text(encoding="utf-8").split())
    for sentence in (
            "A new host session lifts the hold: its first before snapshot is a new baseline.",
            # LEAD NOTE 2026-12-01 (rulings R4-2 and R4-3): the sentence is scoped to the project and session and
            # names removing the saved state again.
            "Nothing a hook, a task text, a run or a process of the same project and session does lifts it, and "
            "neither does putting the bytes back or removing the saved state.",
            "if the save of that hold also fails, the hold is kept only in the process that saw the drift.",
            "the sticky boolean `held` for an observed drift whose snapshot was not stored"):
        assert sentence in contract, sentence
