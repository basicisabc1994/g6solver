# SPDX-License-Identifier: Apache-2.0
"""Completion: allocation guards and one cleanup attempt budget per call."""
from __future__ import annotations

import asyncio
import errno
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


def assert_closed(allocated):
    for fd, _ in allocated:
        with pytest.raises(OSError) as caught:
            os.fstat(fd)
        assert caught.value.errno == errno.EBADF


def assert_scratch_recorded(home, allocated):
    markers = list((home / "research" / "pending-cleanup").glob("*.pending"))
    recorded = {json.loads(marker.read_text(encoding="utf-8"))["scratch"] for marker in markers}
    for _, path in allocated:
        assert not path.exists() or path.name in recorded


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_ordinary_allocation_control(home, monkeypatch, door):
    from g6.research import component

    allocate = component.tempfile.mkstemp
    allocated = []

    def allocated_file(*args, **kwargs):
        fd, name = allocate(*args, **kwargs)
        allocated.append((fd, Path(name)))
        return fd, name

    text = invoke(door, "echa_example")["result"]["ledger_jsonl"]
    monkeypatch.setattr(component.tempfile, "mkstemp", allocated_file)
    assert invoke(door, ledger_jsonl=text)["ok"]
    assert len(allocated) == 1
    assert_closed(allocated)
    assert not list((home / "research" / "scratch").glob("*.jsonl"))
    assert not list((home / "research" / "pending-cleanup").glob("*.pending"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("cleanup_denied", [False, True], ids=["cleanup", "cleanup-denied"])
def test_stop_on_every_allocation_line(home, monkeypatch, door, abort_type, cleanup_denied):
    """Removing the allocation guard leaks an fd at the first post-mkstemp line.

    Discover the actual executed lines, then inject once at each line before
    the fully constructed owner takes over. Include its constructors and the
    raw guard's constructor if it runs after allocation, so construction cannot
    hide a leak.
    """
    from g6.research import component

    text = invoke(door, "echa_example")["result"]["ledger_jsonl"]
    allocate, unlink, close = component.tempfile.mkstemp, Path.unlink, os.close
    ledger_code = component._ledger_file.__wrapped__.__code__
    allocation_codes = {ledger_code, component._RawClose.__init__.__code__,
                        component._OwnedStream.__init__.__code__, component._OwnerLock.__init__.__code__,
                        component._StreamExit.__init__.__code__, component._scratch_io.__wrapped__.__code__}
    boundaries = []
    allocated = []
    target = None
    visits = []
    abort = None
    fired = False

    def allocated_file(*args, **kwargs):
        fd, name = allocate(*args, **kwargs)
        allocated.append((fd, Path(name)))
        return fd, name

    def trace(frame, event, arg):
        nonlocal fired
        if event != "line" or not allocated:
            return trace
        ledger = frame
        while ledger is not None and ledger.f_code is not ledger_code:
            ledger = ledger.f_back
        if ledger is None or frame.f_code not in allocation_codes:
            return trace
        if isinstance(ledger.f_locals.get("owned_stream"), component._OwnedStream):
            return trace
        boundary = (frame.f_code, frame.f_lineno)
        visits.append(boundary)
        if target is None:
            boundaries.append(boundary)
        elif len(visits) - 1 == target:
            fired = True
            raise abort
        return trace

    def denied(path, *args, **kwargs):
        if path.parent == home / "research" / "scratch":
            raise PermissionError("scratch deletion denied")
        return unlink(path, *args, **kwargs)

    previous = sys.gettrace()
    try:
        with monkeypatch.context() as fault:
            fault.setattr(component.tempfile, "mkstemp", allocated_file)
            try:
                sys.settrace(trace)
                assert invoke(door, ledger_jsonl=text)["ok"]
            finally:
                sys.settrace(previous)
        assert boundaries and allocated
        assert_closed(allocated)
        allocated.clear()
        for target in range(len(boundaries)):
            visits.clear()
            abort = abort_type("allocation interrupted")
            fired = False
            with monkeypatch.context() as fault:
                fault.setattr(component.tempfile, "mkstemp", allocated_file)
                if cleanup_denied:
                    fault.setattr(Path, "unlink", denied)
                try:
                    sys.settrace(trace)
                    with pytest.raises(abort_type) as caught:
                        invoke(door, ledger_jsonl=text)
                finally:
                    sys.settrace(previous)
            assert fired and caught.value is abort
            assert_closed(allocated)
            assert_scratch_recorded(home, allocated)
            assert invoke(door, "echa_example")["ok"]
            assert not list((home / "research" / "scratch").glob("*.jsonl"))
            assert not list((home / "research" / "pending-cleanup").glob("*.pending"))
            allocated.clear()
    finally:
        sys.settrace(previous)
        # Release only the descriptors this test allocated, even on a RED run.
        for fd, path in allocated:
            try:
                close(fd)
            except OSError:
                pass
            unlink(path, missing_ok=True)
        for token, (path, _, _) in list(component._PENDING_RESEARCH.items()):
            if path.parent == home / "research" / "scratch":
                component._PENDING_RESEARCH.pop(token)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
def test_stop_before_cleanup_journals_without_a_second_entry(home, monkeypatch, door, abort_type):
    """Interrupted cleanup entry must be journalled, without re-entering cleanup."""
    from g6.research import component

    text = invoke(door, "echa_example")["result"]["ledger_jsonl"]
    allocate, unlink = component.tempfile.mkstemp, Path.unlink
    allocated, entries, removals = [], [], []
    ledger_code = component._ledger_file.__wrapped__.__code__
    abort = abort_type("cleanup entry interrupted")

    def allocated_file(*args, **kwargs):
        fd, name = allocate(*args, **kwargs)
        allocated.append((fd, Path(name)))
        return fd, name

    def trace(frame, event, arg):
        if (event == "call" and frame.f_code.co_name == "cleanup" and frame.f_back is not None
                and frame.f_back.f_code is ledger_code):
            entries.append(True)
            if len(entries) == 1:
                raise abort
        return trace

    def removed(path, *args, **kwargs):
        if path.parent == home / "research" / "scratch":
            removals.append(path)
        return unlink(path, *args, **kwargs)

    previous = sys.gettrace()
    try:
        with monkeypatch.context() as fault:
            fault.setattr(component.tempfile, "mkstemp", allocated_file)
            fault.setattr(Path, "unlink", removed)
            try:
                sys.settrace(trace)
                with pytest.raises(abort_type) as caught:
                    invoke(door, ledger_jsonl=text)
            finally:
                sys.settrace(previous)
        assert caught.value is abort and entries == [True]
        assert removals == [], "outer boundary re-entered cleanup"
        assert_closed(allocated)
        assert len(allocated) == 1 and allocated[0][1].exists()
        assert_scratch_recorded(home, allocated)
        assert len(list((home / "research" / "pending-cleanup").glob("*.pending"))) == 1
        assert invoke(door, "echa_example")["ok"]
        assert not allocated[0][1].exists()
        assert not list((home / "research" / "pending-cleanup").glob("*.pending"))
    finally:
        sys.settrace(previous)
        for _, path in allocated:
            path.unlink(missing_ok=True)
        for token, (path, _, _) in list(component._PENDING_RESEARCH.items()):
            if path.parent == home / "research" / "scratch":
                component._PENDING_RESEARCH.pop(token)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("retry_type", [PermissionError, asyncio.CancelledError])
@pytest.mark.parametrize("third_succeeds", [False, True], ids=["exhausted", "last-attempt"])
def test_refusal_gets_one_unlink_pass(home, monkeypatch, door, abort_type, retry_type, third_succeeds):
    """A stop replacing a refusal must not reset the physical unlink budget."""
    from g6.research import component

    text = invoke(door, "echa_example")["result"]["ledger_jsonl"]
    original = component._Refused(component.LEDGER_BROKEN, "ledger refused")
    abort, retry = abort_type("first deletion stop"), retry_type("retry failed")
    unlink = Path.unlink
    calls = []
    allocated = []
    allocate = component.tempfile.mkstemp

    def allocated_file(*args, **kwargs):
        fd, name = allocate(*args, **kwargs)
        allocated.append((fd, Path(name)))
        return fd, name

    def refused(*args, **kwargs):
        raise original

    def removed(path, *args, **kwargs):
        if path.parent == home / "research" / "scratch":
            calls.append(path)
            if len(calls) == 1:
                raise abort
            if not third_succeeds or len(calls) < 3:
                raise retry
        return unlink(path, *args, **kwargs)

    try:
        with monkeypatch.context() as fault:
            fault.setattr(component.tempfile, "mkstemp", allocated_file)
            fault.setattr(component, "_validate_echa_records", refused)
            fault.setattr(Path, "unlink", removed)
            with pytest.raises(abort_type) as caught:
                invoke(door, ledger_jsonl=text)
        assert caught.value is abort
        assert any(component.CLEANUP_FAILED in note and "_Refused" in note
                   for note in getattr(abort, "__notes__", []))
        assert len(calls) == 3, "cleanup repeated an already attempted unlink pass"
        assert_closed(allocated)
        assert_scratch_recorded(home, allocated)
        markers = list((home / "research" / "pending-cleanup").glob("*.pending"))
        assert len(markers) == (0 if third_succeeds else 1)
        assert allocated[0][1].exists() is (not third_succeeds)
        assert invoke(door, "echa_example")["ok"]
        assert not list((home / "research" / "scratch").glob("*.jsonl"))
        assert not list((home / "research" / "pending-cleanup").glob("*.pending"))
    finally:
        for _, path in allocated:
            unlink(path, missing_ok=True)
        for token, (path, _, _) in list(component._PENDING_RESEARCH.items()):
            if path.parent == home / "research" / "scratch":
                component._PENDING_RESEARCH.pop(token)
