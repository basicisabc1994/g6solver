# SPDX-License-Identifier: Apache-2.0
"""Completion step 2: cleanup entry spends no step's bounded attempt budget."""
from __future__ import annotations

import asyncio
import errno
import inspect
import json
import os
from pathlib import Path
import sys

import pytest

ABORTS = [asyncio.CancelledError, KeyboardInterrupt, SystemExit, GeneratorExit]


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


def invoke(door, op="echa_verify_ledger", **params):
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def exercise(home, monkeypatch, door, abort_type=None, boundary=None, *,
             write_refused=False, exhausted=None):
    """Observe real fds, physical effects and retry counts through the public doors.

    Skipping entry recovery leaves scratch; resetting a completed or exhausted
    step on re-entry repeats I/O. Either regression breaks the checks below.
    """
    from g6.research import component

    text = invoke(door, "echa_example")["result"]["ledger_jsonl"]
    abort = abort_type("first cleanup stop") if abort_type is not None else None
    later = SystemExit("later cleanup stop")
    allocate, fdopen, unlink = component.tempfile.mkstemp, os.fdopen, Path.unlink
    allocated, streams, owners, exits, closes, removals = [], [], [], [], [], []
    fired, entries = [], []
    armed = True
    function = component._ledger_file.__wrapped__
    source, start = inspect.getsourcelines(function)
    ledger_code = function.__code__
    cleanup_code = next(code for code in ledger_code.co_consts
                        if inspect.iscode(code) and code.co_name == "cleanup")
    target_code, target_line = ledger_code, -1
    if boundary == "cleanup-entry":
        yielded = next(i for i, line in enumerate(source) if "yield scratch_path" in line)
        finalizer = next(i for i in range(yielded + 1, len(source)) if source[i].strip() == "finally:")
        assert source[finalizer + 1].strip() == "cleanup()"
        target_line = start + finalizer + 1
    elif boundary in {"close-done", "delete-done"}:
        target_code = cleanup_code
        needle = "abort = delete()" if boundary == "close-done" else "if abort is not None:"
        target_line = start + next(i for i, line in enumerate(source) if needle in line)

    def trace(frame, event, arg):
        entry = boundary == "inner-cleanup-entry" and event == "call" and frame.f_code is cleanup_code
        line = event == "line" and frame.f_code is target_code and frame.f_lineno == target_line
        if not fired and (entry or line):
            fired.append(True)
            raise abort
        return trace

    def profile(frame, event, arg):
        if event == "call" and frame.f_code is cleanup_code:
            entries.append(True)

    def allocated_file(*args, **kwargs):
        fd, name = allocate(*args, **kwargs)
        allocated.append((fd, Path(name)))
        return fd, name

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def __enter__(self):
            return self

        def write(self, value):
            if write_refused:
                raise component._Refused(component.LEDGER_BROKEN, "ordinary write refusal")
            return self.raw.write(value)

        def __exit__(self, *exc):
            exits.append(exc)
            # Leave the physical close to the real owner's separate step.

        def close(self):
            closes.append(True)
            if armed and exhausted == "close":
                raise later
            self.raw.close()

    def opened(*args, **kwargs):
        stream = Stream(fdopen(*args, **kwargs))
        streams.append(stream)
        return stream

    initialise = component._OwnedStream.__init__

    def owned(self, stream):
        initialise(self, stream)
        owners.append(self)

    def removed(path, *args, **kwargs):
        if path.parent == home / "research" / "scratch":
            removals.append(path)
            if exhausted == "delete":
                raise later
        return unlink(path, *args, **kwargs)

    previous_trace, previous_profile = sys.gettrace(), sys.getprofile()
    reply = escaped = None
    try:
        with monkeypatch.context() as fault:
            fault.setattr(component.tempfile, "mkstemp", allocated_file)
            fault.setattr(os, "fdopen", opened)
            fault.setattr(component._OwnedStream, "__init__", owned)
            fault.setattr(Path, "unlink", removed)
            try:
                sys.setprofile(profile)
                if abort is not None:
                    sys.settrace(trace)
                reply = invoke(door, ledger_jsonl=text)
            except BaseException as failure:
                escaped = failure
            finally:
                sys.settrace(previous_trace)
                sys.setprofile(previous_profile)
        if abort is None:
            assert escaped is None and reply["ok"]
        else:
            assert fired == [True] and escaped is abort, "first stop lost its identity"
        assert len(allocated) == len(streams) == len(owners) == 1
        assert len(exits) == 1, "exit hook skipped or repeated"
        assert len(closes) == (3 if exhausted == "close" else 1), "close skipped or repeated"
        assert all(not owner._lock.locked() for owner in owners), "owner lock retained"
        if boundary in {"close-done", "delete-done"}:
            assert len(entries) == 2, "probe did not exercise cleanup re-entry"
        if exhausted == "close":
            assert not owners[0]._stream._closed
            os.fstat(allocated[0][0])  # Exhaustion must retain ownership of the live fd.
        else:
            assert owners[0]._stream._closed and streams[0].raw.closed
            with pytest.raises(OSError) as caught:
                os.fstat(allocated[0][0])
            assert caught.value.errno == errno.EBADF
        if exhausted == "close":
            # Windows refuses unlink while the stream is still open; other hosts allow it.
            assert 1 <= len(removals) <= 3
        else:
            assert len(removals) == (3 if exhausted == "delete" else 1), "delete skipped or repeated"
            assert allocated[0][1].exists() is (exhausted == "delete"), "scratch survived cancellation"
        markers = list((home / "research" / "pending-cleanup").glob("*.pending"))
        assert len(markers) == int(exhausted is not None)
        if exhausted is not None:
            record = json.loads(markers[0].read_text(encoding="utf-8"))
            assert record["scratch"] == allocated[0][1].name
            assert record["owner"]["pid"] == os.getpid()
            assert record["owner"]["kind"] == "stream"
            assert any(component.CLEANUP_FAILED in note for note in getattr(abort, "__notes__", []))
            # Only a subsequent call, after the fault is removed, may finish exhaustion.
            armed = False
            assert invoke(door, "echa_example")["ok"]
            assert not allocated[0][1].exists()
            assert not list((home / "research" / "pending-cleanup").glob("*.pending"))
            assert streams[0].raw.closed and not owners[0]._lock.locked()
    finally:
        sys.settrace(previous_trace)
        sys.setprofile(previous_profile)
        for stream in streams:
            stream.raw.close()
        for _, path in allocated:
            unlink(path, missing_ok=True)
        for token, (path, _, _) in list(component._PENDING_RESEARCH.items()):
            if path.parent == home / "research" / "scratch":
                component._PENDING_RESEARCH.pop(token)


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_finally_deletes_run_once
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
def test_ordinary_cleanup_control(home, monkeypatch, door):
    exercise(home, monkeypatch, door)


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_interrupted_run_swept_after_owner_dies
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("boundary", ["cleanup-entry", "inner-cleanup-entry"])
@pytest.mark.parametrize("write_refused", [False, True], ids=["already-closed", "still-open"])
def test_entry_stop_finishes_each_step(home, monkeypatch, door, abort_type, boundary, write_refused):
    exercise(home, monkeypatch, door, abort_type, boundary, write_refused=write_refused)


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_interrupted_run_swept_after_owner_dies
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("boundary", ["close-done", "delete-done"])
def test_reentry_skips_completed_steps(home, monkeypatch, door, abort_type, boundary):
    exercise(home, monkeypatch, door, abort_type, boundary, write_refused=True)


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_interrupted_run_swept_after_owner_dies
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("exhausted", ["close", "delete"])
def test_entry_stop_keeps_exhausted_step_bounded_and_durable(home, monkeypatch, door, abort_type, exhausted):
    exercise(home, monkeypatch, door, abort_type, "inner-cleanup-entry",
             write_refused=True, exhausted=exhausted)
