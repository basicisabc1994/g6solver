# SPDX-License-Identifier: Apache-2.0
"""FR3-1: each OS directory creation starts inside the same guard."""
import os
import subprocess
import types
from dataclasses import asdict
from pathlib import Path

import pytest

from g6.core import component_process
from g6.harness import model_free_probes as mf, probe_custody as pc
from g6.workforce import receipt_store
from tests.harness.test_model_free_followup1 import report_files as report_files
from tests.harness.test_model_free_followup1_repair1 import custody_transport as custody_transport
from tests.harness.test_model_free_followup1_repair2 import lock_transport as lock_transport
from tests.harness.test_model_free_repair3 import clock as clock, run

REAL_MKDIR = Path.mkdir


def directory_transport(monkeypatch, clock, existing, trigger, interruption, raced=False):
    directories, starts, stopped = {existing}, [], [False]

    def mkdir(path, mode=0o777):
        path = Path(path)
        starts.append((path, clock[0], stopped[0], mode))
        if path in directories:
            raise FileExistsError(str(path))
        if path.parent not in directories:
            raise FileNotFoundError(str(path))
        directories.add(path)
        if path == trigger:
            if interruption == "time":
                clock[0] = 1061
            elif interruption == "stop":
                stopped[0] = True
            if raced:
                raise FileExistsError(str(path))

    # Keep pathlib's implementation; replace only its OS transport and directory view.
    monkeypatch.setattr(Path, "mkdir", REAL_MKDIR)
    monkeypatch.setattr(Path, "is_dir", lambda path: path in directories)
    monkeypatch.setattr(os, "mkdir", mkdir)
    return directories, starts, stopped


@pytest.mark.parametrize("interruption", ["none", "time", "stop"])
@pytest.mark.parametrize("boundary", ["home", "completion_loop", "session", "probe_custody",
                                      "blobs", "outputs", "manifests"])
def test_custody_checks_each_directory(monkeypatch, clock, custody_transport, interruption, boundary):
    root, files, writes, reads, state = custody_transport
    targets = {"home": root.parents[1], "completion_loop": root.parent, "session": root,
               **{name: root / "probe_custody" / name for name in ("blobs", "outputs", "manifests")},
               "probe_custody": root / "probe_custody"}
    directories, starts, stopped = directory_transport(
        monkeypatch, clock, root.parents[2], targets[boundary], interruption)

    def guard():
        if clock[0] >= 1060 or stopped[0]:
            raise component_process.ExecutionInterrupted("recorded directory boundary", stopped=stopped[0])

    saved = pc.save(root, b"check", dict(review_sha256="a" * 64, artifact_sha256="b" * 64,
                                       outputs={"out": b"output"}), guard)
    assert targets[boundary] in directories
    assert (saved.status, saved.reason) == (("saved", "none") if interruption == "none" else ("error", "io"))
    late = [(str(path), at, stop) for path, at, stop, mode in starts if at >= 1060 or stop]
    assert not late, f"mkdir started after guard failed: {late}"
    assert all(at < 1060 and not stop for path, at, stop in writes)
    if interruption == "none":
        assert pc.load(root, saved.check_sha256) == b"check"
        assert next(mode for path, at, stop, mode in starts if path == root) == 0o700
        assert all(mode == 0o777 for path, at, stop, mode in starts if path != root)


@pytest.mark.parametrize("interruption", ["none", "time", "stop"])
@pytest.mark.parametrize("boundary", ["completion_loop", "session", "model_free_probes", "artifact"])
def test_report_checks_each_directory(monkeypatch, clock, report_files, interruption, boundary):
    folder, files = report_files
    target = folder / "model_free_probes" / ("e" * 64)
    targets = {"completion_loop": folder.parent, "session": folder,
               "model_free_probes": target.parent, "artifact": target}
    directories, starts, stopped = directory_transport(
        monkeypatch, clock, folder.parents[1], targets[boundary], interruption)
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if interruption == "stop":
            with pytest.raises(component_process.ExecutionInterrupted, match="operator requested stop"):
                run(mf.Derived(), folder=folder)
        else:
            result = run(mf.Derived(), folder=folder)
            assert bool(result.not_reached) is (interruption != "none")
    assert targets[boundary] in directories
    assert ("report.md" in files) is (interruption == "none")
    late = [(str(path), at, stop) for path, at, stop, mode in starts if at >= 1060 or stop]
    assert not late, f"mkdir started after guard failed: {late}"
    if interruption == "none":
        assert files["report.sha256"] == mf._hash(files["report.md"]).encode("ascii")


@pytest.mark.parametrize("interruption", ["none", "time", "stop"])
def test_concurrent_directory_counts_as_present(monkeypatch, clock, custody_transport, interruption):
    root, files, writes, reads, state = custody_transport
    directories, starts, stopped = directory_transport(
        monkeypatch, clock, root.parents[1], root.parent, interruption, raced=True)

    def guard():
        if clock[0] >= 1060 or stopped[0]:
            raise component_process.ExecutionInterrupted("recorded concurrent directory boundary")

    saved = pc.save(root, b"check", dict(review_sha256="a" * 64, artifact_sha256="b" * 64), guard)
    assert root.parent in directories
    assert saved.status == ("saved" if interruption == "none" else "error")
    assert all(at < 1060 and not stop for path, at, stop, mode in starts), starts


@pytest.mark.parametrize("interruption", ["none", "time", "stop"])
def test_real_lock_checks_each_missing_directory(monkeypatch, clock, lock_transport, interruption):
    events, state = lock_transport
    root = Path.cwd() / ".build" / "lock-parent" / "lock-child"
    directories, starts, stopped = directory_transport(
        monkeypatch, clock, root.parents[1], root.parent, interruption)

    def guard():
        if clock[0] >= 1060 or stopped[0]:
            raise component_process.ExecutionInterrupted("recorded recursive lock directory boundary")

    if interruption == "none":
        with receipt_store._locked(root / "index.json", guard):
            assert root in directories
        assert any(event[0] == "open" for event in events)
    else:
        with pytest.raises(component_process.ExecutionInterrupted, match="recursive lock directory"):
            with receipt_store._locked(root / "index.json", guard):
                pytest.fail("interrupted lock must not yield")
        assert not events
    assert all(at < 1060 and not stop for path, at, stop, mode in starts), starts


@pytest.mark.parametrize("explicit_none", [False, True])
def test_unguarded_mkdir_calls_and_bytes_are_unchanged(monkeypatch, clock, custody_transport, explicit_none):
    root, files, writes, reads, state = custody_transport
    baseline = types.ModuleType(pc.__name__)
    source = subprocess.check_output(["git", "show", "0ac3d033:src/g6/harness/probe_custody.py"], encoding="utf-8")
    exec(compile(source, "baseline_probe_custody.py", "exec"), baseline.__dict__)
    for name in ("_session_folder", "_checked", "contained", "_locked", "_read_bytes"):
        monkeypatch.setattr(baseline, name, getattr(pc, name))
    mkdirs = []
    monkeypatch.setattr(Path, "mkdir", lambda path, **kwargs: mkdirs.append((path, kwargs)))
    manifest = dict(review_sha256="a" * 64, artifact_sha256="b" * 64, outputs={"out": b"output"})
    arguments = {"guard": None} if explicit_none else {}
    expected = baseline.save(root, b"check", manifest, **arguments)
    expected_files, expected_writes, expected_mkdirs = dict(files), list(writes), list(mkdirs)
    files.clear()
    writes.clear()
    mkdirs.clear()
    actual = pc.save(root, b"check", manifest, **arguments)
    assert actual.status == expected.status == "saved"
    assert asdict(actual) == asdict(expected)
    assert files == expected_files and writes == expected_writes
    assert mkdirs == expected_mkdirs
    assert mkdirs[0] == (root, dict(parents=True, exist_ok=True, mode=0o700))
