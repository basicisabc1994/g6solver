"""Review 3: bounded offline resource and precedence probes."""
from __future__ import annotations

import asyncio
import inspect
import json
import os
from pathlib import Path
import sys
import threading

import pytest

ABORTS = [asyncio.CancelledError, KeyboardInterrupt, SystemExit, GeneratorExit]
CLEANUP = "G6_E_RESEARCH_CLEANUP_FAILED"


@pytest.fixture(autouse=True)
def safety(monkeypatch, tmp_path):
    import g6
    from g6.core import llm
    assert Path(g6.__file__).resolve().is_relative_to(Path.cwd() / "src")
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())


@pytest.fixture
def listed(monkeypatch):
    from g6.core import registry
    from g6.mcp import catalogue
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    return Path(os.environ["G6_HOME"])


def invoke(door, op="echa_verify_ledger", params=None):
    params = {"ledger_jsonl": '{"kind":"probe","body":{}}\n'} if params is None else params
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired as moot: per-run dir plus process exit; never close by number.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
def test_raw_close_interrupted_before_release_is_retried(listed, monkeypatch, caplog, door, abort_type):
    """A one-shot stop before native close must still release the owned raw fd."""
    from g6.research import component
    allocate, close = component.tempfile.mkstemp, os.close
    descriptors, calls = [], []
    primary = component._Refused(component.LEDGER_BROKEN, "first ordinary failure")
    abort = abort_type("raw close stop")

    def allocated(*args, **kwargs):
        fd, name = allocate(*args, **kwargs)
        descriptors.append(fd)
        return fd, name

    def unopened(*args, **kwargs):
        raise primary

    def interrupted(fd):
        if fd in descriptors:
            calls.append(fd)
            if len(calls) == 1:
                raise abort
        return close(fd)

    escaped = reply = None
    with monkeypatch.context() as fault:
        fault.setattr(component.tempfile, "mkstemp", allocated)
        fault.setattr(os, "fdopen", unopened)
        fault.setattr(os, "close", interrupted)
        try:
            reply = invoke(door)
        except BaseException as failure:
            escaped = failure
    live = []
    for fd in descriptors:
        try:
            os.fstat(fd)
        except OSError:
            live.append(False)
        else:
            live.append(True)
            close(fd)
    leftovers = list(listed.rglob("*.jsonl"))
    for path in leftovers:
        path.unlink()
    assert escaped is abort and reply is None, (escaped, reply)
    assert calls, "raw close fault did not fire"
    assert live == [False], f"one-shot raw close stop leaked fd: live={live}, calls={len(calls)}, scratch={len(leftovers)}"
    assert not leftovers
    assert any(CLEANUP in note for note in getattr(escaped, "__notes__", []))
    assert any(getattr(record, "code", None) == CLEANUP for record in caplog.records)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
def test_owner_recovery_after_two_transient_close_faults(listed, monkeypatch, door, abort_type):
    """The finalizer must not abandon an open owner after its immediate retry fails."""
    from g6.research import component
    if not hasattr(component, "_OwnedStream"):
        pytest.skip("baseline predates owner")
    fdopen, init = os.fdopen, component._OwnedStream.__init__
    streams, owners, exits, closes = [], [], [], []
    abort = abort_type("write stop")

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def __enter__(self):
            return self

        def write(self, text):
            raise abort

        def __exit__(self, *exc):
            exits.append(exc)
            raise OSError("transient exit failure")

        def close(self):
            closes.append(True)
            if len(closes) <= 2:
                raise OSError("transient physical close failure")
            return self.raw.close()

    def opened(*args, **kwargs):
        stream = Stream(fdopen(*args, **kwargs))
        streams.append(stream)
        return stream

    def initialise(self, stream):
        init(self, stream)
        owners.append(self)

    escaped = None
    with monkeypatch.context() as fault:
        fault.setattr(os, "fdopen", opened)
        fault.setattr(component._OwnedStream, "__init__", initialise)
        try:
            invoke(door)
        except BaseException as failure:
            escaped = failure
    closed = [stream.raw.closed for stream in streams]
    leftovers = list(listed.rglob("*.jsonl"))
    for stream in streams:
        stream.raw.close()
    for path in leftovers:
        path.unlink()
    assert escaped is abort
    assert len(exits) == 1
    assert closed == [True], f"owner abandoned recoverable close: closed={closed}, close_calls={len(closes)}, scratch={len(leftovers)}"
    assert not leftovers
    for owner in owners:
        assert owner._state == "closed"


def test_public_mcp_signature():
    from g6.mcp import invoke_reply
    assert list(inspect.signature(invoke_reply).parameters) == [
        "component", "op", "params_json", "registry", "allow_sensitive"]


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
def test_stop_at_exceptional_owner_lock_release(listed, monkeypatch, door, abort_type):
    """The release recovery flag must cover an exceptional owner body too."""
    from g6.research import component
    if not hasattr(component, "_OwnedStream"):
        pytest.skip("baseline predates owner lock")
    function = component._OwnedStream.__exit__
    source, start = inspect.getsourcelines(function)
    target = start + next(i for i, line in enumerate(source) if "with self._lock:" in line)
    fdopen, init = os.fdopen, component._OwnedStream.__init__
    abort = abort_type("stop at exceptional lock release")
    owners, streams, visits, fired, exits = [], [], [], [], []

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def __enter__(self):
            return self

        def write(self, text):
            return self.raw.write(text)

        def __exit__(self, *exc):
            exits.append(exc)
            self.raw.__exit__(*exc)
            raise OSError("exit hook failed after close")

        def close(self):
            return self.raw.close()

    def opened(*args, **kwargs):
        stream = Stream(fdopen(*args, **kwargs))
        streams.append(stream)
        return stream

    def initialise(self, stream):
        init(self, stream)
        owners.append(self)

    def trace(frame, event, arg):
        if frame.f_code is function.__code__ and event == "line" and frame.f_lineno == target:
            visits.append(True)
            if len(visits) == 2:
                fired.append(True)
                raise abort
        return trace

    previous, escaped = sys.gettrace(), None
    with monkeypatch.context() as fault:
        fault.setattr(os, "fdopen", opened)
        fault.setattr(component._OwnedStream, "__init__", initialise)
        try:
            sys.settrace(trace)
            invoke(door)
        except BaseException as failure:
            escaped = failure
        finally:
            sys.settrace(previous)
    free = []

    def acquire():
        for owner in owners:
            got = owner._lock.acquire(blocking=False)
            free.append(got)
            if got:
                owner._lock.release()

    thread = threading.Thread(target=acquire, daemon=True)
    thread.start()
    thread.join(2)
    leftovers = list(listed.rglob("*.jsonl"))
    for stream in streams:
        stream.raw.close()
    for path in leftovers:
        path.unlink()
    for owner, got in zip(owners, free):
        if not got:
            owner._lock.release()
    assert fired and escaped is abort, (visits, escaped)
    assert free == [True], f"exceptional lock exit retained owner lock: {free}"
    assert not leftovers and len(exits) == 1
