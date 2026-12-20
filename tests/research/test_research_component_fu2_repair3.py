# SPDX-License-Identifier: Apache-2.0
"""Repair 3: resource completion, raw-close diagnostics and root-link preflight."""
from __future__ import annotations

import asyncio
import errno
import inspect
import json
import os
from pathlib import Path
import sys
import threading

import pytest

ABORTS = [asyncio.CancelledError, KeyboardInterrupt, SystemExit, GeneratorExit]
CLEANUP = "G6_E_RESEARCH_CLEANUP_FAILED"


@pytest.fixture
def home(monkeypatch, tmp_path):
    from g6.core import llm, registry
    from g6.mcp import catalogue

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    return tmp_path / "home"


def invoke(door):
    params = {"ledger_jsonl": '{"kind":"probe","body":{}}\n'}
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", "echa_verify_ledger", json.dumps(params))
    import g6
    return g6.invoke("research", "echa_verify_ledger", params)


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_interrupted_run_swept_after_owner_dies
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("boundary", ["exit-before-close", "close-before", "close-after", "cleanup-close",
                                      "lock-release", "completion", "unlink-before", "unlink-after"])
def test_abort_finishes_resources(home, monkeypatch, door, abort_type, boundary):
    """A one-shot abort must not retain a real stream, file or owner lock."""
    from g6.research import component

    primary = component._Refused(component.LEDGER_BROKEN, "original refusal")
    abort = abort_type("interrupted cleanup")
    fdopen, unlink = os.fdopen, Path.unlink
    streams, owners, exits, fired, closes = [], [], [], [], []

    def interrupt(where):
        if boundary == where and not fired:
            fired.append(True)
            raise abort

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def __enter__(self):
            return self

        def write(self, text):
            if boundary == "cleanup-close":
                raise primary
            return self.raw.write(text)

        @property
        def closed(self):
            return self.raw.closed

        def close(self):
            # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 3 completion, precedence): count physical closes.
            closes.append(True)
            interrupt("close-before")
            result = self.raw.close()
            interrupt("close-after")
            return result

        def __exit__(self, *exc):
            exits.append(exc)
            interrupt("exit-before-close")
            if boundary in {"close-before", "close-after"}:
                # Exit interrupted before it released the resource: the owner
                # must finish through close, without invoking exit twice.
                raise abort
            return self.raw.__exit__(*exc)

    def opened(*args, **kwargs):
        stream = Stream(fdopen(*args, **kwargs))
        streams.append(stream)
        return stream

    def removed(path, *args, **kwargs):
        if path.suffix == ".jsonl":
            interrupt("unlink-before")
        result = unlink(path, *args, **kwargs)
        if path.suffix == ".jsonl":
            interrupt("unlink-after")
        return result

    owner_init = component._OwnedStream.__init__

    def initialise(self, stream):
        owner_init(self, stream)
        owners.append(self)

    function = (component._OwnedStream.__exit__ if boundary == "lock-release" else
                component._StreamExit.__exit__ if boundary == "completion" else component._ledger_file.__wrapped__)
    source, start = inspect.getsourcelines(function)
    target_code, target = function.__code__, -1
    if boundary == "cleanup-close":
        target_code = next(code for code in target_code.co_consts if inspect.iscode(code) and code.co_name == "cleanup")
        target = start + next(i for i, line in enumerate(source) if "owned_stream.__exit__(*exc)" in line)
    elif boundary == "completion":
        target = start + next(i for i, line in enumerate(source) if 'self._owner._state = "closed"' in line)
    elif boundary == "lock-release":
        target = start + next(i for i, line in enumerate(source) if "with self._lock:" in line)
    visits = []

    def trace(frame, event, arg):
        if frame.f_code is target_code and event == "line" and frame.f_lineno == target:
            visits.append(True)
            if boundary != "lock-release" or len(visits) == 2:
                interrupt(boundary)
        return trace

    previous, escaped, reply = sys.gettrace(), None, None
    with monkeypatch.context() as fault:
        fault.setattr(os, "fdopen", opened)
        fault.setattr(Path, "unlink", removed)
        fault.setattr(component._OwnedStream, "__init__", initialise)
        try:
            sys.settrace(trace)
            reply = invoke(door)
        except BaseException as failure:
            escaped = failure
        finally:
            sys.settrace(previous)
    closed = [stream.raw.closed for stream in streams]
    leftovers = list(home.rglob("*.jsonl"))
    available = []

    def inspect_locks():
        for owner in owners:
            got = owner._lock.acquire(blocking=False)
            available.append(got)
            if got:
                owner._lock.release()

    thread = threading.Thread(target=inspect_locks, daemon=True)
    thread.start()
    thread.join(2)
    for stream in streams:
        stream.raw.close()
    for path in leftovers:
        unlink(path)
    assert fired and closed == [True] and not leftovers
    assert available == [True]
    assert len(exits) == 1
    if boundary == "cleanup-close":
        # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 3 completion, precedence): a stop request outranks any ordinary
        # error and always re-raises, so the stop request is never turned into a reply. It re-raises as the same
        # object and type on both doors; the earlier ordinary write refusal (stable code LEDGER_BROKEN) is attached
        # beneath it as a note coded G6_E_RESEARCH_CLEANUP_FAILED; the stream closed exactly once, scratch is gone
        # and the owner lock is free (the asserts above).
        assert escaped is abort and type(escaped) is abort_type and reply is None
        assert primary.code == component.LEDGER_BROKEN
        assert any(note.startswith(CLEANUP + ":") and type(primary).__name__ in note
                   for note in getattr(escaped, "__notes__", [])), getattr(escaped, "__notes__", [])
        assert closes == [True], closes
    else:
        assert escaped is abort


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_no_fd_closed_by_number
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("error", [errno.EIO, errno.EBADF])
def test_raw_close_failure_is_additive(home, monkeypatch, caplog, door, error):
    """An unproven EBADF is a failure too; fdopen never received ownership."""
    from g6.research import component

    allocate, close = component.tempfile.mkstemp, os.close
    descriptors, calls = [], []

    def allocated(*args, **kwargs):
        fd, name = allocate(*args, **kwargs)
        descriptors.append(fd)
        return fd, name

    def failed_open(*args, **kwargs):
        raise OSError("private-repair3-open")

    def failed_close(fd):
        if fd in descriptors:
            calls.append(fd)
            close(fd)
            raise OSError(error, "private-repair3-close")
        return close(fd)

    with monkeypatch.context() as fault:
        fault.setattr(component.tempfile, "mkstemp", allocated)
        fault.setattr(os, "fdopen", failed_open)
        fault.setattr(os, "close", failed_close)
        reply = invoke(door)
    assert reply["warning_card"]["code"] == component.INPUT_INVALID
    assert CLEANUP in json.dumps(reply)
    assert any(getattr(record, "code", None) == CLEANUP for record in caplog.records)
    assert len(calls) == 1 and not list(home.rglob("*.jsonl"))
    assert "private-repair3" not in json.dumps(reply) + caplog.text


@pytest.mark.parametrize("device", ["CONIN$", "CONOUT$", "conin$.log", "conout$ .txt"])
def test_console_stems_refused_before_io(home, monkeypatch, device):
    from g6.core import storage
    from g6.research import component

    monkeypatch.setenv("G6_HOME", str(home / device))

    def forbidden(*args, **kwargs):
        pytest.fail("reserved home reached I/O or resolution")

    with monkeypatch.context() as fault:
        fault.setattr(storage, "g6_home", forbidden)
        fault.setattr(os, "lstat", forbidden)
        fault.setattr(Path, "resolve", forbidden)
        with pytest.raises(component.PathRefused):
            component._scratch_folder()


@pytest.mark.parametrize("kind", ["junction", "symlink"])
@pytest.mark.parametrize("position", ["home", "ancestor"])
@pytest.mark.parametrize("target", [r"\\repair3.invalid\share\private", r"\\?\UNC\repair3.invalid\share",
                                    r"\\.\PIPE\private", r"\??\PIPE\private", "local"])
def test_home_links_are_checked_before_resolve(home, monkeypatch, kind, position, target):
    """Real links only point inside the fixture; readlink models unsafe targets."""
    from g6.research import component

    safe = home.parent / "safe"
    safe.mkdir()
    if kind == "junction":
        if os.name != "nt":
            pytest.skip("Windows junctions require _winapi")
        import _winapi
        _winapi.CreateJunction(str(safe), str(home))
    else:
        # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 3, own tests): creating a real symlink needs a privilege this
        # host may not hold. Skip only on WinError 1314; any other creation error still fails. The gate's symlink
        # logic is covered without the privilege by test_unc_symlink_seen_by_gate_is_refused_before_resolve.
        try:
            home.symlink_to(safe, target_is_directory=True)
        except OSError as failure:
            if getattr(failure, "winerror", None) == 1314:
                pytest.skip("symlink privilege not held (WinError 1314)")
            raise
    configured = home / "child" if position == "ancestor" else home
    monkeypatch.setenv("G6_HOME", str(configured))
    readlink, resolve = os.readlink, Path.resolve
    inspected = []

    def read(path, *args, **kwargs):
        if Path(str(path).removeprefix("\\\\?\\")) == home:
            inspected.append(True)
            return readlink(path, *args, **kwargs) if target == "local" else target
        return readlink(path, *args, **kwargs)

    def guarded(path, *args, **kwargs):
        if path == configured:
            assert inspected, "home reached resolve before inspecting its link"
            assert target == "local", "unsafe link reached resolve"
        return resolve(path, *args, **kwargs)

    try:
        with monkeypatch.context() as fault:
            fault.setattr(os, "readlink", read)
            fault.setattr(Path, "resolve", guarded)
            if target == "local":
                assert component._scratch_folder() == safe / ("child/research/scratch" if position == "ancestor"
                                                             else "research/scratch")
            else:
                with pytest.raises(component.PathRefused):
                    component._scratch_folder()
    finally:
        if kind == "junction":
            os.rmdir(home)
        else:
            home.unlink()


# LEAD NOTE 2026-12-09 (rescomp-fu2 repair 3, own tests): a logic-level stand-in for the real symlink variants,
# which need a privilege the host may not hold. os.lstat/os.readlink, the names the gate in component.py uses,
# report the home as a symlink whose target is a UNC path; the home must be refused with the masked, stable
# storage refusal before any resolve (the resolve stand-in records zero calls), at the gate and at the MCP door.
def test_unc_symlink_seen_by_gate_is_refused_before_resolve(home, monkeypatch):
    import stat
    from g6.research import component

    unc = r"\\repair3-private.invalid\share\private"
    lstat, readlink = component.os.lstat, component.os.readlink
    inspected, resolved = [], []

    def linked(path, *args, **kwargs):
        if Path(os.fspath(path)) == home:
            inspected.append("lstat")
            return os.stat_result((stat.S_IFLNK | 0o777, 0, 0, 1, 0, 0, 0, 0, 0, 0))
        return lstat(path, *args, **kwargs)

    def read(path, *args, **kwargs):
        if Path(os.fspath(path)) == home:
            inspected.append("readlink")
            return unc
        return readlink(path, *args, **kwargs)

    def resolve(path, *args, **kwargs):
        resolved.append(str(path))
        raise AssertionError("the gate reached resolve")

    with monkeypatch.context() as fault:
        fault.setattr(component.os, "lstat", linked)
        fault.setattr(component.os, "readlink", read)
        fault.setattr(Path, "resolve", resolve)
        with pytest.raises(component.PathRefused):
            component._scratch_folder()
        assert inspected == ["lstat", "readlink"] and resolved == []
        reply = invoke("mcp")
    assert inspected == ["lstat", "readlink"] * 2 and resolved == []
    assert not home.exists()
    assert not reply["ok"], reply
    for part in (reply, reply["result"]):
        assert part["completion_state"] == "blocked-escalated"
        assert part["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID"
        assert part["warning_card"]["message"].startswith("research scratch storage refused:")
    assert "repair3-private" not in json.dumps(reply)
