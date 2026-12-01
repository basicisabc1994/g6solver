# Review 2 of the W4a follow-up (bd77f0ff). Self-contained: temporary G6_HOME only, no real scan (Frame._scan is
# replaced by a fixed manifest). No model, no network, no host program.
import importlib
import json
import os
import threading
import time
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
    monkeypatch.setenv("G6_CLAUDE", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_CODEX", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.delenv("G6_PROTECTED_MONITOR", raising=False)
    monkeypatch.delenv("G6_LEARNING", raising=False)
    return tmp_path


def bind(host="HOST-FU2", task="TASK-FU2"):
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


def server_with_pending_save(monkeypatch, box):
    """Baseline J stored; a long-lived frame (the MCP server) whose save fails three times, so its save is pending;
    then a hook of the session sees unstored drift K and saves `held: true`; the bytes are put back."""
    starter = bind()
    assert starter.snapshot("before").snapshot.status == "written"
    server = bind()
    calls = persist_fails_for(monkeypatch, server)
    assert server.snapshot("after").snapshot.status == "written"
    assert calls == [1, 1, 1] and server._unsaved is True
    hook_sees_unstored_drift(monkeypatch, box)
    return server, calls


# ------------------------------------------------- N1: F1 is closed in `_restore` only. A frame whose save is
# pending skips `_restore`, so it still rewrites a removed saved state with its own `held: false`.
# Contract line 206: "... and neither does putting the bytes back or removing the saved state."

@pytest.mark.parametrize("removed", [False, True], ids=["control-not-removed", "removed"])
def test_n1_removed_state_is_rewritten_as_not_held_by_a_frame_with_a_pending_save(home, monkeypatch, removed):
    box = scans(monkeypatch, manifest(J))
    server, calls = server_with_pending_save(monkeypatch, box)
    if removed:
        server._state_path().unlink()                        # the person removes the saved state
    assert server.snapshot("after").snapshot.status == "written"
    assert len(calls) == 3                                   # the fourth _persist ran the real code
    later = bind()
    assert (server.learning_allowed(), later.learning_allowed()) == (False, False), (
        "removing the saved state lifted the session's unstored-drift hold through a frame with a pending save")



# ------------------------------------------------- N2: the save now takes the session writer gate with no record or
# run check, so it creates `workflow/<project>/sessions/<session>writer.lock` (and the folders above it) where the
# frame's other calls create nothing: with the record off, and after the project's record was deleted.
# Storage policy: "While the record is off, G6 adds nothing to any part of the record"; frame contract lines 120-121:
# "Record off reads nothing; an absent bound run takes no gate and creates nothing."

def files(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")) if root.exists() else []


@pytest.mark.parametrize("case", ["control-record-off-other-calls", "record-off-snapshot",
                                  "control-project-deleted-other-calls", "project-deleted-snapshot"])
def test_n2_a_save_adds_nothing_to_an_off_or_deleted_record(home, monkeypatch, case):
    import shutil
    from g6.harness.workflow import adapters, record
    from g6.harness.workflow_boundary import EventBoundary
    scans(monkeypatch, manifest(J))
    module = sf()
    if case.startswith("project-deleted") or case.startswith("control-project-deleted"):
        frame = bind()
        root = frame._boundary.record.root
        for name in ("tasks", "sessions"):                   # what project deletion removes (receipts stay)
            shutil.rmtree(root / name, ignore_errors=True)
    else:
        monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
        assert module.bind("HOST-FU2", TREE, "TASK-FU2", "base", client="codex", phase="repair",
                           attachments=()) is None
        project, task = adapters.identities(TREE, "TASK-FU2")
        session = __import__("hashlib").sha256(b"HOST-FU2").hexdigest()
        # Trusted bootstrap may construct a Frame directly (contract line 171).
        frame = module.Frame(EventBoundary(record.ProjectRecord(project), task, "0" * 32, session, "repair"), TREE,
                             "TASK-FU2", client="codex", attachments=())
        root = frame._boundary.record.root
    before = files(root)
    if case.endswith("snapshot"):
        frame.snapshot("before")
    else:
        frame.open()
        frame.hook("stop")
        frame.bind_state(H, H, H, "candidate")
        frame.close()
        frame._events()
    added = sorted(set(files(root)) - set(before))
    assert added == [], f"the frame added {added} to an {'off' if 'off' in case else 'deleted'} record"


# ------------------------------------------------- N3: a read OS error at the state file's lstat is not "left
# pending". At `os.path.lexists` it reads as a missing file (not held), so a frame with a pending save writes
# `held: false` over a saved true; at `plain_file` it becomes `PathRefused`, reads as held, and that attempt writes.
# Contract lines 227-228: "lock or read OS errors leave the save pending."

def lstat_fault(monkeypatch, frame, site):
    """One PermissionError from the lstat of the state file made by `site` ('lexists' or 'plain_file'), only while
    the frame's `_saved_held` runs."""
    import sys
    real_lstat, real_read = os.lstat, frame._saved_held
    target = os.fspath(frame._state_path())
    state = {"armed": False, "fired": 0, "sites": []}

    def lstat(path, *args, **kwargs):
        if state["armed"] and os.fspath(path) == target:
            caller = sys._getframe(1).f_code.co_name
            state["sites"].append(caller)
            if caller == site and not state["fired"]:
                state["fired"] += 1
                raise PermissionError(13, "simulated transient access failure")
        return real_lstat(path, *args, **kwargs)

    def read():
        state["armed"] = True
        try:
            return real_read()
        finally:
            state["armed"] = False

    monkeypatch.setattr(os, "lstat", lstat)
    monkeypatch.setattr(frame, "_saved_held", read)
    return state


@pytest.mark.parametrize("fault", ["control-no-fault", "lstat-at-lexists"])
def test_n3a_lstat_error_reads_as_missing_and_clears_the_saved_hold(home, monkeypatch, fault):
    box = scans(monkeypatch, manifest(J))
    server, _ = server_with_pending_save(monkeypatch, box)
    # LEAD NOTE 2026-12-01 (ruling N3): the repair replaced the `os.path.lexists` check with `os.lstat` inside
    # `_read_state`, so the fault site is `_read_state`; the node's assertions below are unchanged.
    state = lstat_fault(monkeypatch, server, "_read_state" if fault != "control-no-fault" else "none")
    assert server.snapshot("after").snapshot.status == "written"
    assert "_read_state" in state["sites"], f"fixture: _read_state did not lstat the state file ({state['sites']})"
    assert state["fired"] == (0 if fault == "control-no-fault" else 1), "fixture: the lstat fault did not fire"
    assert saved(server)["held"] is True, "a read OS error let a frame write `held: false` over a saved hold"
    assert bind().learning_allowed() is False


def open_fault(monkeypatch, frame):
    real_open, real_read = Path.open, frame._saved_held
    target = frame._state_path()
    state = {"armed": False, "fired": 0}

    def opened(self, *args, **kwargs):
        if state["armed"] and self == target and not state["fired"]:
            state["fired"] += 1
            raise PermissionError(32, "simulated sharing violation")
        return real_open(self, *args, **kwargs)

    def read():
        state["armed"] = True
        try:
            return real_read()
        finally:
            state["armed"] = False

    monkeypatch.setattr(Path, "open", opened)
    monkeypatch.setattr(frame, "_saved_held", read)
    return state


@pytest.mark.parametrize("fault", ["control-open-error", "lstat-at-plain-file"])
def test_n3b_a_read_os_error_leaves_the_save_pending(home, monkeypatch, fault):
    box = scans(monkeypatch, manifest(J))
    server, _ = server_with_pending_save(monkeypatch, box)
    state = lstat_fault(monkeypatch, server, "plain_file") if fault != "control-open-error" else open_fault(
        monkeypatch, server)
    attempts, real_persist = [], type(server)._persist

    def counted(self):
        if self is server:
            attempts.append(1)
        return real_persist(self)

    monkeypatch.setattr(type(server), "_persist", counted)
    monkeypatch.setattr(sf().time, "sleep", lambda seconds: None)
    assert server.snapshot("after").snapshot.status == "written"
    assert state["fired"] == 1, "fixture: the read fault did not fire"
    if fault == "lstat-at-plain-file":
        # LEAD NOTE 2026-12-01 (ruling N3): a file status G6 refuses or cannot read (`plain_file`'s PathRefused)
        # reads as held, as contract lines 227-228 now state; that attempt writes, and the saved hold stays held.
        assert len(attempts) == 1, f"the stated exception: one attempt writes ({len(attempts)} attempt(s))"
        assert saved(server)["held"] is True, "a refused file status must read as held"
        return
    assert len(attempts) == 2, (f"the attempt that met a read OS error was not left pending "
                                f"({len(attempts)} attempt(s); it wrote the state)")

# ------------------------------------------------- Passing checks (observed sound at bd77f0ff)

def test_ok_real_writer_lock_makes_a_concurrent_hook_save_wait(home, monkeypatch):
    """Review 1's F2 interleave, with the real `_locked`: the hook's save starts while the server is inside its
    read-to-write window; the hook must wait for the gate, then merge and keep its hold."""
    box = scans(monkeypatch, manifest(J))
    starter = bind()
    assert starter.snapshot("before").snapshot.status == "written"
    server = bind()
    hook = bind()
    real_read, done, errors = server._saved_held, [], []

    def hook_drifts_with_monitor_off():
        try:
            os.environ["G6_PROTECTED_MONITOR"] = "off"
            box["value"] = manifest(K)
            seen = hook.snapshot("after")
            done.append(seen)
        except BaseException as exc:                        # pragma: no cover - reported below
            errors.append(exc)

    worker = threading.Thread(target=hook_drifts_with_monitor_off)

    def read_then_let_the_hook_in():
        value = real_read()
        worker.start()
        time.sleep(0.6)                                      # without the gate the hook saves inside this window
        return value

    monkeypatch.setattr(server, "_saved_held", read_then_let_the_hook_in)
    assert server.snapshot("after").snapshot.status == "written"
    worker.join(30)
    os.environ.pop("G6_PROTECTED_MONITOR", None)
    box["value"] = manifest(J)
    assert not errors and len(done) == 1
    assert done[0].snapshot.status == "off" and done[0].difference.kinds == ("bytes",)
    assert saved(server)["held"] is True, "a save of the same session overwrote the hold another process saved"
    assert bind().learning_allowed() is False


def test_ok_no_self_deadlock_on_the_writer_gate(home, monkeypatch):
    scans(monkeypatch, manifest(J))
    frame = bind()
    for moment in ("before", "after", "pre_learning", "after"):
        started = time.monotonic()
        result = frame.snapshot(moment)
        assert time.monotonic() - started < 3.0, f"{moment} took too long (a lock wait?)"
        assert result.snapshot.status in ("written", "duplicate") and frame._unsaved is False
    assert frame.learning_allowed() is True


def test_ok_f1_first_before_with_failed_save_then_saves_and_learns(home, monkeypatch):
    # A baseline whose file was never written is a pending save, not a vanished state: F1 must not hold it.
    scans(monkeypatch, manifest(J))
    frame = bind()
    calls = persist_fails_for(monkeypatch, frame)
    assert frame.snapshot("before").snapshot.status == "written"
    assert calls == [1, 1, 1] and frame._unsaved is True and not frame._state_path().exists()
    assert frame.snapshot("after").snapshot.status == "written" and frame._unsaved is False
    assert frame._state_valid is True and frame.learning_allowed() is True
    assert bind().learning_allowed() is True


def test_ok_f1_frame_bound_before_any_write_and_new_session_learn(home, monkeypatch):
    scans(monkeypatch, manifest(J))
    early = bind()                                           # bound before the session wrote anything
    assert early._baseline is None and early._state_valid is True
    assert early.snapshot("before").snapshot.status == "written"
    assert early.learning_allowed() is True
    other = bind(host="HOST-FU2-NEW")
    assert other.snapshot("before").snapshot.status == "written" and other.learning_allowed() is True


def test_ok_f1_later_process_rerunning_before_after_removal_stays_held(home, monkeypatch):
    box = scans(monkeypatch, manifest(J))
    starter = bind()
    assert starter.snapshot("before").snapshot.status == "written"
    hook_sees_unstored_drift(monkeypatch, box)
    starter._state_path().unlink()
    later = bind()
    later.snapshot("before")                                 # a new prompt hook takes `before` again
    assert later.learning_allowed() is False
    assert bind().learning_allowed() is False


def test_ok_f3_damaged_state_hold_is_lifted_only_by_a_new_host_session(home, monkeypatch):
    box = scans(monkeypatch, manifest(J))
    server, _ = server_with_pending_save(monkeypatch, box)
    path = server._state_path()
    body = json.loads(path.read_bytes())
    body["held"] = False
    body["extra"] = 1                                        # damaged: an extra field, `held` false
    path.write_text(json.dumps(body), encoding="utf-8")
    assert server.snapshot("after").snapshot.status == "written"
    assert saved(server)["held"] is True and set(saved(server)) == {"schema", "baseline", "previous", "held"}
    assert bind().learning_allowed() is False and bind(task="TASK-FU2-OTHER").learning_allowed() is False
    fresh = bind(host="HOST-FU2-NEW")
    assert fresh.snapshot("before").snapshot.status == "written" and fresh.learning_allowed() is True


def test_ok_f3_transient_non_os_fault_on_a_valid_file_is_saved_as_held(home, monkeypatch):
    # Observation for the wording of lines 216-218: a MemoryError while decoding a VALID saved state also sets the
    # sticky `held` (the ruling keeps "absorb non-OSError as held"); only a new host session lifts it.
    scans(monkeypatch, manifest(J))
    starter = bind()
    assert starter.snapshot("before").snapshot.status == "written"
    server = bind()
    server._unsaved = True                                   # a pending save: _persist runs without a restore
    real, fired = sf().json_value, []

    def once(raw, *args, **kwargs):
        if not fired:
            fired.append(1)
            raise MemoryError
        return real(raw, *args, **kwargs)

    monkeypatch.setattr(sf(), "json_value", once)
    assert server.snapshot("after").snapshot.status == "written" and fired == [1]
    monkeypatch.setattr(sf(), "json_value", real)
    assert saved(server)["held"] is True
    assert bind().learning_allowed() is False


def test_ok_unsaved_frame_writer_gate_wait_is_bounded(home, monkeypatch):
    """Observation: with the session writer gate held elsewhere, a frame with a pending save spends up to three lock
    waits (5 s each) in `_persist` on top of the record's own write wait."""
    from g6.harness.workflow import typed_writer
    scans(monkeypatch, manifest(J))
    frame = bind()
    assert frame.snapshot("before").snapshot.status == "written"
    frame._unsaved = True
    gate = typed_writer.session_path(frame._boundary.record, frame.session_id)
    gate = gate.with_name(frame.session_id + "writer")
    holding, release = threading.Event(), threading.Event()

    def hold():
        with typed_writer._locked(gate):
            holding.set()
            release.wait(60)

    worker = threading.Thread(target=hold)
    worker.start()
    assert holding.wait(10)
    try:
        started = time.monotonic()
        frame.snapshot("after")
        elapsed = time.monotonic() - started
    finally:
        release.set()
        worker.join(10)
    print(f"\nOBSERVED snapshot('after') with the writer gate held elsewhere: {elapsed:.2f} s; "
          f"unsaved={frame._unsaved}")
    assert frame._unsaved is True
    assert elapsed < 40
