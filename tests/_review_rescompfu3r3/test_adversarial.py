# SPDX-License-Identifier: Apache-2.0
"""Adversarial review 3 of research-comp-fu3 (fu3 repair 3: pending dead-run cleanup, F2 diagnostics).

Run: python tests/_review_rescompfu3r3/run_review.py REV
Real file-system states (held handles, legacy delete-pending, junctions) wherever the question allows.
"""
from __future__ import annotations

import asyncio
import ctypes
import errno
import json
import logging
import os
from pathlib import Path
import shutil
import threading
import time

import pytest

WINDOWS = os.name == "nt"
DEAD = 4242
pytestmark = pytest.mark.skipif(not WINDOWS, reason="owner probe and file semantics are Windows-only here")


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


def invoke(door, op, params):
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def plant(home, index=0, files=1):
    run = home / "research" / "scratch" / f"{DEAD}-{100 + index}-{index:032x}"
    run.mkdir(parents=True)
    for item in range(files):
        (run / f"f{item}.jsonl").write_text("{}\n", encoding="utf-8")
    return run


def doctor():
    from g6.cli.doctor import _research_cleanup
    return _research_cleanup()


# ---------------------------------------------------------------- (b) errno classification

@pytest.mark.parametrize("winerror", [53, 67, 15], ids=["BAD_NETPATH", "BAD_NET_NAME", "INVALID_DRIVE"])
def test_unreachable_storage_enoent_is_not_absence(home, monkeypatch, dead_owner, winerror):
    """Python maps several 'cannot reach' Windows errors to ENOENT; the run is still there."""
    run = plant(home)
    real_lstat = os.lstat
    removing = []

    def lost(path, *args, **kwargs):
        removing.append(path)
        raise OSError(None, "The specified network name is no longer available", str(path), 64)

    def unreachable(path, *args, **kwargs):
        if removing and Path(path) == run:
            raise OSError(None, "storage unreachable", str(path), winerror)
        return real_lstat(path, *args, **kwargs)

    assert OSError(None, "x", "p", winerror).errno == errno.ENOENT  # the fixture reaches the errno branch
    with monkeypatch.context() as fault:
        fault.setattr(shutil, "rmtree", lost)
        fault.setattr(os, "lstat", unreachable)
        check = doctor()
    assert removing, "doctor never attempted the dead run"
    assert run.is_dir() and (run / "f0.jsonl").exists()
    assert check.status != "ok" and "no abandoned" not in check.detail, (
        f"dead run still present but doctor reports it clean: {check.status}: {check.detail}")


# ---------------------------------------------------------------- (a) real pending states

def test_real_held_file_is_pending_then_a_later_sweep_resolves_it(home, dead_owner):
    run = plant(home)
    handle = open(run / "f0.jsonl", "rb")  # CRT open does not share delete: a real WinError 32
    try:
        first = doctor()
        assert run.is_dir()
        assert first.status == "warn" and "pending" in first.detail and "1 unresolved" in first.detail, first
        again = doctor()
        assert again.status == "warn" and "1 unresolved" in again.detail, again
    finally:
        handle.close()
    resolved = doctor()
    assert not run.exists()
    assert resolved.status == "warn" and "swept 1" in resolved.detail, resolved
    assert doctor().status == "ok"


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_real_held_file_never_blocks_research_and_wait_is_bounded(home, dead_owner, door):
    runs = [plant(home, index) for index in range(25)]
    handles = [open(run / "f0.jsonl", "rb") for run in runs]
    try:
        text = invoke(door, "echa_example", {})["result"]["ledger_jsonl"]
        began = time.monotonic()
        reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
        spent = time.monotonic() - began
        assert reply["ok"] and reply["result"]["completion_state"] == "qualified-draft", reply
        assert spent < 3.0, f"25 pending runs took {spent:.2f}s"
        began = time.monotonic()
        check = doctor()
        spent = time.monotonic() - began
        assert check.status == "warn" and "25 unresolved" in check.detail, check
        assert spent < 3.0, f"doctor took {spent:.2f}s"
    finally:
        for handle in handles:
            handle.close()


def _legacy_delete_pending(path):
    """Open path with DELETE and set legacy (non-POSIX) delete disposition; the name stays until close."""
    from ctypes import wintypes
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    api.CreateFileW.restype = wintypes.HANDLE
    api.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    api.SetFileInformationByHandle.restype = wintypes.BOOL
    api.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = api.CreateFileW(str(path), 0x00010000 | 0x80, 7, None, 3, 0x02000000, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        pytest.skip(f"fixture: CreateFileW failed {ctypes.get_last_error()}")
    flag = ctypes.c_ubyte(1)
    if not api.SetFileInformationByHandle(handle, 4, ctypes.byref(flag), 1):
        error = ctypes.get_last_error()
        api.CloseHandle(handle)
        pytest.skip(f"fixture: FileDispositionInfo failed {error}")
    return lambda: api.CloseHandle(handle)


def test_real_persisting_delete_pending_dir_is_warning(home, dead_owner):
    run = plant(home, files=0)
    release = _legacy_delete_pending(run)
    try:
        assert run.name in os.listdir(run.parent), "fixture: not delete-pending"
        check = doctor()
        assert check.status == "warn" and "1 unresolved" in check.detail, check
    finally:
        release()
    assert run.name not in os.listdir(run.parent)
    assert doctor().status == "ok"


def test_real_delete_pending_released_during_recheck_is_peer_absence(home, dead_owner):
    run = plant(home, files=0)
    release = _legacy_delete_pending(run)
    assert run.name in os.listdir(run.parent), "fixture: not delete-pending"
    timer = threading.Timer(0.3, release)
    timer.start()
    try:
        check = doctor()
    finally:
        timer.join(5)
    assert run.name not in os.listdir(run.parent)
    assert check.status in ("ok", "warn") and "unresolved" not in check.detail, check


# ---------------------------------------------------------------- (b) recheck never follows a reparse point

def test_recheck_on_swapped_junction_does_not_follow_or_delete(home, dead_owner, tmp_path, monkeypatch):
    import _winapi
    run = plant(home)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep", encoding="utf-8")
    real_rmtree = shutil.rmtree
    swapped = []

    def swap(path, *args, **kwargs):
        if Path(path) == run and not swapped:
            os.rename(run, tmp_path / "moved")
            _winapi.CreateJunction(str(outside), str(run))
            swapped.append(path)
            raise PermissionError(errno.EACCES, "swapped mid-removal")
        return real_rmtree(path, *args, **kwargs)

    from g6.research import component
    with monkeypatch.context() as fault:
        fault.setattr(shutil, "rmtree", swap)
        result = component._sweep_research_scratch(run.parent)
    assert swapped
    assert result == (0, 1)
    assert (outside / "keep.txt").read_text(encoding="utf-8") == "keep"
    os.rmdir(run)  # unlink the junction only


# ---------------------------------------------------------------- (c) racing sweepers at scale

@pytest.mark.parametrize("with_doctor", [False, True])
def test_racing_sweepers_at_scale_never_fail(home, dead_owner, with_doctor):
    from g6.research import component
    for index in range(120):
        run = plant(home, index, files=4)
        for depth in range(3):
            run = run / f"d{depth}"
            run.mkdir()
            for item in range(4):
                (run / f"f{item}.txt").write_text("x" * 64, encoding="utf-8")
    folder = home / "research" / "scratch"
    barrier = threading.Barrier(4)
    results, checks, errors = [], [], []

    def sweep(index):
        try:
            barrier.wait(10)
            if with_doctor and index == 0:
                checks.append(doctor())
            else:
                results.append(component._sweep_research_scratch(folder))
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=sweep, args=(index,)) for index in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert not any(thread.is_alive() for thread in threads)
    assert not errors, errors
    assert not list(folder.iterdir())
    assert all(check.status != "fail" for check in checks), checks
    assert sum(removed for removed, _ in results) + sum(
        int(c.detail.split("swept ")[1].split()[0]) for c in checks if "swept" in c.detail) == 120, (results, checks)
    assert all(pending == 0 for _, pending in results), ("peer removal counted pending", results, checks)
    assert all("unresolved" not in check.detail for check in checks), checks


# ---------------------------------------------------------------- (d) F2: ranking, then one note per failure

STOPS = [KeyboardInterrupt, SystemExit, asyncio.CancelledError, GeneratorExit]


class _Stream:
    def __init__(self, real, fault):
        self._real, self._fault = real, fault

    def write(self, text):
        return self._real.write(text)

    def flush(self):
        return self._real.flush()

    def close(self):
        self._real.close()
        if self._fault is not None:
            raise self._fault


def _make(kind, where):
    if kind is None:
        return None
    if kind is PermissionError:
        return PermissionError(errno.EACCES, f"{where} denied")
    return kind(f"{where} stop") if kind is not GeneratorExit else GeneratorExit()


@pytest.mark.parametrize("rm_kind", [None, PermissionError, ValueError, *STOPS],
                         ids=lambda k: "rm-" + (k.__name__ if k else "none"))
@pytest.mark.parametrize("close_kind", [None, PermissionError, KeyboardInterrupt, asyncio.CancelledError],
                         ids=lambda k: "close-" + (k.__name__ if k else "none"))
@pytest.mark.parametrize("body_kind", [None, RuntimeError, KeyboardInterrupt, SystemExit],
                         ids=lambda k: "body-" + (k.__name__ if k else "none"))
def test_cleanup_failures_ranked_then_noted_once_each(home, monkeypatch, caplog, body_kind, close_kind, rm_kind):
    from g6.research import component

    body = None if body_kind is None else body_kind("body")
    close_fault, rm_fault = _make(close_kind, "close"), _make(rm_kind, "rmtree")
    real_open, real_rmtree = open, shutil.rmtree

    def opened(*args, **kwargs):
        return _Stream(real_open(*args, **kwargs), close_fault)

    def removed(path, *args, **kwargs):
        real_rmtree(path, *args, **kwargs)
        if rm_fault is not None:
            raise rm_fault

    cleanup = [f for f in (close_fault, rm_fault) if f is not None]
    sequence = [f for f in (body, close_fault, rm_fault) if f is not None]
    stops = [f for f in sequence if not isinstance(f, Exception)]
    caplog.set_level(logging.WARNING, logger=component.__name__)
    with monkeypatch.context() as fault:
        fault.setattr(component, "open", opened, raising=False)
        fault.setattr(shutil, "rmtree", removed)
        escaped = None
        try:
            with component._ledger_file("{}\n"):
                if body is not None:
                    raise body
        except BaseException as exc:  # noqa: BLE001 - the point is what escapes
            escaped = exc
    if not sequence:
        assert escaped is None
        return
    if stops:
        assert escaped is stops[0], f"first stop lost identity: {escaped!r}"
    elif body is None and isinstance(cleanup[0], OSError):
        assert isinstance(escaped, component.PathRefused), escaped
    else:
        assert escaped is sequence[0], escaped
    notes = [n for n in getattr(escaped, "__notes__", []) if component.CLEANUP_FAILED in n]
    records = [r.getMessage() for r in caplog.records if getattr(r, "code", None) == component.CLEANUP_FAILED]
    want = [type(f).__name__ for f in cleanup]
    assert [n.rsplit("(", 1)[1].rstrip(")") for n in notes] == want, (notes, want)
    assert [r.rsplit("(", 1)[1].rstrip(")") for r in records] == want, (records, want)
    assert bool(getattr(escaped, "_g6_research_cleanup_failed", False)) == bool(cleanup)


# ---------------------------------------------------------------- (e) doctor text and structured forms

def test_doctor_pending_text_and_structured_forms(home, dead_owner):
    from g6.cli.doctor import render, report
    run = plant(home)
    handle = open(run / "f0.jsonl", "rb")
    try:
        check = doctor()
    finally:
        handle.close()
    structured = report([check])
    assert structured["status"] == "warn"
    assert structured["checks"][0]["status"] == "warn"
    assert "G6_E_RESEARCH_CLEANUP_FAILED" in structured["checks"][0]["detail"]
    text = render([check])
    assert text.startswith("[warn] research cleanup:") and "[FAIL]" not in text
    assert "G6 is ready." not in text
    assert str(home) not in json.dumps(structured) and str(home) not in text
