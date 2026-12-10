# SPDX-License-Identifier: Apache-2.0
"""Distinguish peer absence from unreachable storage during dead-owner sweeps."""
from __future__ import annotations

import errno
import os
from pathlib import Path
import shutil

import pytest


@pytest.fixture
def scratch(monkeypatch, tmp_path):
    from g6.research import component

    run = tmp_path / "research" / "scratch" / f"4242-100-{'0' * 32}"
    run.mkdir(parents=True)
    (run / "ledger.jsonl").write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(component, "_scratch_folder", lambda: run.parent)
    monkeypatch.setattr(component, "_process_start", lambda pid: None)
    return run


def assert_pending(check):
    assert check.status == "warn", check
    assert "pending" in check.detail and "1 unresolved" in check.detail, check
    assert "no abandoned" not in check.detail
    assert "clean" not in check.detail.replace("cleanup", "")


def failed_removal(monkeypatch, run, failure):
    """Fail deletion, then inject only the run's post-deletion lstat observation."""
    from g6.research import component

    real_lstat = os.lstat
    removing = []
    elapsed = []

    def denied(path, *args, **kwargs):
        if Path(path) == run:
            removing.append(path)
            raise PermissionError(errno.EACCES, "deletion pending")
        raise AssertionError("unexpected removal")

    def observed(path, *args, **kwargs):
        if removing and Path(path) == run:
            raise failure
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", denied)
    monkeypatch.setattr(os, "lstat", observed)
    monkeypatch.setattr(component.time, "monotonic", lambda: sum(elapsed))
    monkeypatch.setattr(component.time, "sleep", elapsed.append)
    return removing


@pytest.mark.parametrize("error", [errno.ENOENT, errno.ENOTDIR], ids=["ENOENT", "ENOTDIR"])
@pytest.mark.parametrize("winerror", [None, 2, 3])
def test_explicit_peer_absence_is_not_pending(scratch, monkeypatch, error, winerror):
    from g6.cli.doctor import _research_cleanup
    from g6.research import component

    if winerror is not None and os.name != "nt":
        pytest.skip("Windows OSError translation is required")
    failure = OSError(error, "peer removed run", "run", winerror)
    # Windows maps 2/3 to ENOENT; exercise the ruled ENOTDIR branch too.
    failure.errno = error
    with monkeypatch.context() as fault:
        removing = failed_removal(fault, scratch, failure)
        assert component._sweep_research_scratch(scratch.parent) == (0, 0)
        removing.clear()
        assert _research_cleanup().status == "ok"
    assert (scratch / "ledger.jsonl").read_text(encoding="utf-8") == "{}\n"


@pytest.mark.skipif(os.name != "nt", reason="real Windows OSError translation is required")
@pytest.mark.parametrize("winerror", [53, 67, 15, 161, 206])
def test_unreachable_storage_is_pending_and_doctor_warns(scratch, monkeypatch, winerror):
    from g6.cli.doctor import _research_cleanup
    from g6.research import component

    failure = OSError(None, "storage unreachable", "run", winerror)
    assert failure.errno == errno.ENOENT
    with monkeypatch.context() as fault:
        removing = failed_removal(fault, scratch, failure)
        assert component._sweep_research_scratch(scratch.parent) == (0, 1)
        removing.clear()
        assert_pending(_research_cleanup())
    assert (scratch / "ledger.jsonl").read_text(encoding="utf-8") == "{}\n"


@pytest.mark.parametrize("owner", ["dead", "live", "unreadable"])
@pytest.mark.parametrize("observation", ["unreachable", "denied"])
def test_unreadable_after_iterdir_is_pending_only_for_dead_owner(scratch, monkeypatch, owner, observation):
    from g6.cli.doctor import _research_cleanup
    from g6.research import component

    if observation == "unreachable" and os.name != "nt":
        pytest.skip("real Windows OSError translation is required")
    failure = (OSError(None, "storage unreachable", "run", 53) if observation == "unreachable"
               else PermissionError(errno.EACCES, "run unreadable"))
    # LEAD NOTE 2026-12-10 (rcfu3 fu3 repair 3 correction): the sweep reads the enumerated entry with Path.lstat
    # (component.py near :520), which on Python 3.12 calls os.stat(follow_symlinks=False), never os.lstat; the fault
    # is injected on Path.lstat for the scratch entry only, so it reaches production. Every assert is unchanged.
    real_iterdir, real_lstat = Path.iterdir, Path.lstat
    enumerated = []

    def listed(path):
        entries = list(real_iterdir(path))
        if path == scratch.parent:
            enumerated.append(True)
        return iter(entries)

    def unreadable(self, *args, **kwargs):
        if enumerated and self == scratch:
            raise failure
        return real_lstat(self, *args, **kwargs)

    def process_start(pid):
        if owner == "unreadable":
            raise OSError("owner unreadable")
        return None if owner == "dead" else 100

    def forbidden(*args, **kwargs):
        pytest.fail("unreadable entry reached deletion or retry wait")

    monkeypatch.setattr(component, "_process_start", process_start)
    with monkeypatch.context() as fault:
        fault.setattr(Path, "iterdir", listed)
        fault.setattr(Path, "lstat", unreadable)
        fault.setattr(shutil, "rmtree", forbidden)
        fault.setattr(component.time, "sleep", forbidden)
        assert component._sweep_research_scratch(scratch.parent) == (0, 1 if owner == "dead" else 0)
        check = _research_cleanup()
    if owner == "dead":
        assert_pending(check)
    else:
        assert check.status == "ok", check
    assert (scratch / "ledger.jsonl").read_text(encoding="utf-8") == "{}\n"


def test_peer_removal_after_iterdir_is_not_pending(scratch, monkeypatch):
    from g6.cli.doctor import _research_cleanup
    from g6.research import component

    real_iterdir = Path.iterdir

    def listed(path):
        entries = list(real_iterdir(path))
        if scratch in entries:
            shutil.rmtree(scratch)
        return iter(entries)

    monkeypatch.setattr(Path, "iterdir", listed)
    assert component._sweep_research_scratch(scratch.parent) == (0, 0)
    assert not scratch.exists()
    assert _research_cleanup().status == "ok"


@pytest.mark.skipif(os.name != "nt", reason="real Windows OSError translation is required")
@pytest.mark.parametrize("winerror,pending", [(2, 0), (3, 0), (53, 1), (67, 1), (15, 1), (161, 1), (206, 1)])
def test_unreachable_scratch_listing_is_not_absence(scratch, monkeypatch, winerror, pending):
    from g6.cli.doctor import _research_cleanup
    from g6.research import component

    real_iterdir = Path.iterdir

    def listed(path):
        if path == scratch.parent:
            raise OSError(None, "listing unavailable", "scratch", winerror)
        return real_iterdir(path)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "iterdir", listed)
        assert component._sweep_research_scratch(scratch.parent) == (0, pending)
        check = _research_cleanup()
    if pending:
        assert_pending(check)
    else:
        assert check.status == "ok", check
    assert scratch.is_dir()
