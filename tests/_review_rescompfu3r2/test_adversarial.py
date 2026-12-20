# SPDX-License-Identifier: Apache-2.0
"""Adversarial review 2 of research-comp-fu3 (fu3 repair 2: crash-consistent per-run scratch).

Run: python tests/_review_rescompfu3r2/run_review.py REV
Real owner probes (no _process_start patch) where the question is whether "provably dead" holds.
"""
from __future__ import annotations

import asyncio
import ctypes
import gc
import json
import logging
import os
from pathlib import Path
import shutil
import weakref

import pytest

from tests.host_guard import restore_host_guard

ABORTS = [KeyboardInterrupt, SystemExit, asyncio.CancelledError, GeneratorExit]
DOORS = ["python", "mcp"]
COMPLETERS = ["python", "mcp", "doctor"]
LEDGER = '{"kind":"probe","body":{}}\n'
WINDOWS = os.name == "nt"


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


def invoke(door, op, params):
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def example(door):
    return invoke(door, "echa_example", {})["result"]["ledger_jsonl"]


def sweep_via(completer):
    """A ledger call that sweeps (and allocates its own run), or doctor."""
    if completer == "doctor":
        from g6.cli.doctor import _research_cleanup
        check = _research_cleanup()
        assert check.status != "fail", check
        return
    reply = invoke(completer, "echa_verify_ledger", {"ledger_jsonl": example(completer)})
    assert reply["ok"], reply
    assert reply["result"]["completion_state"] == "qualified-draft", reply


def scratch(home):
    return home / "research" / "scratch"


def plant(home, name, content=LEDGER):
    run = scratch(home) / name
    run.mkdir(parents=True)
    (run / "ledger.jsonl").write_text(content, encoding="utf-8")
    return run


def _kernel():
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    from ctypes import wintypes
    api.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    api.OpenProcess.restype = wintypes.HANDLE
    api.CloseHandle.argtypes = [wintypes.HANDLE]
    api.K32EnumProcesses.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    return api


def _live_pids():
    from ctypes import wintypes
    api = _kernel()
    array = (wintypes.DWORD * 8192)()
    used = wintypes.DWORD()
    assert api.K32EnumProcesses(array, ctypes.sizeof(array), ctypes.byref(used))
    return [array[i] for i in range(used.value // ctypes.sizeof(wintypes.DWORD))]


def _open_error(pid):
    api = _kernel()
    handle = api.OpenProcess(0x1000, False, pid)
    if handle:
        api.CloseHandle(handle)
        return 0
    return ctypes.get_last_error()


def _absent_pid():
    live = set(_live_pids())
    for pid in range(0x7FFF0000, 0x7FFF4000, 4):
        if pid not in live and _open_error(pid) == 87:
            return pid
    pytest.skip("no absent pid found")


def _denied_pid():
    for pid in _live_pids():
        if pid and _open_error(pid) == 5:
            return pid
    pytest.skip("no access-denied live process on this host")


# (a) the owner token, probed with the real kernel query --------------------------------------------------------------

IDENTITIES = ["self-same", "self-other-start", "parent-same", "parent-other-start", "absent-pid", "denied-pid",
              "self-alias-pid"]


@pytest.mark.skipif(not WINDOWS, reason="owner probe is Windows-only")
@pytest.mark.parametrize("completer", COMPLETERS)
@pytest.mark.parametrize("identity", IDENTITIES)
def test_real_owner_probe_never_sweeps_a_live_owner(home, completer, identity):
    from g6.research.component import _process_start

    me, parent = os.getpid(), os.getppid()
    own, parents = _process_start(me), _process_start(parent)
    assert own and parents
    pid, start, expect_kept = {
        "self-same": (me, own, True),
        "self-other-start": (me, own + 1, False),
        "parent-same": (parent, parents, True),
        "parent-other-start": (parent, parents - 1, False),
        "absent-pid": (_absent_pid(), own, False),
        "denied-pid": (_denied_pid(), 1, True),
        # Windows rounds a PID down to a multiple of 4; keeping such a name is the conservative answer.
        "self-alias-pid": (me + 1, own, True),
    }[identity]
    run = plant(home, f"{pid}-{start}-{'d' * 32}")
    sweep_via(completer)
    assert run.exists() is expect_kept, (identity, run.exists())
    if expect_kept:
        assert (run / "ledger.jsonl").read_text(encoding="utf-8") == LEDGER


# (b) the sweep never leaves G6_HOME/research/scratch -------------------------------------------------------------------

@pytest.mark.skipif(not WINDOWS, reason="junctions are Windows-only")
@pytest.mark.parametrize("completer", COMPLETERS)
@pytest.mark.parametrize("shape", ["junction-inside-dead-run", "dead-run-is-junction", "dead-run-is-file",
                                   "nested-junction-dir"])
def test_sweep_never_reaches_outside_scratch(home, tmp_path, completer, shape):
    import _winapi

    outside = tmp_path / "outside"
    outside.mkdir()
    keep = outside / "keep.txt"
    keep.write_text("outside data", encoding="utf-8")
    name = f"{_absent_pid()}-100-{'e' * 32}"
    scratch(home).mkdir(parents=True)
    run = scratch(home) / name
    if shape == "junction-inside-dead-run":
        run.mkdir()
        _winapi.CreateJunction(str(outside), str(run / "link"))
    elif shape == "nested-junction-dir":
        (run / "a" / "b").mkdir(parents=True)
        _winapi.CreateJunction(str(outside), str(run / "a" / "b" / "link"))
    elif shape == "dead-run-is-junction":
        _winapi.CreateJunction(str(outside), str(run))
    else:
        run.write_text("a file named like a run", encoding="utf-8")
    sweep_via(completer)
    assert keep.read_text(encoding="utf-8") == "outside data"
    assert sorted(p.name for p in outside.iterdir()) == ["keep.txt"]
    if shape in ("junction-inside-dead-run", "nested-junction-dir"):
        assert not os.path.lexists(run), "dead plain run not swept"
    else:
        assert os.path.lexists(run), "a link or file named like a run must be left"


# (c) a stop at each statement boundary of _ledger_file, with real I/O ---------------------------------------------------

# "close-before" (a stop inside cleanup before the stream closes) is the rule 5 limit and is not probed here.
POINTS = ["run-mkdir-after", "open-before", "write", "flush", "body", "close-after",
          "rmtree-before", "rmtree-after-partial"]


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("point", POINTS)
def test_statement_stop_reraises_and_leaves_only_owned_closed_scratch(home, monkeypatch, door, abort_type, point):
    from g6.research import component

    text = example(door)
    stop = abort_type(f"review stop at {point}")
    real_open, real_mkdir, real_rmtree = open, Path.mkdir, shutil.rmtree
    streams, closes, removes = [], [], []

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def write(self, value):
            if point == "write":
                raise stop
            return self.raw.write(value)

        def flush(self):
            if point == "flush":
                raise stop
            return self.raw.flush()

        def close(self):
            closes.append(True)
            if point == "close-before":
                raise stop
            self.raw.close()
            if point == "close-after":
                raise stop

    def opened(path, *args, **kwargs):
        if Path(path).name == "ledger.jsonl" and component._RUN_OWNER.fullmatch(Path(path).parent.name):
            if point == "open-before":
                raise stop
            stream = Stream(real_open(path, *args, **kwargs))
            streams.append(weakref.ref(stream.raw))
            return stream
        return real_open(path, *args, **kwargs)

    def mkdir(path, *args, **kwargs):
        result = real_mkdir(path, *args, **kwargs)
        if point == "run-mkdir-after" and component._RUN_OWNER.fullmatch(path.name):
            raise stop
        return result

    def rmtree(path, *args, **kwargs):
        if component._RUN_OWNER.fullmatch(Path(path).name) and str(os.getpid()) == Path(path).name.split("-")[0]:
            removes.append(Path(path))
            if point == "rmtree-before":
                raise stop
            if point == "rmtree-after-partial":
                for child in Path(path).iterdir():
                    child.unlink()
                raise stop
        return real_rmtree(path, *args, **kwargs)

    def body(value):
        if point == "body":
            raise stop

    monkeypatch.setattr(component, "open", opened, raising=False)
    monkeypatch.setattr(Path, "mkdir", mkdir)
    monkeypatch.setattr(shutil, "rmtree", rmtree)
    monkeypatch.setattr(component, "_validate_echa_records", body)
    identity = None
    try:
        invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
    except BaseException as exc:  # noqa: BLE001
        identity = exc is stop
        del exc
    assert identity is True, f"first stop not re-raised with identity at {point}"
    assert len(closes) <= 1, f"stream closed {len(closes)} times"
    assert len(removes) <= 1, f"run directory deletion attempted {len(removes)} times"
    gc.collect()
    own = f"{os.getpid()}-{component._process_start(os.getpid())}-"
    left = list(scratch(home).iterdir()) if scratch(home).exists() else []
    for entry in left:
        assert entry.name.startswith(own) and component._RUN_OWNER.fullmatch(entry.name), entry.name
    monkeypatch.undo()
    restore_host_guard(monkeypatch)
    for entry in left:
        shutil.rmtree(entry)  # an fd still open would make this fail on Windows
    for ref in streams:
        assert ref() is None or ref().closed, "the run's stream is still open after the stop"


# (d) one lookup and one sweep per ledger call, also for screen paths -------------------------------------------------

@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("case", ["valid", "extra-field", "ill-typed", "certificate-missing"])
def test_one_lookup_gate_and_sweep_per_ledger_call(home, monkeypatch, door, case):
    from g6.core import storage
    from g6.research import component

    text = example(door)
    params = {"ledger_jsonl": text}
    op = "echa_verify_ledger"
    if case == "extra-field":
        params["review_extra"] = 1
    elif case == "ill-typed":
        params["claim_ids"] = "not-a-list"
        op = "echa_evaluate_claims"
    elif case == "certificate-missing":
        op = "echa_certificate_view"
    lookups, gates, sweeps = [], [], []
    real_home, real_folder, real_sweep = storage.g6_home, component._scratch_folder, component._sweep_research_scratch

    def counted_home():
        lookups.append(True)
        return real_home()

    def counted_folder():
        gates.append(True)
        return real_folder()

    def counted_sweep(folder):
        sweeps.append(folder)
        return real_sweep(folder)

    monkeypatch.setattr(storage, "g6_home", counted_home)
    monkeypatch.setattr(component, "_scratch_folder", counted_folder)
    monkeypatch.setattr(component, "_sweep_research_scratch", counted_sweep)
    invoke(door, op, params)
    assert len(lookups) == 1 and len(gates) == 1 and len(sweeps) == 1, (len(lookups), len(gates), len(sweeps))


# Cleanup diagnostics name only cleanup failures ---------------------------------------------------------------------

@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("primary", ["refusal", "KeyboardInterrupt"])
def test_cleanup_diagnostic_names_only_the_cleanup_failure(home, monkeypatch, caplog, door, primary):
    """A cleanup note/log must describe the cleanup failure, not relabel the primary as one."""
    from g6.research import component

    text = example(door)
    original = (component._Refused(component.LEDGER_BROKEN, "review primary refusal") if primary == "refusal"
                else KeyboardInterrupt("review primary stop"))
    real_rmtree = shutil.rmtree

    def body(value):
        raise original

    def denied(path, *args, **kwargs):
        if component._RUN_OWNER.fullmatch(Path(path).name):
            raise PermissionError("review deletion denied")
        return real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(component, "_validate_echa_records", body)
    if hasattr(component, "_RUN_OWNER"):
        monkeypatch.setattr(shutil, "rmtree", denied)
    else:  # base revision: flat scratch file deletion is the cleanup seam
        real_unlink, real_os_unlink = Path.unlink, os.unlink

        def flat_denied(path, *args, **kwargs):
            if Path(path).parent.name == "scratch" and Path(path).suffix == ".jsonl":
                raise PermissionError("review deletion denied")
            return real_unlink(path, *args, **kwargs)

        def os_flat_denied(path, *args, **kwargs):
            if Path(path).parent.name == "scratch" and Path(path).suffix == ".jsonl":
                raise PermissionError("review deletion denied")
            return real_os_unlink(path, *args, **kwargs)

        monkeypatch.setattr(Path, "unlink", flat_denied)
        monkeypatch.setattr(os, "unlink", os_flat_denied)
    caplog.set_level(logging.WARNING)
    try:
        invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
    except KeyboardInterrupt as exc:
        assert exc is original
    monkeypatch.undo()
    restore_host_guard(monkeypatch)
    for entry in scratch(home).iterdir():
        shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
    cleanup =[r.getMessage() for r in caplog.records if getattr(r, "code", None) == component.CLEANUP_FAILED]
    notes = [n for n in (getattr(original, "__notes__", None) or []) if component.CLEANUP_FAILED in n]
    assert cleanup, "cleanup failure was not logged"
    wrong = [m for m in cleanup + notes if "PermissionError" not in m]
    assert not wrong, f"a cleanup diagnostic names the primary, not the cleanup failure: {wrong}"


# (b) two sweepers race on the same dead runs; a sweep runs beside live ledger calls ---------------------------------

@pytest.mark.skipif(not WINDOWS, reason="owner probe is Windows-only")
@pytest.mark.parametrize("round_", range(3))
@pytest.mark.parametrize("completer", ["sweep", "doctor"])
def test_racing_sweepers_report_no_failure(home, monkeypatch, completer, round_):
    """The sweep docstring: 'Concurrent sweepers need no lock: absence is success.' (real threads, real files)."""
    import threading
    from g6.research import component
    from g6.cli.doctor import _research_cleanup

    dead = _absent_pid()
    for index in range(40):
        run = plant(home, f"{dead}-{100 + index}-{index:032x}")
        for depth in range(3):
            run = run / f"d{depth}"
            run.mkdir()
            for n in range(5):
                (run / f"f{n}.txt").write_text("x" * 100, encoding="utf-8")
    folder = component._scratch_folder()
    real_rmtree = shutil.rmtree
    escaped = []

    def observed(path, *args, **kwargs):
        try:
            return real_rmtree(path, *args, **kwargs)
        except BaseException as exc:
            escaped.append(f"{type(exc).__name__}:{getattr(exc, 'winerror', None)}")
            raise

    monkeypatch.setattr(shutil, "rmtree", observed)
    barrier = threading.Barrier(3)
    results, errors, checks = [], [], []

    def sweeper(index):
        try:
            barrier.wait(10)
            if completer == "doctor" and index == 0:
                checks.append(_research_cleanup())
            else:
                results.append(component._sweep_research_scratch(folder))
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=sweeper, args=(i,)) for i in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert not errors, errors
    assert not list(folder.iterdir()), "dead runs left after racing sweeps"
    if completer == "doctor":
        assert checks[0].status != "fail", (f"doctor fails because another sweeper removed the same runs: "
                                            f"{checks[0].detail}; escaped={sorted(set(escaped))}")
    failed = sum(f for _, f in results)
    assert failed == 0, (f"racing sweepers reported {failed} failure(s) for runs another sweeper removed: {results}; "
                         f"escaped={sorted(set(escaped))}")


@pytest.mark.parametrize("door", DOORS)
def test_sweep_beside_live_calls_never_touches_them(home, door):
    import threading
    from g6.research import component

    text = example(door)
    folder = component._scratch_folder()
    stop = threading.Event()
    errors = []

    def sweeping():
        try:
            while not stop.is_set():
                component._sweep_research_scratch(folder)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    thread = threading.Thread(target=sweeping)
    thread.start()
    try:
        replies = [invoke(door, "echa_verify_ledger", {"ledger_jsonl": text}) for _ in range(25)]
    finally:
        stop.set()
        thread.join(20)
    assert not errors, errors
    bad = [r for r in replies if not r["ok"] or r["result"]["completion_state"] != "qualified-draft"]
    assert not bad, bad[:1]
