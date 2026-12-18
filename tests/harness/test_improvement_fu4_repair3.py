# SPDX-License-Identifier: Apache-2.0
"""Repair 3: unreadable locators are unknown; hint contention never consumes a position."""
import ctypes
import errno
import os
from contextlib import contextmanager
from pathlib import Path

import pytest

from g6.core.ledger import digest
from g6.core.storage import state_path
from g6.harness.workflow import _store, session_store as ss, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord
from tests.workflow.kit import PROJECT, TASK, started

SESSION = "d" * 64
OCCURRENCE = "f" * 64


class Cut(BaseException):
    """Stop after the approval append, before the atomic state publication."""


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def hook(record, run):
    return tw.append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                           data=dict(event="prompt", input_schema="valid"))


def decision(record, run, kind):
    data = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result=kind, generation=0)
    if kind == "approved":
        data["approval_sha256"] = "a" * 64
    return tw.append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown",
                           occurrence_id=OCCURRENCE, data=data)


def hint_path(record, run):
    name = "session-" + digest(["workflow.session_run", PROJECT, SESSION, TASK, run]) + ".json"
    return state_path("improvement", "record_approvals", name)


def positions(record):
    return sorted(e.data["seq"] for e in record.events() if e.data.get("session_id") == SESSION)


@contextmanager
def exclusive(paths):
    """A real Windows sharing violation; close only handles this test opened."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                  ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handles = []
    try:
        for path in paths:
            handle = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)
            assert handle not in (None, ctypes.c_void_p(-1).value), ctypes.get_last_error()
            handles.append(handle)
        yield
    finally:
        for handle in handles:
            kernel.CloseHandle(handle)


@pytest.mark.parametrize("kind", ["declined", "approved", "missing", "invalid"])
@pytest.mark.parametrize("fault", ["eacces", "sharing", "listing"])
def test_unreadable_hint_refuses_without_append_or_publication(record, monkeypatch, kind, fault):
    """Skipping an unreadable hint would reuse an approval's unpublished position in another run."""
    if fault == "sharing" and os.name != "nt":
        pytest.skip("Windows sharing violations")
    first = started(record)
    assert hook(record, first).seq == 0
    own_run = started(record, "approval")
    state = ss.session_path(record, SESSION)
    chain = record.run_chain(TASK, own_run).path
    replace = os.replace

    def cut(source, destination):
        if Path(destination) == state and b"candidate_approval" in chain.read_bytes():
            raise Cut
        return replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", cut)
        with pytest.raises(Cut):
            decision(record, own_run, kind)
    assert positions(record) == [0, 1]
    assert ss.load_session(record, SESSION, TASK)["next_seq"] == 1
    hint = hint_path(record, own_run)
    blocked = [hint]
    if kind == "approved":
        blocked.append(hint.parent / ("a" * 64 + ".json"))
    watched = [state, chain, record.run_chain(TASK, first).path, *blocked]
    before = {path: path.read_bytes() for path in watched}

    def refuse():
        with pytest.raises(_store.RecordUnreadable) as error:
            record.session_approval_runs(SESSION)
        assert error.value.code == "G6_E_WORKFLOW_RECORD_UNREADABLE"
        result = hook(record, first)
        assert result.status == "missing" and result.missing == ("record_unreadable",), result

    if fault == "sharing":
        with exclusive(blocked):
            refuse()
    else:
        read_bytes, iterdir = Path.read_bytes, Path.iterdir

        def read(path):
            if path in blocked:
                raise PermissionError(errno.EACCES, "injected unreadable locator")
            return read_bytes(path)

        def listing(path):
            if path == hint.parent:
                raise PermissionError(errno.EACCES, "injected unreadable hint directory")
            return iterdir(path)

        with monkeypatch.context() as patch:
            patch.setattr(Path, "read_bytes", read if fault == "eacces" else read_bytes)
            patch.setattr(Path, "iterdir", listing if fault == "listing" else iterdir)
            refuse()
    assert {path: path.read_bytes() for path in watched} == before
    assert positions(record) == [0, 1]
    assert hook(record, first).seq == 2


@pytest.mark.parametrize("error", [errno.ENOENT, errno.ENOTDIR])
def test_only_missing_hint_names_are_absent(record, monkeypatch, error):
    """Only explicit name absence may yield an empty discovery set."""
    folder = state_path("improvement", "record_approvals")
    lstat = os.lstat

    def missing(path, *args, **kwargs):
        if Path(path) == folder:
            raise OSError(error, "absent hint directory")
        return lstat(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", missing)
        assert record.session_approval_runs(SESSION) == ()
    run = started(record)
    assert hook(record, run).seq == 0


def test_identical_hint_is_never_replaced(record, monkeypatch):
    """An ordinary reader must not cause a replace failure for unchanged hint bytes."""
    run = started(record)
    assert hook(record, run).seq == 0
    path = hint_path(record, run)
    before = path.read_bytes()
    replace = os.replace

    def unchanged(source, destination):
        if Path(destination) == path:
            pytest.fail("identical hint must not call os.replace")
        return replace(source, destination)

    with monkeypatch.context() as patch, path.open("rb"):
        patch.setattr(os, "replace", unchanged)
        second = hook(record, run)
    assert second.status == "written" and second.seq == 1, second
    assert path.read_bytes() == before
    assert hook(record, run).seq == 2
    assert positions(record) == [0, 1, 2]


@pytest.mark.parametrize("fault", ["eacces", "reader"])
def test_refused_changed_hint_replace_leaves_no_gap(record, monkeypatch, fault):
    """A hint refusal before the ledger append must release only its own reservation."""
    if fault == "reader" and os.name != "nt":
        pytest.skip("reader handles block replacement on Windows")
    run = started(record)
    assert hook(record, run).seq == 0
    state = ss.session_path(record, SESSION)
    before = state.read_bytes()
    path = hint_path(record, run)
    path.write_bytes(b"{}")  # Readable, non-authoritative bytes that need replacing.
    replace = os.replace

    def refused(source, destination):
        if Path(destination) == path:
            raise PermissionError(errno.EACCES, "injected refused hint replace")
        return replace(source, destination)

    if fault == "reader":
        with path.open("rb"):
            result = hook(record, run)
    else:
        with monkeypatch.context() as patch:
            patch.setattr(os, "replace", refused)
            result = hook(record, run)
    assert result.status == "missing" and result.missing == ("record_unreadable",), result
    assert positions(record) == [0]
    assert state.read_bytes() == before
    assert ss.load_accounting(record, SESSION)["event_count"] == 1
    assert hook(record, run).seq == 1
    assert hook(record, run).seq == 2
    assert positions(record) == [0, 1, 2]


@pytest.mark.parametrize("kind", ["ordinary", "approved", "declined", "missing", "invalid"])
def test_hint_is_readable_before_the_positioned_ledger_append(record, monkeypatch, kind):
    """Removing or moving the pre-append hint write would strand an unpublished position."""
    run = started(record)
    append = _store._Open.append
    seen = []

    def checked(opened, event_kind, ident, body):
        if body.get("data", {}).get("session_id") == SESSION:
            import json

            assert json.loads(hint_path(record, run).read_bytes()) == {
                "projects": {PROJECT: {"project": PROJECT, "session": SESSION, "task": TASK, "run": run}}}
            seen.append(event_kind)
        return append(opened, event_kind, ident, body)

    monkeypatch.setattr(_store._Open, "append", checked)
    result = hook(record, run) if kind == "ordinary" else decision(record, run, kind)
    assert result.status == "written" and result.seq == 0, result
    assert seen == ["hook_observed" if kind == "ordinary" else "candidate_approval"]
