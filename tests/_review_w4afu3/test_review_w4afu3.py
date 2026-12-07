# Review 3 of the W4a follow-up (cb145836). Self-contained: temporary G6_HOME only, no real scan (Frame._scan is
# replaced by a fixed manifest). No model, no network, no host program.
import importlib
import json
import os
import sys
import time
from pathlib import Path

import pytest

H = "a" * 64
J = "b" * 64
K = "c" * 64
TREE = Path(__file__).resolve().parents[2]
CONTRACT = TREE / "docs" / "product_global_specs" / "w4_frame_contract.md"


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


def bind(host="HOST-FU3", task="TASK-FU3"):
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


def hook_sees_unstored_drift(monkeypatch, box):
    hook = bind()
    box["value"] = manifest(K)
    restore = fail_next_snapshot_write(monkeypatch)
    seen = hook.snapshot("after")
    restore()
    assert seen.snapshot.status == "missing" and seen.difference.kinds == ("bytes",)
    assert saved(hook)["held"] is True
    box["value"] = manifest(J)
    return hook


def server_with_pending_save(monkeypatch, box):
    starter = bind()
    assert starter.snapshot("before").snapshot.status == "written"
    server = bind()
    calls = persist_fails_for(monkeypatch, server)
    assert server.snapshot("after").snapshot.status == "written"
    assert calls == [1, 1, 1] and server._unsaved is True and server._seen_state is True
    hook_sees_unstored_drift(monkeypatch, box)
    return server


def count_persist(monkeypatch, frame):
    attempts, real = [], type(frame)._persist

    def counted(self):
        if self is frame:
            attempts.append(1)
        return real(self)

    monkeypatch.setattr(type(frame), "_persist", counted)
    return attempts


# ------------------------------------------------- P1: N1 remembers removal only in a frame that saw or wrote the
# state. A frame whose save has been pending since BEFORE the state first existed never saw it, so after the person
# removes the state it reads "missing" as not held and writes `held: false` with its own valid first-before anchor.
# Contract line 206: "... and neither does putting the bytes back or removing the saved state."

@pytest.mark.parametrize("removed", [False, True], ids=["control-not-removed", "removed"])
def test_p1_removal_lifts_a_hold_through_a_pending_frame_that_never_saw_the_state(home, monkeypatch, removed):
    box = scans(monkeypatch, manifest(J))
    server = bind()                                          # bound before anything was saved
    server_calls = persist_fails_for(monkeypatch, server)
    assert server.snapshot("before").snapshot.status == "written"     # the session's first before (the baseline)
    assert server_calls == [1, 1, 1] and server._unsaved is True and not server._state_path().exists()
    hook = bind()                                            # no saved state yet: it takes its own before
    hook_calls = persist_fails_for(monkeypatch, hook)
    assert hook.snapshot("before").snapshot.status == "written"
    assert hook_calls == [1, 1, 1] and hook._unsaved is True
    box["value"] = manifest(K)                               # drift; the hook's snapshot write fails
    restore = fail_next_snapshot_write(monkeypatch)
    seen = hook.snapshot("after")
    restore()
    assert seen.snapshot.status == "missing" and seen.difference.kinds == ("bytes",)
    assert saved(hook)["held"] is True and hook._unsaved is False
    box["value"] = manifest(J)                               # the bytes are put back
    if removed:
        hook._state_path().unlink()                          # the person removes the saved state
    assert server._seen_state is False
    assert server.snapshot("after").snapshot.status == "written" and server._unsaved is False
    later = bind()
    # LEAD NOTE 2026-12-02 (ruling P1): stated as a Limit, not changed in code; the removed case pins the stated
    # behaviour and the Limit's words, the control keeps the hold.
    observed = (server.learning_allowed(), later.learning_allowed())
    if removed:
        contract = " ".join((Path(__file__).resolve().parents[2] / "docs" / "product_global_specs"
                             / "w4_frame_contract.md").read_text(encoding="utf-8").split())
        assert ("Limit: a process whose save has failed since before the saved state first existed reads a removed "
                "saved state as not held") in contract
        assert observed == (True, True), observed
    else:
        assert observed == (False, False), observed


# ------------------------------------------------- P2: contract lines 227-229, "lock or read OS errors leave the
# save pending, except a file status G6 refuses or cannot read, which reads as held". `_persist` checks the state
# path with `plain()` BEFORE the gate: a refused file there (a hard link) or an lstat error inside that check raises
# `RecordUnreadable` (not an OSError), so the save is abandoned after one attempt and left pending; nothing reads
# as held and nothing is written. Only a status error inside the locked read reads as held.

def lstat_fault_at(monkeypatch, frame, caller_of_plain_file):
    """One PermissionError from the lstat `plain_file` makes on the state file, when `plain_file` was called by
    `caller_of_plain_file` ('plain' before the gate, '_read_state' inside it)."""
    real_lstat = os.lstat
    target = os.fspath(frame._state_path())
    state = {"fired": 0, "seen": []}

    def lstat(path, *args, **kwargs):
        if os.fspath(path) == target and sys._getframe(1).f_code.co_name == "plain_file":
            caller = sys._getframe(2).f_code.co_name
            state["seen"].append(caller)
            if caller == caller_of_plain_file and not state["fired"]:
                state["fired"] += 1
                raise PermissionError(13, "simulated transient access failure")
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", lstat)
    return state


@pytest.mark.parametrize("case", ["control-status-error-inside-the-gate", "hard-link", "status-error-before-the-gate"])
def test_p2_a_refused_or_unreadable_file_status_reads_as_held(home, tmp_path, monkeypatch, case):
    box = scans(monkeypatch, manifest(J))
    server = server_with_pending_save(monkeypatch, box)
    path = server._state_path()
    before = path.read_bytes()
    state = None
    if case == "hard-link":
        os.link(path, tmp_path / "second-name.json")         # the state file now has two names: G6 refuses it
        assert os.stat(path).st_nlink == 2, "fixture: the hard link was not made"
    else:
        state = lstat_fault_at(monkeypatch, server,
                               "_read_state" if case.startswith("control") else "plain")
    monkeypatch.setattr(sf().time, "sleep", lambda seconds: None)
    attempts = count_persist(monkeypatch, server)
    assert server.snapshot("after").snapshot.status == "written"
    if state is not None:
        assert state["fired"] == 1, f"fixture: the status fault did not fire ({state['seen']})"
    # LEAD NOTE 2026-12-02 (ruling P2): the contract now says a refused file, or a status error in the check before the
    # lock, leaves the save pending without a retry; only a status error once the lock is held reads as held.
    if not case.startswith("control"):
        assert (len(attempts), server._unsaved) == (1, True), (len(attempts), server._unsaved)
        assert path.read_bytes() == before
        return
    assert (len(attempts), server._unsaved) == (1, False), (
        f"a {case} status left the save pending ({len(attempts)} attempt(s), nothing written: "
        f"{path.read_bytes() == before}) instead of reading as held")
    assert saved(server)["held"] is True


# ------------------------------------------------- P3: contract lines 233-234, "A snapshot under contention can
# take about 20 s." The writer gate is taken by the restore's read and by each record write as well as by each save
# attempt. A modelled clock (each gate wait charged, nothing slept): the restore, the snapshot write and the breach
# write each get the gate just before its 5 s deadline, then the three save attempts time out.

def test_p3_one_contended_snapshot_waits_about_30_s_on_the_writer_gate(home, monkeypatch):
    from g6.harness.workflow import typed_writer
    box = scans(monkeypatch, manifest(J))
    frame = bind()
    assert frame.snapshot("before").snapshot.status == "written" and frame._unsaved is False
    box["value"] = manifest(K)
    real = typed_writer._locked
    clock = {"waited": 0.0, "callers": []}

    class Contended:
        def __init__(self, path):
            self.path, self.caller, self.inner = path, sys._getframe(1).f_code.co_name, None

        def __enter__(self):
            if self.path.name == frame.session_id + "writer":
                self.caller and clock["callers"].append(self.caller)
                if self.caller == "_persist":
                    clock["waited"] += 5.0
                    raise TimeoutError("record lock wait expired")
                clock["waited"] += 4.99
            self.inner = real(self.path)
            return self.inner.__enter__()

        def __exit__(self, *exc):
            return self.inner.__exit__(*exc)

    monkeypatch.setattr(typed_writer, "_locked", Contended)
    started = time.monotonic()
    seen = frame.snapshot("after")
    total = time.monotonic() - started + clock["waited"]
    assert seen.snapshot.status == "written" and seen.breach is not None, "fixture: no recorded drift"
    assert clock["callers"].count("_persist") == 3 and frame._unsaved is True
    print(f"\nOBSERVED gate takers {clock['callers']}; modelled wait {clock['waited']:.2f} s, total {total:.2f} s")
    # LEAD NOTE 2026-12-02 (ruling P3): the contract now says about 30 s (up to six writer-gate waits of 5 s each).
    assert total <= 35.0, f"one contended snapshot waited {total:.1f} s, more than about 30 s"


def test_p3_control_contract_states_the_wait():
    text = " ".join(CONTRACT.read_text(encoding="utf-8").split())
    assert "each save attempt can also wait up to the session writer gate's 5 s timeout" in text


# ------------------------------------------------- Observations for the read-closely questions (expected green)

def test_ok_n1_clean_state_removed_on_purpose_holds_until_a_new_host_session(home, monkeypatch):
    """No drift ever. The person removes the saved state: the live frame, a frame with a pending save and a later
    process of the same host session are all held; a new host session learns (line 206's way out)."""
    scans(monkeypatch, manifest(J))
    # The stated 5 s reuse window (contract line 256) would answer the live frame's second call from memory; this
    # observation is about the state file, so the window is closed here.
    monkeypatch.setattr(sf(), "PRE_LEARNING_REUSE_SECONDS", 0.0)
    starter = bind()
    assert starter.snapshot("before").snapshot.status == "written"
    live, pending = bind(), bind()
    calls = persist_fails_for(monkeypatch, pending)
    assert pending.snapshot("after").snapshot.status == "written" and calls == [1, 1, 1] and pending._unsaved
    assert live.learning_allowed() is True and saved(live)["held"] is False
    live._state_path().unlink()
    assert pending.snapshot("after").snapshot.status == "written" and pending._unsaved is False
    assert saved(pending)["held"] is True                    # N1: the removal is written back as a hold
    assert (live.learning_allowed(), pending.learning_allowed(), bind().learning_allowed()) == (False, False, False)
    fresh = bind(host="HOST-FU3-NEW")
    assert fresh.snapshot("before").snapshot.status == "written" and fresh.learning_allowed() is True


def test_ok_n3_persistent_status_error_is_bounded_and_never_written(home, monkeypatch):
    box = scans(monkeypatch, manifest(J))
    server = server_with_pending_save(monkeypatch, box)
    path = server._state_path()
    before = path.read_bytes()
    real_lstat, target = os.lstat, os.fspath(path)

    def lstat(candidate, *args, **kwargs):
        if os.fspath(candidate) == target and sys._getframe(1).f_code.co_name == "_read_state":
            raise PermissionError(13, "simulated lasting access failure")
        return real_lstat(candidate, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", lstat)
    attempts = count_persist(monkeypatch, server)
    started = time.monotonic()
    for _ in range(2):
        assert server.snapshot("after").snapshot.status == "written"
    assert len(attempts) == 6 and server._unsaved is True and path.read_bytes() == before
    assert time.monotonic() - started < 10
    assert server.learning_allowed() is False and len(attempts) == 9
    monkeypatch.setattr(os, "lstat", real_lstat)
    assert bind().learning_allowed() is False


def test_ok_n2_guard_leaves_a_bound_frame_saving(home, monkeypatch):
    scans(monkeypatch, manifest(J))
    frame = bind()
    for moment in ("before", "after"):
        assert frame.snapshot(moment).snapshot.status in ("written", "duplicate") and frame._unsaved is False
    assert frame.learning_allowed() is True
