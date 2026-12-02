# SPDX-License-Identifier: Apache-2.0
"""FR1-1: carry the absolute stage guard through real custody publication."""
import hashlib
import subprocess
import types
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

import pytest

from g6.core import component_process
from g6.harness import model_free_probes as mf, probe_custody as pc
from tests.harness.test_model_free_followup1 import retained_probe
from tests.harness.test_model_free_repair3 import clock as clock, run


@pytest.fixture
def custody_transport(monkeypatch, clock):
    root = Path.cwd() / ".build" / "home" / "completion_loop" / ("1" * 32)
    files, starts, reads = {}, [], []
    state = dict(stopped=False, hook=lambda event: None)

    @contextmanager
    def lock(index, guard=None):
        state["hook"]("lock")
        if guard is not None:
            guard()
        yield

    def read(path, expected=None, cap=pc.MAX_SOURCE_BYTES):
        reads.append(path)
        if path not in files:
            raise FileNotFoundError(path)
        body = files[path]
        digest = expected or files.get(path.with_suffix(".sha256"), b"").decode()
        if len(body) > cap or hashlib.sha256(body).hexdigest() != digest:
            raise ValueError("digest_mismatch")
        state["hook"]("read")
        return body

    def write(path, body):
        starts.append((path, clock[0], state["stopped"]))
        files[path] = body
        state["hook"](path)
        return len(body)

    def replace(source, target):
        starts.append((target, clock[0], state["stopped"]))
        files[target] = files.pop(source)
        state["hook"](target)

    monkeypatch.setattr(pc, "_session_folder", lambda folder: root)
    monkeypatch.setattr(pc, "_checked", lambda root, path: path)
    monkeypatch.setattr(pc, "contained", lambda root, path, **kwargs: path)
    monkeypatch.setattr(pc, "_locked", lock)
    monkeypatch.setattr(pc, "_read_bytes", read)
    monkeypatch.setattr(pc, "_manifests", lambda root: sorted(
        path for path in files if path.parent.name == "manifests" and path.suffix == ".json"))
    monkeypatch.setattr(Path, "exists", lambda path: path in files)
    monkeypatch.setattr(Path, "mkdir", lambda *args, **kwargs: None)
    monkeypatch.setattr(Path, "write_bytes", write)
    monkeypatch.setattr(pc.os, "replace", replace)
    monkeypatch.setattr(mf, "_person_report", lambda *args: None)
    return root, files, starts, reads, state


@pytest.mark.parametrize("retained", [False, True], ids=["new", "retained"])
@pytest.mark.parametrize("interruption", ["none", "time", "stop"])
@pytest.mark.parametrize("boundary", ["lock", "index", "blob", "output"])
def test_stage_custody_stops_at_each_boundary(monkeypatch, clock, custody_transport,
                                            retained, interruption, boundary):
    root, files, starts, reads, state = custody_transport
    tree, change, derived, old = retained_probe(monkeypatch)
    publications = []
    publishing = pc._publish

    def interrupt():
        if interruption == "time":
            clock[0] = 1060.25
        elif interruption == "stop":
            state["stopped"] = True

    def publish(root, path, body, *args):
        publications.append(path)
        publishing(root, path, body, *args)
        kind = {"blobs": "blob", "outputs": "output"}.get(path.parent.name, "index")
        if kind == boundary:
            interrupt()

    state["hook"] = lambda event: interrupt() if event == boundary == "lock" else None
    monkeypatch.setattr(pc, "_publish", publish)
    with component_process.window(300, stop_requested=lambda: state["stopped"]):
        if interruption == "stop":
            with pytest.raises(component_process.ExecutionInterrupted, match="operator requested stop"):
                run(mf.Derived() if retained else derived, change, folder=root, retained=[old] if retained else [])
        else:
            result = run(mf.Derived() if retained else derived, change, folder=root,
                         retained=[old] if retained else [])
            assert len(result.custody) == 1
            saved = result.custody[0]
            assert (saved.status, saved.reason) == (("saved", "none") if interruption == "none" else ("error", "io"))
            if interruption == "time":
                assert any(note["reason"] == "time" for note in result.not_reached)
                assert saved.artifacts == saved.source_bytes == saved.output_bytes == 0
                assert not result.retained
            else:
                assert result.retained
    assert all(at < 1060 and not stopped for _, at, stopped in starts), starts
    if interruption == "none":
        assert publications[-1].parent.name == "manifests"
        assert starts and reads
    else:
        assert not any(path.parent.name == "manifests" for path in publications)
        if boundary == "lock":
            assert not publications and not reads and not starts
        elif boundary == "index":
            assert len(publications) == 1
        elif boundary == "blob":
            assert publications[-1].parent.name == "blobs"
        else:
            assert publications[-1].parent.name == "outputs"


@pytest.mark.parametrize("interruption", ["none", "time", "stop"])
@pytest.mark.parametrize("kind", ["index", "blobs", "outputs", "manifests"])
@pytest.mark.parametrize("after_operation", [1, 2, 3, 4])
def test_each_custody_write_and_replace_rechecks_guard(clock, custody_transport,
                                                      interruption, kind, after_operation):
    root, files, starts, reads, state = custody_transport
    source = b"assert True"
    manifest = dict(review_sha256="a" * 64, artifact_sha256="b" * 64,
                    sources={"helper.py": b"helper"}, outputs={"stdout": b"output"})
    seen = []

    def hook(event):
        if not isinstance(event, Path):
            return
        event_kind = event.parent.name if event.parent.name != "probe_custody" else "index"
        if event_kind == kind:
            seen.append(event)
            if len(seen) == after_operation:
                if interruption == "time":
                    clock[0] = 1060.25
                elif interruption == "stop":
                    state["stopped"] = True

    def guard():
        if clock[0] >= 1060 or state["stopped"]:
            raise component_process.ExecutionInterrupted("recorded expired custody guard")

    state["hook"] = hook
    saved = pc.save(root, source, manifest, guard)
    assert all(at < 1060 and not stopped for _, at, stopped in starts), starts
    complete = interruption == "none" or (kind == "manifests" and after_operation == 4)
    assert (saved.status, saved.reason) == (("saved", "none") if complete else ("error", "io"))
    if complete:
        assert pc.load(root, saved.check_sha256) == source
    else:
        with pytest.raises(ValueError, match="io"):
            pc.load(root, hashlib.sha256(source).hexdigest())
        assert (saved.artifacts, saved.source_bytes, saved.output_bytes) == (0, 0, 0)
    # A completed reservation remains charged even when a later publication is withheld.
    index = root / "probe_custody" / ("a" * 64 + ".json")
    if kind != "index" or after_operation == 4:
        assert pc._index(index, "a" * 64)["output_bytes"] == len(b"output")
    # An interrupted index is withheld by the existing incomplete/digest handling.
    elif after_operation == 3 and interruption != "none":
        with pytest.raises(ValueError):
            pc._index(index, "a" * 64)


def test_guard_rechecks_after_index_preparation(monkeypatch, clock, custody_transport):
    root, files, starts, reads, state = custody_transport
    index = pc._index

    def prepared(*args):
        value = index(*args)
        clock[0] = 1061
        return value

    def guard():
        if clock[0] >= 1060:
            raise component_process.ExecutionInterrupted("recorded expiry during index preparation")

    monkeypatch.setattr(pc, "_index", prepared)
    saved = pc.save(root, b"check", dict(review_sha256="a" * 64, artifact_sha256="b" * 64), guard)
    assert (saved.status, saved.reason) == ("error", "io")
    assert not starts and not files


def test_guard_prevents_lock_start_after_path_preparation(monkeypatch, clock, custody_transport):
    root, files, starts, reads, state = custody_transport
    locks = []
    state["hook"] = lambda event: locks.append(event) if event == "lock" else None

    def checked(root, path):
        if path.name.endswith(".lock"):
            clock[0] = 1061
        return path

    def guard():
        if clock[0] >= 1060:
            raise component_process.ExecutionInterrupted("recorded expiry before lock")

    monkeypatch.setattr(pc, "_checked", checked)
    saved = pc.save(root, b"check", dict(review_sha256="a" * 64, artifact_sha256="b" * 64), guard)
    assert (saved.status, saved.reason) == ("error", "io")
    assert not locks and not starts and not files


def test_guard_rechecks_after_publication_path_checks(monkeypatch, clock, custody_transport):
    root, files, starts, reads, state = custody_transport

    def checked(root, path):
        if path.name.endswith(".sha256.new"):
            clock[0] = 1061
        return path

    def guard():
        if clock[0] >= 1060:
            raise component_process.ExecutionInterrupted("recorded expiry during path checks")

    monkeypatch.setattr(pc, "_checked", checked)
    saved = pc.save(root, b"check", dict(review_sha256="a" * 64, artifact_sha256="b" * 64), guard)
    assert (saved.status, saved.reason) == ("error", "io")
    assert not starts and not files


def test_unguarded_direct_caller_is_byte_identical(monkeypatch, clock, custody_transport):
    root, files, starts, reads, state = custody_transport
    baseline = types.ModuleType(pc.__name__)
    source = subprocess.check_output(["git", "show", "4891fb9c:src/g6/harness/probe_custody.py"], encoding="utf-8")
    exec(compile(source, "baseline_probe_custody.py", "exec"), baseline.__dict__)
    for name in ("_session_folder", "_checked", "contained", "_locked", "_read_bytes"):
        monkeypatch.setattr(baseline, name, getattr(pc, name))
    manifest = dict(review_sha256="a" * 64, artifact_sha256="b" * 64,
                    sources={"helper.py": b"helper"}, outputs={"stdout": b"output"}, metadata={"held": True})
    expected = baseline.save(root, b"check", manifest)
    expected_files, expected_starts = dict(files), list(starts)
    files.clear()
    starts.clear()
    actual = pc.save(root, b"check", manifest)
    assert asdict(actual) == asdict(expected)
    assert files == expected_files
    assert starts == expected_starts
