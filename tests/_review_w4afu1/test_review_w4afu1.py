# Review 1 of the W4a follow-up (404ce033). Self-contained: temporary G6_HOME only, no real scan (Frame._scan is
# replaced by a fixed manifest). No model, no network, no host program.
import importlib
import json
from pathlib import Path

import pytest

H = "a" * 64
J = "b" * 64
K = "c" * 64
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


def bind(host="HOST-FU1", task="TASK-FU1"):
    frame = sf().bind(host, TREE, task, "base", client="codex", phase="repair", attachments=())
    assert frame is not None, "fixture: the real workflow binding failed"
    return frame


def manifest(sha=J, status="complete"):
    from g6.harness.protected_inventory import ManifestEntry, ProtectedManifest
    return ProtectedManifest(H, (ManifestEntry("g6/pinned.py", 0o100644, 4, sha),), status)


def scans(monkeypatch, value):
    box = {"value": value}
    monkeypatch.setattr(sf().Frame, "_scan", lambda self: box["value"])
    return box


def fail_next_snapshot_write(monkeypatch):
    module = sf()
    real, failed = module.write, []

    def flaky(boundary, kind, data, **kw):
        if kind == "protected_snapshot" and not failed:
            failed.append(1)
            return module.WriteResult("missing", missing=("append_failed",))
        return real(boundary, kind, data, **kw)

    monkeypatch.setattr(module, "write", flaky)
    return lambda: monkeypatch.setattr(module, "write", real)


def saved(frame):
    return json.loads(frame._state_path().read_bytes())


def hook_sees_unstored_drift(monkeypatch, box):
    """A hook process of the session sees drift K while its snapshot write fails; it saves `held: true`."""
    hook = bind()
    box["value"] = manifest(K)
    restore = fail_next_snapshot_write(monkeypatch)
    seen = hook.snapshot("after")
    restore()
    assert seen.snapshot.status == "missing" and seen.difference.kinds == ("bytes",)
    assert saved(hook)["held"] is True
    box["value"] = manifest(J)                               # the bytes are put back
    return hook


def persist_fails_for(monkeypatch, frame, times=3):
    calls = []
    real = type(frame)._persist

    def failing(self):
        if self is frame and len(calls) < times:
            calls.append(1)
            raise OSError("simulated save failure")
        return real(self)

    monkeypatch.setattr(type(frame), "_persist", failing)
    return calls


# ------------------------------------------------- F1: removing the saved state lifts a hold kept only there,
# through any frame of the session that still holds its state in memory (the long-lived MCP server).
# Contract line 206: "... and neither does putting the bytes back or removing the saved state."

@pytest.mark.parametrize("removed", [False, True], ids=["control-not-removed", "removed"])
def test_f1_removing_the_saved_state_keeps_the_hold_for_a_live_frame(home, monkeypatch, removed):
    box = scans(monkeypatch, manifest(J))
    starter = bind()
    assert starter.snapshot("before").snapshot.status == "written"
    server = bind()                                          # a live process of the session, saves working
    assert server.snapshot("after").snapshot.status == "written" and server._unsaved is False
    hook_sees_unstored_drift(monkeypatch, box)
    if removed:
        server._state_path().unlink()                        # the person removes the saved state
    # LEAD NOTE 2026-12-01 (ruling F1): a frame whose saved state vanished treats it as invalid, as a new process does,
    # so its next snapshot is `missing` and nothing is written; learning stays held.
    assert server.snapshot("after").snapshot.status == ("missing" if removed else "written")
    assert server.learning_allowed() is False, "the live frame learns after the session's unstored drift"
    assert bind().learning_allowed() is False, "a later process learns after the session's unstored drift"


def test_f1_consequence_a_later_process_stays_held_too(home, monkeypatch):
    # LEAD NOTE 2026-12-01 (ruling F1): renamed from `..._a_later_process_learns_too`. The live frame no longer
    # rewrites the removed state, so a process bound later finds none and stays held.
    box = scans(monkeypatch, manifest(J))
    starter = bind()
    assert starter.snapshot("before").snapshot.status == "written"
    server = bind()
    assert server.snapshot("after").snapshot.status == "written"
    hook_sees_unstored_drift(monkeypatch, box)
    server._state_path().unlink()
    assert server.snapshot("after").snapshot.status == "missing"
    assert not server._state_path().exists(), "the live frame rewrote the removed state"
    later = bind()
    assert later.learning_allowed() is False, "a later process learns after the session's unstored drift"


def test_f1_control_recorded_breach_survives_removal_for_a_live_frame(home, monkeypatch):
    # A recorded drift restores from the ledger, so removal cannot lift it: F1 is limited to the saved `held`.
    box = scans(monkeypatch, manifest(J))
    starter = bind()
    assert starter.snapshot("before").snapshot.status == "written"
    server = bind()
    assert server.snapshot("after").snapshot.status == "written"
    hook = bind()
    box["value"] = manifest(K)
    assert hook.snapshot("after").breach is not None
    box["value"] = manifest(J)
    server._state_path().unlink()
    server.snapshot("after")
    assert server.learning_allowed() is False and bind().learning_allowed() is False


# ------------------------------------------------- F2: a save by another process between `_persist`'s read of the
# saved `held` and its write is lost (no lock spans the read and the write). No failure is needed: the hook's drift
# is unstored because the monitor is off in that hook process.

@pytest.mark.parametrize("interleaved", [False, True], ids=["control-hook-saves-first", "hook-saves-inside-persist"])
def test_f2_a_hold_saved_between_persist_read_and_write_is_kept(home, monkeypatch, interleaved):
    from g6.harness.workflow import _store
    box = scans(monkeypatch, manifest(J))
    starter = bind()
    assert starter.snapshot("before").snapshot.status == "written"
    server = bind()
    hook = bind()

    def hook_drifts_with_monitor_off():
        box["value"] = manifest(K)
        monkeypatch.setenv("G6_PROTECTED_MONITOR", "off")
        seen = hook.snapshot("after")
        monkeypatch.delenv("G6_PROTECTED_MONITOR")
        box["value"] = manifest(J)                           # the bytes are put back
        assert seen.snapshot.status == "off" and seen.difference.kinds == ("bytes",)
        assert saved(hook)["held"] is True

    if not interleaved:
        hook_drifts_with_monitor_off()
    else:
        real_plain, fired = _store.plain, []

        def plain(path):
            # The server's _persist has read the saved `held` (false) and is about to write: the hook saves now.
            if not fired and server._unsaved and box["value"] == manifest(J):
                fired.append(1)
                hook_drifts_with_monitor_off()
            return real_plain(path)

        monkeypatch.setattr(_store, "plain", plain)
    assert server.snapshot("after").snapshot.status == "written"
    if interleaved:
        assert fired == [1], "fixture: the interleave did not run"
    assert saved(server)["held"] is True, "a save of the same session overwrote the hold another process saved"
    assert bind().learning_allowed() is False


# ------------------------------------------------- F3: `_saved_held` reads an unreadable or damaged saved state as
# not held, and `_persist` then writes the frame's `held: false` over it (the frame whose earlier save failed).

@pytest.mark.parametrize("trouble", ["control-readable", "read-error", "damaged"])
def test_f3_unreadable_saved_hold_is_not_overwritten_by_an_unsaved_frame(home, monkeypatch, trouble):
    box = scans(monkeypatch, manifest(J))
    starter = bind()
    assert starter.snapshot("before").snapshot.status == "written"
    server = bind()
    calls = persist_fails_for(monkeypatch, server)
    assert server.snapshot("after").snapshot.status == "written"
    assert calls == [1, 1, 1] and server._unsaved is True
    hook_sees_unstored_drift(monkeypatch, box)
    module = sf()
    if trouble == "read-error":
        real, failed = module.plain_file, []

        def once(path):
            if not failed:
                failed.append(1)
                raise PermissionError(32, "simulated sharing violation")
            return real(path)

        monkeypatch.setattr(module, "plain_file", once)
    elif trouble == "damaged":
        path = server._state_path()
        path.write_bytes(path.read_bytes()[:-7])             # a damaged file that said held: true
    assert server.snapshot("after").snapshot.status == "written"
    assert len(calls) == 3                                   # the fourth _persist ran the real code
    if trouble == "read-error":
        assert failed == [1], "fixture: the read error was not raised"
    assert (server.learning_allowed(), bind().learning_allowed()) == (False, False), (
        "a frame of the session cleared a hold it could not read")


# ------------------------------------------------- F4: contract line 209, "A difference observed while the monitor
# is off (snapshot `off`) also sets the saved hold". A `missing_manifest`-only difference (a partial scan) does not.

@pytest.mark.parametrize("scan", ["control-bytes", "partial"])
def test_f4_monitor_off_difference_sets_the_saved_hold(home, monkeypatch, scan):
    contract = " ".join((TREE / "docs/product_global_specs/w4_frame_contract.md").read_text(encoding="utf-8").split())
    # LEAD NOTE 2026-12-01 (ruling F4): the sentence now covers a drift only, not a `missing_manifest`-only difference.
    assert ("A drift (a difference other than `missing_manifest`) observed while the monitor is off (snapshot `off`) "
            "also sets the saved hold. Putting the bytes back before the monitor is switched on stays held.") in contract
    box = scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    monkeypatch.setenv("G6_PROTECTED_MONITOR", "off")
    box["value"] = manifest(K) if scan == "control-bytes" else manifest(J, status="partial")
    seen = first.snapshot("after")
    assert seen.snapshot.status == "off" and seen.difference is not None and seen.difference.kinds
    if scan == "partial":
        # LEAD NOTE 2026-12-01 (ruling F4, as R3-1 ruled): a `missing_manifest`-only difference sets no hold.
        assert saved(first)["held"] is False, f"a difference {seen.difference.kinds} set a hold"
    else:
        assert saved(first)["held"] is True, f"a difference {seen.difference.kinds} seen with the monitor off set no hold"


# ------------------------------------------------- Passing checks of the follow-up (sound at 404ce033)

def test_ok_r4_1_unsaved_frame_keeps_a_readable_saved_hold(home, monkeypatch):
    box = scans(monkeypatch, manifest(J))
    starter = bind()
    assert starter.snapshot("before").snapshot.status == "written"
    server = bind()
    persist_fails_for(monkeypatch, server)
    server.snapshot("after")
    hook_sees_unstored_drift(monkeypatch, box)
    server.snapshot("after")
    assert saved(server)["held"] is True and server._held is True and server._breached is True
    assert (server.learning_allowed(), bind().learning_allowed()) == (False, False)


def test_ok_persist_read_does_not_hold_first_snapshot_or_new_session(home, monkeypatch):
    box = scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    assert saved(first)["held"] is False and first._held is False
    assert first.learning_allowed() is True
    hook_sees_unstored_drift(monkeypatch, box)
    fresh = bind(host="HOST-FU1-NEW")
    assert fresh.snapshot("before").snapshot.status == "written"
    assert saved(fresh)["held"] is False and fresh.learning_allowed() is True


def test_ok_persist_read_does_not_hold_missing_manifest_only(home, monkeypatch):
    box = scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    box["value"] = manifest(J, status="partial")
    restore = fail_next_snapshot_write(monkeypatch)
    seen = first.snapshot("after")
    restore()
    assert seen.difference.kinds == ("missing_manifest",) and saved(first)["held"] is False
    box["value"] = manifest(J)
    later = bind()
    assert later.snapshot("after").snapshot.status == "written" and saved(later)["held"] is False
    assert later.learning_allowed() is True


def test_ok_persist_read_never_raises_into_snapshot(home, monkeypatch):
    # A read that raises inside _saved_held is absorbed; the stored observation is still returned and saved.
    scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    module = sf()
    monkeypatch.setattr(module, "json_value", lambda raw: (_ for _ in ()).throw(RecursionError("deep")))
    later = bind()                                           # the restore fails too: state invalid, held
    assert later._state_valid is False
    first._unsaved = True                                    # the next persist runs without a restore first
    assert first.snapshot("after").snapshot.status == "written"
    assert first._unsaved is False


def test_ok_recorded_breach_held_for_another_task_after_removal(home, monkeypatch):
    # Contract line 205: "it cannot be cleared by another hook of the same project and session".
    box = scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    box["value"] = manifest(K)
    assert first.snapshot("after").breach is not None
    box["value"] = manifest(J)
    first._state_path().unlink()
    other = bind(task="TASK-FU1-OTHER")
    other.snapshot("before")
    assert other.learning_allowed() is False
