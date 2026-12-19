# SPDX-License-Identifier: Apache-2.0
"""Adversarial review 4 of research-comp-fu3 (fu3 repair 3 correction: unreachable scratch stays pending).

Run: python tests/_review_rescompfu3r4/run_review.py REV
Faults use real OSError objects (or the real OS error itself); real file-system states where the question allows.
"""
from __future__ import annotations

import ctypes
import errno
import json
import os
from pathlib import Path
import shutil
import string
import threading

import pytest

WINDOWS = os.name == "nt"
DEAD = 4242
pytestmark = pytest.mark.skipif(not WINDOWS, reason="owner probe and file semantics are Windows-only here")

# Every Windows error this interpreter maps to ENOENT/ENOTDIR, plus non-absence errors a scratch entry can raise.
MAPPED = [w for w in range(16000) if OSError(None, "x", None, w).errno in (errno.ENOENT, errno.ENOTDIR)]
OTHER = [5, 21, 23, 32, 59, 64, 123, 303, 1005, 1117, 1222, 1231, 1920]
ABSENT = {2, 3}


@pytest.fixture
def home(monkeypatch, tmp_path):
    from g6.core import llm, registry
    from g6.mcp import catalogue

    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    result = tmp_path / "home"
    monkeypatch.setenv("G6_HOME", str(result))
    return result


@pytest.fixture
def dead_owner(monkeypatch):
    from g6.research import component
    real = component._process_start
    monkeypatch.setattr(component, "_process_start", lambda pid: None if pid == DEAD else real(pid))


def plant(home, index=0, files=1, pid=DEAD, start=None):
    run = home / "research" / "scratch" / f"{pid}-{start or 100 + index}-{index:032x}"
    run.mkdir(parents=True)
    for item in range(files):
        (run / f"f{item}.jsonl").write_text("{}\n", encoding="utf-8")
    return run


def doctor():
    from g6.cli.doctor import _research_cleanup
    return _research_cleanup()


def invoke(door, op, params):
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def assert_verdict(check, pending):
    assert check.status != "fail", check
    if pending:
        assert check.status == "warn" and f"{pending} unresolved" in check.detail, check
        assert "no abandoned" not in check.detail, check
    else:
        assert check.status == "ok" and "no abandoned" in check.detail, check


def forbid(*args, **kwargs):
    raise AssertionError("unreadable entry reached deletion, recheck or retry wait")


def _free_drive():
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    free = [c for i, c in enumerate(string.ascii_uppercase) if i > 2 and not mask >> i & 1]
    if not free:
        pytest.skip("fixture: no unused drive letter")
    return free[-1]


# ---------------------------------------------------------------- (a) the absence classifier, all mapped classes

def test_mapped_classes_are_what_the_classifier_assumes():
    """The matrix below covers every winerror this Python maps to ENOENT/ENOTDIR."""
    assert set(MAPPED) == {2, 3, 15, 18, 53, 67, 161, 206, 267}, MAPPED


@pytest.mark.parametrize("winerror", MAPPED + OTHER + [None])
def test_failed_removal_recheck_classifier(home, dead_owner, monkeypatch, winerror):
    from g6.research import component
    run = plant(home)
    real_lstat = os.lstat
    removing, slept = [], []

    def denied(path, *args, **kwargs):
        removing.append(path)
        raise PermissionError(errno.EACCES, "denied")

    def observed(path, *args, **kwargs):
        if removing and Path(path) == run:
            if winerror is None:
                raise FileNotFoundError(errno.ENOENT, "gone")
            raise OSError(None, "observation", str(path), winerror)
        return real_lstat(path, *args, **kwargs)

    absent = winerror is None or winerror in ABSENT
    with monkeypatch.context() as fault:
        fault.setattr(shutil, "rmtree", denied)
        fault.setattr(os, "lstat", observed)
        fault.setattr(component.time, "sleep", slept.append)
        result = component._sweep_research_scratch(run.parent)
        waited = sum(slept)
        removing.clear()
        check = doctor()
    assert result == (0, 0 if absent else 1), (winerror, result)
    assert_verdict(check, 0 if absent else 1)
    assert waited <= 1.0 + 1e-9  # one sweep's sleeps (real clock, so the 11-attempt cap binds)
    assert (run / "f0.jsonl").exists()


@pytest.mark.parametrize("winerror", MAPPED + OTHER + [None])
@pytest.mark.parametrize("owner", ["dead", "live", "unknown"])
def test_unreadable_after_iterdir_classifier(home, monkeypatch, winerror, owner):
    from g6.research import component
    run = plant(home)
    real_lstat = Path.lstat

    def unreadable(self, *args, **kwargs):
        if self == run:
            if winerror is None:
                raise FileNotFoundError(errno.ENOENT, "gone")
            raise OSError(None, "observation", str(self), winerror)
        return real_lstat(self, *args, **kwargs)

    def process_start(pid):
        if owner == "unknown":
            raise OSError("owner unreadable")
        return None if owner == "dead" else 100

    absent = winerror is None or winerror in ABSENT
    monkeypatch.setattr(component, "_process_start", process_start)
    with monkeypatch.context() as fault:
        fault.setattr(Path, "lstat", unreadable)
        fault.setattr(shutil, "rmtree", forbid)
        real_os_lstat = os.lstat
        fault.setattr(os, "lstat", lambda p, *a, **k: forbid() if Path(p) == run else real_os_lstat(p, *a, **k))
        fault.setattr(component.time, "sleep", forbid)
        result = component._sweep_research_scratch(run.parent)
        check = doctor()
    expected = 1 if owner == "dead" and not absent else 0
    assert result == (0, expected), (winerror, owner, result)
    assert_verdict(check, expected)
    assert (run / "f0.jsonl").exists()


@pytest.mark.parametrize("winerror", MAPPED + OTHER + [None])
@pytest.mark.parametrize("home_exists", [True, False])
def test_listing_classifier(home, dead_owner, monkeypatch, winerror, home_exists):
    from g6.research import component
    if home_exists:
        run = plant(home)
    folder = home / "research" / "scratch"
    real_iterdir = Path.iterdir

    def listed(path):
        if path == folder:
            if winerror is None:
                raise FileNotFoundError(errno.ENOENT, "gone")
            raise OSError(None, "listing", str(path), winerror)
        return real_iterdir(path)

    absent = winerror is None or winerror in ABSENT
    with monkeypatch.context() as fault:
        fault.setattr(Path, "iterdir", listed)
        fault.setattr(shutil, "rmtree", forbid)
        result = component._sweep_research_scratch(folder)
        check = doctor()
    assert result == (0, 0 if absent else 1), (winerror, result)
    assert_verdict(check, 0 if absent else 1)
    if home_exists:
        assert run.is_dir()


@pytest.mark.parametrize("failure", [ValueError, RuntimeError, MemoryError, NotADirectoryError, PermissionError])
def test_listing_non_absence_exceptions_warn(home, dead_owner, monkeypatch, failure):
    from g6.research import component
    folder = home / "research" / "scratch"
    real_iterdir = Path.iterdir

    def listed(path):
        if path == folder:
            raise failure("listing")
        return real_iterdir(path)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "iterdir", listed)
        assert component._sweep_research_scratch(folder) == (0, 1)
        assert_verdict(doctor(), 1)


def test_real_missing_folder_is_clean_before_home_exists(home, dead_owner):
    assert not home.exists()
    assert_verdict(doctor(), 0)


# Lead note (review 4 R4-1, ruled a release limit): strict xfail until the sweep stops reading winerror 3 as peer absence.
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="a dead research run on a drive that vanishes mid-sweep can be counted removed by a peer; "
    "doctor may say clean until the volume returns",
)
def test_real_vanished_drive_is_not_peer_absence(home, dead_owner, monkeypatch):
    """The OS itself reports a vanished drive letter (removed media, detached VHD, deleted SUBST) as winerror 3.

    The dead run is still on that volume; after a failed removal the recheck sees the drive gone.
    """
    from g6.research import component
    run = plant(home)
    letter = _free_drive()
    try:
        os.lstat(f"{letter}:\\" + str(run)[3:])
    except OSError as real:
        vanished = real
    assert vanished.winerror == 3 and isinstance(vanished, FileNotFoundError), vanished
    real_lstat = os.lstat
    removing = []

    def denied(path, *args, **kwargs):
        removing.append(path)
        raise PermissionError(errno.EACCES, "denied")

    def observed(path, *args, **kwargs):
        if removing and Path(path) == run:
            raise vanished
        return real_lstat(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(shutil, "rmtree", denied)
        fault.setattr(os, "lstat", observed)
        fault.setattr(component.time, "sleep", lambda s: None)
        result = component._sweep_research_scratch(run.parent)
    assert run.is_dir()
    assert result == (0, 1), f"dead run on a vanished drive counted removed by a peer: {result}"


# ---------------------------------------------------------------- (b) unreadable entries: real reparse, stops

def test_unreadable_dead_junction_is_pending_and_never_followed(home, dead_owner, tmp_path, monkeypatch):
    import _winapi
    from g6.research import component
    folder = home / "research" / "scratch"
    folder.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep", encoding="utf-8")
    link = folder / f"{DEAD}-100-{0:032x}"
    _winapi.CreateJunction(str(outside), str(link))
    real_lstat = Path.lstat

    def unreadable(self, *args, **kwargs):
        if self == link:
            raise PermissionError(errno.EACCES, "unreadable")
        return real_lstat(self, *args, **kwargs)

    try:
        with monkeypatch.context() as fault:
            fault.setattr(Path, "lstat", unreadable)
            fault.setattr(shutil, "rmtree", forbid)
            fault.setattr(os, "lstat", forbid)
            assert component._sweep_research_scratch(folder) == (0, 1)
        assert (outside / "keep.txt").read_text(encoding="utf-8") == "keep"
        assert component._sweep_research_scratch(folder) == (0, 0)  # readable junction: skipped, not deleted
        assert (outside / "keep.txt").read_text(encoding="utf-8") == "keep"
    finally:
        os.rmdir(link)


@pytest.mark.parametrize("stop", [KeyboardInterrupt, SystemExit])
def test_stop_from_unreadable_lstat_escapes_untouched(home, dead_owner, monkeypatch, stop):
    from g6.research import component
    run = plant(home)
    real_lstat = Path.lstat

    def stopped(self, *args, **kwargs):
        if self == run:
            raise stop()
        return real_lstat(self, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "lstat", stopped)
        fault.setattr(shutil, "rmtree", forbid)
        with pytest.raises(stop):
            component._sweep_research_scratch(run.parent)
    assert (run / "f0.jsonl").exists()


def test_unreadable_dead_entries_with_failed_removals_share_one_deadline(home, dead_owner, monkeypatch):
    from g6.research import component
    runs = [plant(home, index) for index in range(20)]
    unreadable_runs = set(runs[::2])
    real_lstat, real_path_lstat = os.lstat, Path.lstat
    clock, rechecks = [0.0], {}

    def path_lstat(self, *args, **kwargs):
        if self in unreadable_runs:
            raise OSError(None, "unreachable", str(self), 53)
        return real_path_lstat(self, *args, **kwargs)

    def recheck(path, *args, **kwargs):
        if Path(path) in runs:
            rechecks[Path(path)] = rechecks.get(Path(path), 0) + 1
        return real_lstat(path, *args, **kwargs)

    def denied(path, *args, **kwargs):
        assert Path(path) not in unreadable_runs, "unreadable entry reached deletion"
        raise PermissionError(errno.EACCES, "denied")

    with monkeypatch.context() as fault:
        fault.setattr(Path, "lstat", path_lstat)
        fault.setattr(os, "lstat", recheck)
        fault.setattr(shutil, "rmtree", denied)
        fault.setattr(component.time, "monotonic", lambda: clock[0])
        fault.setattr(component.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
        assert component._sweep_research_scratch(runs[0].parent) == (0, 20)
    assert not set(rechecks) & unreadable_runs
    assert max(rechecks.values()) <= 11 and clock[0] <= 1.0 + 1e-9, (rechecks, clock)
    assert all(run.is_dir() for run in runs)


# ---------------------------------------------------------------- (c) real listing failure (ACL on own fixture)

def _set_dacl(path, sddl):
    from ctypes import wintypes
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    advapi.SetFileSecurityW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p]
    descriptor = ctypes.c_void_p()
    if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(descriptor), None):
        pytest.skip(f"fixture: SDDL failed {ctypes.get_last_error()}")
    try:
        if not advapi.SetFileSecurityW(str(path), 4, descriptor):
            pytest.skip(f"fixture: SetFileSecurity failed {ctypes.get_last_error()}")
    finally:
        ctypes.windll.kernel32.LocalFree(descriptor)


def test_real_unlistable_scratch_warns_and_never_blocks(home, dead_owner):
    run = plant(home)
    folder = run.parent
    _set_dacl(folder, "D:P(D;;0x1;;;WD)(A;OICI;FA;;;WD)")  # deny list-directory only, on this fixture
    try:
        with pytest.raises(PermissionError):
            os.listdir(folder)
        check = doctor()
        assert_verdict(check, 1)
        for door in ("python", "mcp"):
            text = invoke(door, "echa_example", {})["result"]["ledger_jsonl"]
            reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
            assert reply["ok"] and reply["result"]["completion_state"] == "qualified-draft", reply
    finally:
        _set_dacl(folder, "D:(A;OICI;FA;;;WD)")
    assert run.is_dir()
    assert doctor().status == "warn" and not run.exists()


# ---------------------------------------------------------------- (d) peers at statement boundaries; live owner

@pytest.mark.parametrize("boundary", ["after_iterdir", "after_lstat", "after_owner", "inside_rmtree"])
def test_peer_removal_at_each_boundary_is_never_pending(home, dead_owner, monkeypatch, boundary):
    from g6.research import component
    run = plant(home, files=3)
    real_rmtree, real_iterdir, real_lstat = shutil.rmtree, Path.iterdir, Path.lstat
    real_start = component._process_start
    peer = lambda: real_rmtree(run) if run.exists() else None  # noqa: E731

    def listed(path):
        entries = list(real_iterdir(path))
        if boundary == "after_iterdir":
            peer()
        return iter(entries)

    def lstat(self, *args, **kwargs):
        found = real_lstat(self, *args, **kwargs)
        if boundary == "after_lstat" and self == run:
            peer()
        return found

    def start(pid):
        found = real_start(pid)
        if boundary == "after_owner" and pid == DEAD:
            peer()
        return found

    def rmtree(path, *args, **kwargs):
        if boundary == "inside_rmtree":
            os.unlink(Path(path) / "f0.jsonl")
            peer()
        return real_rmtree(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "iterdir", listed)
        fault.setattr(Path, "lstat", lstat)
        fault.setattr(component, "_process_start", start)
        fault.setattr(shutil, "rmtree", rmtree)
        result = component._sweep_research_scratch(run.parent)
    assert result[1] == 0, (boundary, result)
    assert not run.exists()


def test_racing_sweepers_spare_a_live_owner_and_count_no_peer_failure(home, dead_owner):
    from g6.research import component
    start = component._process_start(os.getpid())
    live = plant(home, 999, files=2, pid=os.getpid(), start=start)
    for index in range(80):
        run = plant(home, index, files=3)
        (run / "d").mkdir()
        (run / "d" / "x.txt").write_text("x", encoding="utf-8")
    folder = live.parent
    barrier = threading.Barrier(5)
    results, checks, errors = [], [], []

    def sweep(index):
        try:
            barrier.wait(10)
            if index == 0:
                checks.append(doctor())
            else:
                results.append(component._sweep_research_scratch(folder))
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=sweep, args=(index,)) for index in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert not any(thread.is_alive() for thread in threads)
    assert not errors, errors
    assert [p.name for p in folder.iterdir()] == [live.name]
    assert (live / "f1.jsonl").exists()
    assert all(pending == 0 for _, pending in results), results
    assert all(check.status != "fail" and "unresolved" not in check.detail for check in checks), checks


# ---------------------------------------------------------------- (e) doctor forms for listing pending

def test_doctor_listing_pending_text_and_structured_forms(home, dead_owner, monkeypatch):
    from g6.cli.doctor import render, report
    folder = home / "research" / "scratch"
    real_iterdir = Path.iterdir

    def listed(path):
        if path == folder:
            raise OSError(None, "listing", str(path), 53)
        return real_iterdir(path)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "iterdir", listed)
        check = doctor()
    structured = report([check])
    assert structured["status"] == "warn" and structured["checks"][0]["status"] == "warn"
    assert "G6_E_RESEARCH_CLEANUP_FAILED" in structured["checks"][0]["detail"]
    text = render([check])
    assert text.startswith("[warn] research cleanup:") and "[FAIL]" not in text and "G6 is ready." not in text
    assert str(home) not in json.dumps(structured) and str(home) not in text
