# SPDX-License-Identifier: Apache-2.0
"""Bounded synchronous cleanup, stop precedence and durable recovery through both doors."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from threading import Lock

import pytest

ABORTS = [asyncio.CancelledError, KeyboardInterrupt, SystemExit, GeneratorExit]
CLEANUP = "G6_E_RESEARCH_CLEANUP_FAILED"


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


def invoke(door, op="echa_verify_ledger"):
    params = {"ledger_jsonl": '{"kind":"probe","body":{}}\n'} if op == "echa_verify_ledger" else {}
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def caught_call(door):
    try:
        return invoke(door), None
    except BaseException as failure:
        return None, failure


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_interrupted_run_swept_after_owner_dies
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("attempt", [1, 2, 3])
@pytest.mark.parametrize("step", ["raw-close", "stream-close", "scratch-delete", "lock-release"])
def test_stop_on_each_cleanup_attempt(home, monkeypatch, door, abort_type, attempt, step):
    """Catch skipped retries, double raw closes, stop replacement and retained owner locks.

    Attempts before the selected attempt raise ordinary transient faults. At the
    last permitted attempt the stop is after the effect: no fourth I/O is allowed.
    An exhausted pre-effect stop is covered by the durable recovery test below.
    """
    from g6.research import component

    abort = abort_type("first cleanup stop")
    fdopen, close, unlink = os.fdopen, os.close, Path.unlink
    allocate, initialise = component.tempfile.mkstemp, component._OwnedStream.__init__
    descriptors, streams, owners, calls = [], [], [], []

    def operation(effect):
        calls.append(True)
        if len(calls) < attempt:
            raise OSError("transient cleanup fault")
        if len(calls) == attempt:
            if attempt == 3:
                effect()
            raise abort
        return effect()

    def allocated(*args, **kwargs):
        fd, name = allocate(*args, **kwargs)
        descriptors.append(fd)
        return fd, name

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def __enter__(self):
            return self

        def write(self, text):
            return self.raw.write(text)

        def __exit__(self, *exc):
            if step != "stream-close":
                self.raw.__exit__(*exc)

        def close(self):
            return operation(self.raw.close) if step == "stream-close" else self.raw.close()

    class ReleaseFault:
        def __init__(self):
            self.raw = Lock()

        def acquire(self, *args, **kwargs):
            return self.raw.acquire(*args, **kwargs)

        def locked(self):
            return self.raw.locked()

        def release(self):
            return operation(self.raw.release)

        def __enter__(self):
            self.acquire()
            return self

        def __exit__(self, *exc):
            self.release()

    def opened(*args, **kwargs):
        if step == "raw-close":
            raise component._Refused(component.LEDGER_BROKEN, "ordinary open refusal")
        stream = Stream(fdopen(*args, **kwargs))
        streams.append(stream)
        return stream

    def owned(self, stream):
        initialise(self, stream)
        if step == "lock-release":
            self._lock = ReleaseFault()
        owners.append(self)

    def closed(fd):
        return operation(lambda: close(fd)) if fd in descriptors else close(fd)

    def removed(path, *args, **kwargs):
        def effect():
            return unlink(path, *args, **kwargs)
        return operation(effect) if path.suffix == ".jsonl" else effect()

    with monkeypatch.context() as fault:
        fault.setattr(component.tempfile, "mkstemp", allocated)
        fault.setattr(os, "fdopen", opened)
        fault.setattr(component._OwnedStream, "__init__", owned)
        if step == "raw-close":
            fault.setattr(os, "close", closed)
        if step == "scratch-delete":
            fault.setattr(Path, "unlink", removed)
        reply, escaped = caught_call(door)
    live = []
    for fd in descriptors:
        try:
            os.fstat(fd)
        except OSError:
            live.append(False)
        else:
            live.append(True)
            close(fd)
    leftovers = list(home.rglob("*.jsonl"))
    free = [not owner._lock.locked() for owner in owners]
    for stream in streams:
        stream.raw.close()
    for owner in owners:
        if owner._lock.locked():
            owner._lock.release()
    for path in leftovers:
        unlink(path)
    assert calls and escaped is abort and reply is None
    assert live == [False], "cleanup retained a live descriptor"
    assert not leftovers and all(free), "cleanup retained scratch or an owner lock"
    assert len(calls) <= 3, "cleanup exceeded its per-step attempt budget"


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_interrupted_run_swept_after_owner_dies
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("step", ["raw-close", "stream-close"])
@pytest.mark.parametrize("recovery", ["next-call", "doctor"])
@pytest.mark.parametrize("stop_type", [None, *ABORTS])
def test_exhausted_close_is_durable_and_recovered(home, monkeypatch, door, step, recovery, stop_type):
    """Catch silent abandonment and markers removed before their owned close completes."""
    from g6.research import component

    fdopen, close = os.fdopen, os.close
    allocate = component.tempfile.mkstemp
    descriptors, streams, calls = [], [], []
    armed = True
    stops = ([stop_type("first close stop"), KeyboardInterrupt("later stop"), SystemExit("last stop")]
             if stop_type is not None else [])

    def failed(effect):
        calls.append(True)
        if armed:
            if stops:
                raise stops[len(calls) - 1]
            raise OSError("persistent close fault")
        return effect()

    def allocated(*args, **kwargs):
        fd, name = allocate(*args, **kwargs)
        descriptors.append(fd)
        return fd, name

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def __enter__(self):
            return self

        def write(self, text):
            return self.raw.write(text)

        def __exit__(self, *exc):
            pass

        def close(self):
            return failed(self.raw.close)

    def opened(*args, **kwargs):
        if step == "raw-close":
            raise component._Refused(component.LEDGER_BROKEN, "ordinary open refusal")
        stream = Stream(fdopen(*args, **kwargs))
        streams.append(stream)
        return stream

    def closed(fd):
        return failed(lambda: close(fd)) if fd in descriptors else close(fd)

    try:
        with monkeypatch.context() as fault:
            fault.setattr(component.tempfile, "mkstemp", allocated)
            fault.setattr(os, "fdopen", opened)
            if step == "raw-close":
                fault.setattr(os, "close", closed)
            reply, escaped = caught_call(door)
            markers = list(home.rglob("*.pending"))
            if stops:
                assert escaped is stops[0] and reply is None
                assert any(CLEANUP in note for note in getattr(escaped, "__notes__", []))
            else:
                assert escaped is None and CLEANUP in json.dumps(reply)
            assert len(calls) == 3 and len(markers) == 1
            record = json.loads(markers[0].read_text(encoding="utf-8"))
            assert record["owner"]["pid"] == os.getpid()
            assert record["scratch"] and not Path(record["scratch"]).is_absolute()
            os.fstat(descriptors[0])  # The resource really is still live.
            armed = False
            if recovery == "next-call":
                invoke(door, "echa_example")
            else:
                from g6.cli import doctor
                check = doctor._research_cleanup()
                assert check.status == "warn" and CLEANUP in doctor.render([check])
            assert not list(home.rglob("*.pending"))
            assert not list(home.rglob("*.jsonl"))
            with pytest.raises(OSError):
                os.fstat(descriptors[0])
    finally:
        for stream in streams:
            stream.raw.close()
        if step == "raw-close":
            for fd in descriptors:
                try:
                    close(fd)
                except OSError:
                    pass
