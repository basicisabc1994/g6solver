# SPDX-License-Identifier: Apache-2.0
"""fu2 repair 2: abort-safe ownership, visible cleanup diagnostics and lexical homes."""
from __future__ import annotations

import asyncio
import inspect
import json
import os
from pathlib import Path
import sys

import pytest

ABORTS = [asyncio.CancelledError, KeyboardInterrupt, SystemExit, GeneratorExit]
CLEANUP = "G6_E_RESEARCH_CLEANUP_FAILED"


@pytest.fixture
def listed(monkeypatch, tmp_path):
    from g6.core import llm, registry
    from g6.mcp import catalogue

    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.setenv("G6_CLAUDE", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_CODEX", r"C:\nonexistent\g6-no-host.exe")
    home = tmp_path / "home"
    monkeypatch.setenv("G6_HOME", str(home))
    return home


def invoke(door, op="echa_verify_ledger", **params):
    params = {"request_id": "repair2-request", "run_id": "repair2-run", **params}
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def storage_refused(reply):
    assert not reply["ok"], reply
    for part in (reply, reply["result"]):
        assert part["completion_state"] == "blocked-escalated"
        assert part["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID"
        assert part["warning_card"]["message"].startswith("research scratch storage refused:")


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_interrupted_run_swept_after_owner_dies
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("boundary", ["home", "mkdir", "allocate", "fdopen", "enter", "write", "exit",
                                      "reader", "unlink", "unlink-after", "owner-before-exit", "cleanup-entry",
                                      "action-before-exit", "action-after-exit", "inner-cleanup-entry",
                                      "cleanup-before-delete", "delete-before-call", "delete-after-call"])
def test_abort_at_each_stream_and_cleanup_boundary(listed, monkeypatch, door, abort_type, boundary):
    """There are no awaits: inject aborts at each I/O call and the two internal line seams."""
    from g6.core import storage
    from g6.research import component

    if boundary == "action-after-exit":
        # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 3, own tests, action-after-exit): repair 3 made cleanup
        # synchronous, so the source-line seam after the exit hook is gone and no await-point cancel exists.
        # These 8 nodes now inject the fault at the physical close itself; see _abort_at_physical_close.
        _abort_at_physical_close(listed, monkeypatch, door, abort_type)
        return
    abort = abort_type("original abort")
    fired, streams, exits = [], [], []
    fdopen, unlink = os.fdopen, Path.unlink

    def interrupt(where):
        if boundary == where and not fired:
            fired.append(where)
            raise abort

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def __enter__(self):
            interrupt("enter")
            return self

        def write(self, text):
            interrupt("write")
            return self.raw.write(text)

        def __exit__(self, *exc):
            exits.append(exc)
            self.raw.__exit__(*exc)
            interrupt("exit")

    def opened(*args, **kwargs):
        interrupt("fdopen")
        stream = Stream(fdopen(*args, **kwargs))
        streams.append(stream)
        return stream

    def removed(path, *args, **kwargs):
        if path.suffix == ".jsonl":
            interrupt("unlink")
        result = unlink(path, *args, **kwargs)
        if path.suffix == ".jsonl":
            interrupt("unlink-after")
        return result

    def wrapped(where, ordinary):
        def call(*args, **kwargs):
            interrupt(where)
            return ordinary(*args, **kwargs)
        return call

    function = (component._OwnedStream.__exit__ if boundary == "owner-before-exit" else
                component._StreamExit.__exit__ if boundary.startswith("action-") else
                component._ledger_file.__wrapped__)
    source, start = inspect.getsourcelines(function)
    target_code = function.__code__
    if boundary == "owner-before-exit":
        target = start + next(i for i, line in enumerate(source) if "self._stream.__exit__(*exc)" in line)
    elif boundary.startswith("action-"):
        needle = "self._result = self._stream.__exit__" if boundary == "action-before-exit" else "if self._result is not self._pending"
        target = start + next(i for i, line in enumerate(source) if needle in line)
    elif boundary == "cleanup-entry":
        yielded = next(i for i, line in enumerate(source) if "yield scratch_path" in line)
        finalizer = next(i for i in range(yielded + 1, len(source)) if source[i].strip() == "finally:")
        assert source[finalizer + 1].strip() == "cleanup()", "cleanup seam not found"
        target = start + finalizer + 1
    elif boundary == "inner-cleanup-entry":
        target = start + next(i for i, line in enumerate(source) if line.rstrip() == "            cleanup()")
    elif boundary in {"cleanup-before-delete", "delete-before-call", "delete-after-call"}:
        nested = "cleanup" if boundary == "cleanup-before-delete" else "delete"
        target_code = next(code for code in target_code.co_consts if inspect.iscode(code) and code.co_name == nested)
        needle = {"cleanup-before-delete": "abort = delete()", "delete-before-call": "return _remove_scratch(scratch_path",
                  "delete-after-call": "if abort is not None:"}[boundary]
        if boundary == "delete-after-call":
            target_code = next(code for code in function.__code__.co_consts if inspect.iscode(code) and code.co_name == "cleanup")
        target = start + next(i for i, line in enumerate(source) if needle in line)
    else:
        target = -1

    def trace(frame, event, arg):
        if frame.f_code is target_code and event == "line" and frame.f_lineno == target:
            interrupt(boundary)
        return trace

    example = invoke(door, "echa_example")["result"]["ledger_jsonl"]
    previous, escaped = sys.gettrace(), None
    with monkeypatch.context() as fault:
        fault.setattr(storage, "g6_home", wrapped("home", storage.g6_home))
        fault.setattr(Path, "mkdir", wrapped("mkdir", Path.mkdir))
        fault.setattr(component.tempfile, "mkstemp", wrapped("allocate", component.tempfile.mkstemp))
        fault.setattr(os, "fdopen", opened)
        fault.setattr(Path, "unlink", removed)
        fault.setattr(component, "_validate_echa_records", wrapped("reader", component._validate_echa_records))
        try:
            sys.settrace(trace)
            invoke(door, ledger_jsonl=example)
        except BaseException as exc:
            escaped = exc
        finally:
            sys.settrace(previous)
    closed = [stream.raw.closed for stream in streams]
    leftovers = list(listed.rglob("*.jsonl"))
    # Release fixtures after measuring the real ownership invariant, even on a red run.
    for stream in streams:
        stream.raw.close()
    for path in leftovers:
        unlink(path)
    assert fired == [boundary] and escaped is abort
    assert all(closed), "stream left open"
    assert len(exits) == int(boundary not in {"home", "mkdir", "allocate", "fdopen"})
    assert not leftovers, "scratch survived cancellation"


# LEAD NOTE 2026-12-09 (rescomp-fu2 repair 3, own tests, action-after-exit): fault injection at the physical
# close (the close that _StreamExit captured from the stream's raw object), with no source-text probe. The exit
# hook returns normally after releasing the file; the first physical close then raises the node's original abort,
# and every later close attempt also fails (KeyboardInterrupt; OSError for the KeyboardInterrupt nodes, so the
# follow-up differs from the original). Asserts: the injection fired; "closed" is NOT set while the close raised;
# the scratch is still removed; the original abort propagates with the cleanup failures noted and coded; and a
# second close attempt, once the close works, is safe (no exception, the exit hook is not repeated, then closed).
def _abort_at_physical_close(listed, monkeypatch, door, abort_type):
    from g6.research import component

    abort = abort_type("original abort")
    follow_up = OSError if abort_type is KeyboardInterrupt else KeyboardInterrupt
    fdopen, unlink = os.fdopen, Path.unlink
    files, owners, exits, closes, armed = [], [], [], [], [True]

    class Physical:
        def __init__(self, file):
            self.file = file

        def write(self, text):
            return self.file.write(text)

        def __exit__(self, *exc):
            return self.file.__exit__(*exc)

        def close(self):
            closes.append(armed[0])
            if armed[0]:
                if len(closes) == 1:
                    raise abort
                raise follow_up("private-repair2-close")
            return self.file.close()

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

    def opened(*args, **kwargs):
        file = fdopen(*args, **kwargs)
        files.append(file)
        return Stream(Physical(file))

    owner_init = component._OwnedStream.__init__

    def initialise(self, stream):
        owner_init(self, stream)
        owners.append(self)

    example = invoke(door, "echa_example")["result"]["ledger_jsonl"]
    escaped = None
    with monkeypatch.context() as fault:
        fault.setattr(os, "fdopen", opened)
        fault.setattr(component._OwnedStream, "__init__", initialise)
        try:
            invoke(door, ledger_jsonl=example)
        except BaseException as exc:
            escaped = exc
    states = [(owner._state, owner._stream._closed) for owner in owners]
    leftovers = list(listed.rglob("*.jsonl"))
    armed[0] = False
    second, second_failed = [], None
    try:
        for owner in owners:
            second.append(owner._stream.__exit__(None, None, None))
    except BaseException as failure:
        second_failed = failure
    for file in files:
        file.close()
    for path in leftovers:
        unlink(path)
    assert closes[:2] == [True, True], "the physical close fault did not fire"
    assert len(owners) == 1 and len(exits) == 1
    assert states == [("closing", False)], "closed was set although the physical close raised"
    assert not leftovers, "scratch survived the close fault"
    assert escaped is abort, f"original abort replaced by {type(escaped).__name__}"
    assert any(note.startswith(CLEANUP) for note in getattr(abort, "__notes__", []))
    assert getattr(abort, "_g6_research_cleanup_failed", False)
    assert second_failed is None and second == [None]
    assert len(exits) == 1, "the second close attempt repeated the exit hook"
    assert [(owner._state, owner._stream._closed) for owner in owners] == [("closed", True)]
    assert all(file.closed for file in files)


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_finally_deletes_run_once
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
def test_state_stays_closing_until_underlying_exit_returns():
    from g6.research.component import _OwnedStream

    observed = []

    class Stream:
        def __exit__(self, *exc):
            observed.append(owner._state)
            owner.__exit__(*exc)

    owner = _OwnedStream(Stream())
    owner.__exit__(None, None, None)
    owner.__exit__(None, None, None)
    assert observed == ["closing"]
    assert owner._state == "closed"


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_cleanup_failure_alone_is_storage_refusal
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
def test_handled_caller_exception_cannot_hide_unlink_failure(listed, monkeypatch, door):
    unlink = Path.unlink
    example = invoke(door, "echa_example")["result"]["ledger_jsonl"]
    unrelated = RuntimeError("already handled")

    def denied(path, *args, **kwargs):
        if path.suffix == ".jsonl":
            raise PermissionError("private-repair2-path")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "unlink", denied)
        try:
            raise unrelated
        except RuntimeError:
            reply = invoke(door, ledger_jsonl=example)
    for path in listed.rglob("*.jsonl"):
        unlink(path)
    storage_refused(reply)
    assert not getattr(unrelated, "__notes__", [])
    assert CLEANUP in json.dumps(reply["warning_card"])


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_cleanup_failure_preserves_refusal_and_warning
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("note_fault", [False, True])
def test_original_and_cleanup_codes_reach_warning_card(listed, monkeypatch, door, note_fault):
    from g6.research import component

    original = component._Refused(component.LEDGER_BROKEN, "original ledger failure")
    unlink = Path.unlink
    notes = []

    def reader(text):
        raise original

    def denied(path, *args, **kwargs):
        if path.suffix == ".jsonl":
            raise PermissionError("private-repair2-path")
        return unlink(path, *args, **kwargs)

    def add_note(note):
        notes.append(note)
        raise MemoryError("note allocation")

    if note_fault:
        original.add_note = add_note
    with monkeypatch.context() as fault:
        fault.setattr(component, "_validate_echa_records", reader)
        fault.setattr(Path, "unlink", denied)
        reply = invoke(door, ledger_jsonl="bad")
    for path in listed.rglob("*.jsonl"):
        unlink(path)
    for part in (reply, reply["result"]):
        assert part["warning_card"]["code"] == component.LEDGER_BROKEN
        assert part["warning_card"]["message"] == "original ledger failure"
        assert CLEANUP in json.dumps(part["warning_card"])
    assert not note_fault or notes
    assert "private-repair2-path" not in json.dumps(reply)


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_cleanup_failure_preserves_refusal_and_warning
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("abort_type", ABORTS)
def test_note_fault_preserves_abort_identity(listed, monkeypatch, abort_type):
    from g6.research import component

    original = abort_type("original")
    unlink = Path.unlink

    def reader(text):
        raise original

    def denied(path, *args, **kwargs):
        raise PermissionError("private-repair2-path")

    def note_failed(note):
        raise MemoryError("note allocation")

    original.add_note = note_failed
    with monkeypatch.context() as fault:
        fault.setattr(component, "_validate_echa_records", reader)
        fault.setattr(Path, "unlink", denied)
        with pytest.raises(abort_type) as caught:
            invoke("mcp", ledger_jsonl="bad")
    for path in listed.rglob("*.jsonl"):
        unlink(path)
    assert caught.value is original


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_cleanup_failure_alone_is_storage_refusal
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
def test_normal_close_failure_has_cleanup_code(listed, monkeypatch, caplog, door):
    from g6.research import component

    fdopen, exits = os.fdopen, []

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def __enter__(self):
            return self.raw

        def __exit__(self, *exc):
            exits.append(exc)
            self.raw.__exit__(*exc)
            raise OSError("private-repair2-path")

    monkeypatch.setattr(component.os, "fdopen", lambda *a, **k: Stream(fdopen(*a, **k)))
    reply = invoke(door, ledger_jsonl="bad")
    storage_refused(reply)
    assert len(exits) == 1 and not list(listed.rglob("*.jsonl"))
    assert any(getattr(record, "code", None) == CLEANUP for record in caplog.records)
    assert CLEANUP in json.dumps(reply["warning_card"])


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("name", ["NUL", "CON.txt", "COM1.log", "aux", "home.", "home "])
@pytest.mark.parametrize("extended", [False, True])
@pytest.mark.parametrize("child", [False, True])
def test_device_or_rewritten_home_is_refused_before_resolve(listed, monkeypatch, door, name, extended, child):
    from g6.research import component

    raw = str(listed / name)
    if child:
        raw += "\\child"
    raw = "\\\\?\\" + raw if extended else raw
    resolves = []

    def forbidden(path, *args, **kwargs):
        resolves.append(path)
        raise AssertionError("home reached resolve")

    # Call only the component boundary while resolve is forbidden: the door may resolve its own files.
    monkeypatch.setenv("G6_HOME", raw)
    with monkeypatch.context() as fault:
        fault.setattr(Path, "resolve", forbidden)
        with pytest.raises(component.PathRefused):
            component._scratch_folder()
    assert not resolves
    reply = invoke(door, ledger_jsonl="bad")
    storage_refused(reply)
    assert raw not in json.dumps(reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("extended", [False, True])
def test_ordinary_local_home_still_works(listed, monkeypatch, door, extended):
    monkeypatch.setenv("G6_HOME", "\\\\?\\" + str(listed) if extended else str(listed))
    example = invoke(door, "echa_example")["result"]["ledger_jsonl"]
    reply = invoke(door, ledger_jsonl=example)
    assert reply["ok"], reply
    assert (listed / "research" / "scratch").is_dir()
    assert not list(listed.rglob("*.jsonl"))


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_reserved_home_refused_before_io
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("extended", [False, True])
@pytest.mark.parametrize("child", [False, True], ids=["last", "middle"])
@pytest.mark.parametrize("extension", ["", ".txt"], ids=["bare", "extension"])
@pytest.mark.parametrize("stem", [
    "CON", "PRN", "AUX", "NUL",
    "COM0", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT0", "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
    "COM\u00b9", "COM\u00b2", "COM\u00b3", "LPT\u00b9", "LPT\u00b2", "LPT\u00b3",
])
def test_every_reserved_home_stem_is_refused_before_io(
        listed, monkeypatch, door, extended, child, extension, stem):
    _assert_reserved_home_refused(listed, monkeypatch, door, extended, child, stem.swapcase() + extension)


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_reserved_home_refused_before_io
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("extended", [False, True])
@pytest.mark.parametrize("child", [False, True], ids=["last", "middle"])
@pytest.mark.parametrize("name", ["NuL .x", "aUx.tar.gz", "CoN  .txt"])
def test_reserved_home_stem_ignores_spaces_case_and_extension(listed, monkeypatch, door, extended, child, name):
    _assert_reserved_home_refused(listed, monkeypatch, door, extended, child, name)


def _assert_reserved_home_refused(listed, monkeypatch, door, extended, child, name):
    from g6.core import storage
    from g6.research import component

    raw = str(listed / name) + ("\\child" if child else "")
    if extended:
        raw = "\\\\?\\" + raw
    monkeypatch.setenv("G6_HOME", raw)
    calls = []

    def forbidden(*args, **kwargs):
        calls.append(True)
        raise AssertionError("reserved home reached filesystem or home lookup")

    # Stop at the component boundary: the public doors may inspect their own files.
    with monkeypatch.context() as fault:
        fault.setattr(storage, "g6_home", forbidden)
        fault.setattr(storage, "contained", forbidden)
        for attribute in ("resolve", "expanduser", "mkdir", "open"):
            fault.setattr(Path, attribute, forbidden)
        for attribute in ("stat", "lstat", "open", "mkdir"):
            fault.setattr(os, attribute, forbidden)
        fault.setattr(component.tempfile, "mkstemp", forbidden)
        with pytest.raises(component.PathRefused):
            component._scratch_folder()
    assert calls == [], "reserved home was not refused lexically"
    reply = invoke(door, ledger_jsonl="bad")
    storage_refused(reply)
    assert raw not in json.dumps(reply)
    assert not listed.exists(), "reserved home wrote to storage"


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_near_device_home_allocates_one_run
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("extended", [False, True])
@pytest.mark.parametrize("child", [False, True], ids=["last", "middle"])
@pytest.mark.parametrize("name", ["CONSOLE", "COM10", "LPT", "NULL.txt", "con1"])
def test_near_device_home_names_still_allocate_once(listed, monkeypatch, door, extended, child, name):
    from g6.research import component

    home = listed / name / "child" if child else listed / name
    monkeypatch.setenv("G6_HOME", "\\\\?\\" + str(home) if extended else str(home))
    allocations = []
    mkstemp = component.tempfile.mkstemp

    def allocate(*args, **kwargs):
        allocations.append(Path(kwargs["dir"]))
        return mkstemp(*args, **kwargs)

    monkeypatch.setattr(component.tempfile, "mkstemp", allocate)
    example = invoke(door, "echa_example")["result"]["ledger_jsonl"]
    reply = invoke(door, ledger_jsonl=example)
    assert reply["ok"], reply
    assert allocations == [home / "research" / "scratch"]
    assert allocations[0].is_dir()
    assert not list(listed.rglob("*.jsonl"))
