# SPDX-License-Identifier: Apache-2.0
"""fu2 repair 1: local homes and stream ownership through g6_invoke's handler."""
from __future__ import annotations

import asyncio
import inspect
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest

ABORTS = [KeyboardInterrupt, SystemExit, GeneratorExit, asyncio.CancelledError]


def assert_cleanup_reported(caplog, original=None):
    code = "G6_E_RESEARCH_CLEANUP_FAILED"
    records = [record for record in caplog.records if record.name == "g6.research.component"]
    assert any(record.levelname == "WARNING" and getattr(record, "code", None) == code
               and record.getMessage().startswith(code + ":") for record in records)
    if original is not None:
        assert any(note.startswith(code + ":") for note in getattr(original, "__notes__", []))
    assert "fu2-private" not in caplog.text + "".join(getattr(original, "__notes__", []))
    assert all(getattr(record, "code", None) != "G6_E_RESEARCH_INPUT_INVALID" for record in records)


def test_cleanup_code_is_registered_for_layer_and_component():
    from g6.core import refusals
    from g6.research import component

    code = "G6_E_RESEARCH_CLEANUP_FAILED"
    assert refusals.LAYERS[code] == ("person", "research")
    declared = refusals.read_package(Path(component.__file__).with_name("__init__.py"))
    assert declared[code] == "person"
    row = refusals.resolve(code, declared={})
    assert row.declared and row.fix_by == "person" and row.owner == "layer:research"


@pytest.fixture
def listed(monkeypatch, tmp_path):
    from g6.core import llm, registry
    from g6.mcp import catalogue

    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("G6_HOME", str(home))
    return home


def invoke(op="echa_verify_ledger", **params):
    from g6.mcp import invoke_reply

    return invoke_reply("research", op, json.dumps({"request_id": "fu2-r1-request", "run_id": "fu2-r1-run",
                                                   **params}))


def assert_storage(reply):
    assert not reply["ok"], reply
    for part in (reply, reply["result"]):
        assert part["completion_state"] == "blocked-escalated"
        assert part["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID"
        assert part["warning_card"]["message"].startswith("research scratch storage refused:")
        assert part["run_id"] == "fu2-r1-run" and part["request_id"] and part["evidence"]
    assert "fu2-private" not in json.dumps(reply)


@pytest.mark.parametrize("raw", [r"\\server\share\fu2-private", "//server/share/fu2-private",
                                 r"\\?\UNC\server\share\fu2-private", r"\\.\pipe\fu2-private",
                                 r"\??\C:\fu2-private", "relative-fu2-private", "C:fu2-private",
                                 r"\fu2-private", "~", ""])
@pytest.mark.parametrize("source", ["environment", "lookup", "default-home"])
def test_rejected_home_never_reaches_native_calls(listed, monkeypatch, raw, source):
    from g6.core import storage

    if not raw and source == "environment":
        pytest.skip("empty environment selects the default home; covered by lookup")
    monkeypatch.setenv("G6_HOME", raw if source == "environment" else "")
    if source == "lookup":
        monkeypatch.setattr(storage, "g6_home", lambda: Path(raw))
    elif source == "default-home":
        monkeypatch.setattr(Path, "home", classmethod(lambda cls: Path(raw)))
    calls = []
    expanded_tilde = str(Path.home()).casefold() if raw == "~" else ""

    def forbidden(value):
        text = str(value).replace("/", "\\").casefold()
        return "fu2-private" in text or (raw == "~" and text in {"~", expanded_tilde})

    def wrap(name, ordinary):
        def watched(value, *args, **kwargs):
            if forbidden(value):
                calls.append(name)
                raise OSError("test stopped prohibited native call")
            return ordinary(value, *args, **kwargs)
        return watched

    with monkeypatch.context() as native:
        native.setattr(Path, "resolve", wrap("resolve", Path.resolve))
        for name in ("stat", "lstat", "open", "readlink", "mkdir", "scandir"):
            native.setattr(os, name, wrap(name, getattr(os, name)))
        for name in ("abspath", "normpath", "expanduser"):
            native.setattr(os.path, name, wrap(name, getattr(os.path, name)))
        reply = invoke(ledger_jsonl="bad")
    assert_storage(reply)
    assert calls == [], "rejected home reached native I/O"


@pytest.mark.parametrize("extended", [False, True])
def test_local_home_is_normalized_and_used_once(listed, monkeypatch, extended):
    from g6.core import storage

    home = Path("\\\\?\\" + str(listed)) if extended else listed
    monkeypatch.setenv("G6_HOME", str(home))
    lookups, roots = [], []
    ordinary = storage.contained

    def lookup():
        lookups.append(True)
        return home

    def contained(root, *args, **kwargs):
        roots.append(root)
        return ordinary(root, *args, **kwargs)

    monkeypatch.setattr(storage, "g6_home", lookup)
    monkeypatch.setattr(storage, "contained", contained)
    example = invoke("echa_example")
    reply = invoke(ledger_jsonl=example["result"]["ledger_jsonl"])
    assert reply["ok"], reply
    assert lookups == [True]
    assert roots == [listed]
    if not extended:
        assert roots[0] is home
    assert not list((listed / "research" / "scratch").glob("*.jsonl"))


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_interrupted_run_swept_after_owner_dies
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("boundary", ["home", "mkdir", "allocate", "fdopen", "enter", "write", "exit",
                                      "reader", "unlink", "unlink-after"])
def test_cancellation_at_all_io_calls(listed, monkeypatch, caplog, abort_type, boundary):
    from g6.core import storage
    from g6.research import component

    abort = abort_type("original cancellation")
    fired, streams, exits = [], [], []
    fdopen, unlink = os.fdopen, Path.unlink

    def interrupt(where):
        if where == boundary and not fired:
            fired.append(where)
            raise abort

    class Stream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            interrupt("enter")
            self.stream.__enter__()
            return self

        def write(self, text):
            interrupt("write")
            return self.stream.write(text)

        def __exit__(self, *exc):
            exits.append(exc)
            self.stream.__exit__(*exc)
            interrupt("exit")

    def opened(fd, *args, **kwargs):
        interrupt("fdopen")
        item = Stream(fdopen(fd, *args, **kwargs))
        streams.append(item)
        return item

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

    with monkeypatch.context() as fault:
        fault.setattr(storage, "g6_home", wrapped("home", storage.g6_home))
        fault.setattr(Path, "mkdir", wrapped("mkdir", Path.mkdir))
        fault.setattr(component.tempfile, "mkstemp", wrapped("allocate", component.tempfile.mkstemp))
        fault.setattr(component.os, "fdopen", opened)
        fault.setattr(Path, "unlink", removed)
        fault.setattr(component, "_validate_echa_records", wrapped("reader", component._validate_echa_records))
        with pytest.raises(abort_type) as caught:
            invoke(ledger_jsonl='{"kind":"probe","body":{}}\n')
    leftovers = list((listed / "research" / "scratch").glob("*.jsonl"))
    closed = [item.stream.closed for item in streams]
    for item in streams:
        item.stream.close()
    for path in leftovers:
        unlink(path)
    assert fired == [boundary]
    assert caught.value is abort
    assert all(closed)
    assert len(exits) == int(boundary not in {"home", "mkdir", "allocate", "fdopen"})
    assert not leftovers
    if boundary in {"unlink", "unlink-after"}:
        assert_cleanup_reported(caplog, abort)


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_interrupted_run_swept_after_owner_dies
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("boundary", ["before-exit", "after-exit"])
def test_cancellation_before_and_after_owned_exit(listed, monkeypatch, abort_type, boundary):
    from g6.research import component

    function = component._ledger_file.__wrapped__
    source, start = inspect.getsourcelines(function)
    # The old nested helper and the new owner have different bookkeeping.
    # Target the same observable boundary in either implementation.
    helper = next((code for code in function.__code__.co_consts
                   if inspect.iscode(code) and code.co_name == "close_stream"), None)
    if helper is not None:
        target_code = helper
        needle = "owned_stream.__exit__" if boundary == "before-exit" else "stream_exited = True"
    else:
        target_code = function.__code__
        needle = "owned_stream.__exit__(None" if boundary == "before-exit" else "yield scratch_path"
    target = start + next(i for i, line in enumerate(source) if needle in line)
    ordinary = os.fdopen
    streams, exits, fired = [], [], []
    abort = abort_type("cancel at owned exit boundary")

    class Stream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def write(self, text):
            return self.stream.write(text)

        def __exit__(self, *exc):
            exits.append(exc)
            return self.stream.__exit__(*exc)

    def opened(fd, *args, **kwargs):
        item = Stream(ordinary(fd, *args, **kwargs))
        streams.append(item)
        return item

    def trace(frame, event, arg):
        if frame.f_code is target_code and event == "line" and frame.f_lineno == target and not fired:
            fired.append(True)
            raise abort
        return trace

    previous = sys.gettrace()
    with monkeypatch.context() as fault:
        fault.setattr(os, "fdopen", opened)
        try:
            sys.settrace(trace)
            with pytest.raises(abort_type) as caught:
                invoke(ledger_jsonl="bad")
        finally:
            sys.settrace(previous)
    leftovers = list((listed / "research" / "scratch").glob("*.jsonl"))
    closed = [item.stream.closed for item in streams]
    for item in streams:
        item.stream.close()
    for path in leftovers:
        path.unlink()
    assert fired and caught.value is abort
    assert streams and all(closed)
    assert len(exits) == 1
    assert not leftovers


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_interrupted_run_swept_after_owner_dies
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
def test_double_and_concurrent_exit_runs_underlying_exit_once():
    from g6.research import component

    entered, second_started, release = Event(), Event(), Event()
    exits = []

    class Stream:
        def __exit__(self, *exc):
            exits.append(exc)
            entered.set()
            assert release.wait(5)

    owner = component._OwnedStream(Stream())

    def second_exit():
        second_started.set()
        owner.__exit__(None, None, None)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(owner.__exit__, None, None, None)
        try:
            assert entered.wait(5)
            second = pool.submit(second_exit)
            assert second_started.wait(5)
        finally:
            release.set()
        first.result(timeout=5)
        second.result(timeout=5)
    owner.__exit__(None, None, None)
    assert len(exits) == 1


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_finally_deletes_run_once
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
def test_reentrant_and_failed_exit_is_not_repeated():
    from g6.research import component

    exits = []
    failure = RuntimeError("exit failed after closing")

    class Stream:
        def __exit__(self, *exc):
            exits.append(exc)
            owner.__exit__(*exc)
            raise failure

    owner = component._OwnedStream(Stream())
    with pytest.raises(RuntimeError) as caught:
        owner.__exit__(None, None, None)
    assert caught.value is failure
    owner.__exit__(None, None, None)
    assert len(exits) == 1


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_cleanup_failure_preserves_refusal_and_warning
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("original_type", [RuntimeError, asyncio.CancelledError])
@pytest.mark.parametrize("door", ["python", "mcp"])
def test_original_gets_note_and_stable_warning_on_cleanup_failure(listed, monkeypatch, caplog, original_type, door):
    import g6
    from g6.research import component

    original = original_type("original research defect")
    ordinary = Path.unlink

    def broken_reader(text):
        raise original

    def denied(path, *args, **kwargs):
        if path.suffix == ".jsonl":
            raise PermissionError("cleanup failed C:/fu2-private/secret")
        return ordinary(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(component, "_validate_echa_records", broken_reader)
        fault.setattr(Path, "unlink", denied)
        if door == "mcp" and original_type is RuntimeError:
            reply = invoke(ledger_jsonl="bad")
            assert reply["warning_card"]["code"] == "G6_E_INVOKE_FAILED"
        else:
            with pytest.raises(original_type) as caught:
                if door == "mcp":
                    invoke(ledger_jsonl="bad")
                else:
                    g6.invoke("research", "echa_verify_ledger", {"ledger_jsonl": "bad"})
            assert caught.value is original
    for path in (listed / "research" / "scratch").glob("*.jsonl"):
        ordinary(path)
    assert_cleanup_reported(caplog, original)


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_cleanup_failure_alone_is_storage_refusal
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
def test_cleanup_failure_without_original_keeps_storage_refusal(listed, monkeypatch, caplog):
    ordinary = Path.unlink
    example = invoke("echa_example")

    def denied(path, *args, **kwargs):
        if path.suffix == ".jsonl":
            raise PermissionError("cleanup failed C:/fu2-private/secret")
        return ordinary(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "unlink", denied)
        reply = invoke(ledger_jsonl=example["result"]["ledger_jsonl"])
    for path in (listed / "research" / "scratch").glob("*.jsonl"):
        ordinary(path)
    assert_storage(reply)
    assert_cleanup_reported(caplog)


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_cleanup_failure_preserves_refusal_and_warning
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
def test_ledger_refusal_survives_cleanup_failure(listed, monkeypatch, caplog):
    from g6.research import component

    original = component._Refused(component.LEDGER_BROKEN, "original broken ledger", problems=["original defect"])
    unlink = Path.unlink

    def broken_reader(text):
        raise original

    def denied(path, *args, **kwargs):
        if path.suffix == ".jsonl":
            raise PermissionError("cleanup failed C:/fu2-private/secret")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(component, "_validate_echa_records", broken_reader)
        fault.setattr(Path, "unlink", denied)
        reply = invoke(ledger_jsonl="bad")
    for path in (listed / "research" / "scratch").glob("*.jsonl"):
        unlink(path)
    for part in (reply, reply["result"]):
        assert part["warning_card"]["code"] == "G6_E_RESEARCH_LEDGER_BROKEN"
        assert part["warning_card"]["message"] == "original broken ledger"
        assert part["completion_state"] == "blocked-escalated"
    assert reply["result"]["problems"] == ["original defect"]
    assert original.code == "G6_E_RESEARCH_LEDGER_BROKEN" and str(original) == "original broken ledger"
    assert_cleanup_reported(caplog, original)


def _unlink_fault(listed, monkeypatch, abort_type, retry_type, primary, *, third_succeeds=False):
    """Fail scratch unlink: the first attempt with a stop, later ones with ``retry``; return what happened."""
    from g6.research import component

    abort = abort_type("unlink interrupted C:/fu2-private/secret")
    retry = retry_type("retry failed C:/fu2-private/secret") if retry_type is not None else None
    original = {"none": None,
                "ledger-broken": component._Refused(component.LEDGER_BROKEN, "original broken ledger"),
                "cancelled": asyncio.CancelledError("original cancellation")}[primary]
    unlink = Path.unlink
    failures, attempts = [], []

    def removed(path, *args, **kwargs):
        if path.suffix == ".jsonl":
            attempts.append(path)
            failure = abort if len(attempts) == 1 else None if third_succeeds and len(attempts) >= 3 else retry
            if failure is not None:
                failures.append(failure)
                raise failure
        return unlink(path, *args, **kwargs)

    example = invoke("echa_example")
    reader = component._validate_echa_records

    def validate(text):
        if original is not None:
            raise original
        return reader(text)

    # LEAD NOTE 2026-12-10 (rescomp fu3 ruling 2): a stop always re-raises, over a ledger refusal too; the first stop wins (an earlier cancellation outranks the unlink stop). pytest.raises catches every stop so the session never aborts.
    expected = original if primary == "cancelled" else abort
    with monkeypatch.context() as fault:
        fault.setattr(Path, "unlink", removed)
        fault.setattr(component, "_validate_echa_records", validate)
        with pytest.raises(type(expected)) as caught:
            invoke(ledger_jsonl=example["result"]["ledger_jsonl"])
    assert caught.value is expected
    if original is not None and original is not expected:
        # The ledger refusal yields to the stop; the stop carries the refusal as a coded cleanup note.
        assert any(note.startswith(component.CLEANUP_FAILED + ":") and note.endswith(f"({type(original).__name__})")
                   for note in getattr(expected, "__notes__", []))
    return abort, retry, original, caught.value, attempts, failures


def _scratch_state(listed):
    from g6.research import component

    scratch = listed / "research" / "scratch"
    held = [token for token, (path, _, _) in component._PENDING_RESEARCH.items() if path.parent == scratch]
    return (sorted(scratch.glob("*.jsonl")), sorted((listed / "research" / "pending-cleanup").glob("*.pending")),
            held)


def _assert_kept_for_recovery(listed):
    """Exhausted retries keep the scratch file and its marker, with the descriptor already closed."""
    from g6.research import component

    leftovers, markers, held = _scratch_state(listed)
    assert len(leftovers) == 1 and len(markers) == 1 and held == [markers[0].stem]
    path, raw, owner = component._PENDING_RESEARCH[markers[0].stem]
    assert path == leftovers[0]
    assert not component._close_pending(raw, owner), "only deletion may remain pending, never an open descriptor"


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_interrupted_run_swept_after_owner_dies
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("retry_type", [None, PermissionError, asyncio.CancelledError])
@pytest.mark.parametrize("primary", ["none", "ledger-broken", "cancelled"])
def test_unlink_cancellation_and_retry_boundaries_are_reported(listed, monkeypatch, caplog,
                                                             abort_type, retry_type, primary):
    abort, retry, original, raised, attempts, failures = _unlink_fault(listed, monkeypatch, abort_type,
                                                                       retry_type, primary)
    # LEAD NOTE 2026-12-10 (rescomp fu3 GREEN): per-step bounded retry; at most 3 attempts, effect completed, first stop re-raised, nothing left.
    assert len(attempts) <= 3
    assert failures == ([abort] + [retry] * (len(attempts) - 1) if retry is not None else [abort])
    assert_cleanup_reported(caplog, raised)
    if original is raised:
        assert_cleanup_reported(caplog, original)
    if retry is not None:
        # LEAD NOTE 2026-12-10 (rescomp fu3 ruling 2): retries exhausted keep the scratch file and its marker; the next research call completes both.
        _assert_kept_for_recovery(listed)
        assert invoke("echa_example")["ok"]
    assert _scratch_state(listed) == ([], [], [])
    warnings = [record for record in caplog.records
                if getattr(record, "code", None) == "G6_E_RESEARCH_CLEANUP_FAILED"]
    assert len(warnings) >= (2 if retry is not None else 1), "each raised unlink failure must be reported"


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_interrupted_run_swept_after_owner_dies
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("retry_type", [PermissionError, asyncio.CancelledError])
def test_exhausted_unlink_retries_are_completed_by_doctor(listed, monkeypatch, caplog, abort_type, retry_type):
    # LEAD NOTE 2026-12-10 (rescomp fu3 ruling 2): g6 doctor's research cleanup check completes kept scratch and its marker.
    from g6.cli import doctor
    from g6.research import component

    _, _, _, raised, _, _ = _unlink_fault(listed, monkeypatch, abort_type, retry_type, "none")
    assert_cleanup_reported(caplog, raised)
    _assert_kept_for_recovery(listed)
    check = doctor._research_cleanup()
    assert (check.status, check.detail) == ("warn", f"{component.CLEANUP_FAILED}: completed 1 pending research cleanup(s)")
    assert _scratch_state(listed) == ([], [], [])


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_interrupted_run_swept_after_owner_dies
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("retry_type", [PermissionError, asyncio.CancelledError])
@pytest.mark.parametrize("primary", ["none", "ledger-broken", "cancelled"])
def test_unlink_completed_on_the_last_attempt_leaves_nothing(listed, monkeypatch, caplog,
                                                             abort_type, retry_type, primary):
    # LEAD NOTE 2026-12-10 (rescomp fu3 ruling 2): the fake succeeds on attempt 3; nothing left, no marker, first stop re-raised (identity checked in _unlink_fault).
    abort, retry, original, raised, attempts, failures = _unlink_fault(listed, monkeypatch, abort_type, retry_type,
                                                                       primary, third_succeeds=True)
    assert len(attempts) <= 3
    assert failures == [abort, retry]
    assert_cleanup_reported(caplog, raised)
    assert _scratch_state(listed) == ([], [], [])
