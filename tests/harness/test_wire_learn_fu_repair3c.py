# SPDX-License-Identifier: Apache-2.0
"""Repair 3 correction: literal writes must identify the file ordinary execution opens."""
import builtins
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.workforce import bench, coding_learning as cl

from . import test_wire_learn_fu_repair2 as fu2
from . import test_wire_learn_fu_repair3 as fu3

world = fu2.world
CHANGED = "G6_E_WORKFORCE_PROBE_CONTENT_CHANGED:"


@pytest.mark.usefixtures("declared_mcp_grants")
def test_clean_tree_still_replays_through_existing_mcp_door(tmp_path, monkeypatch):
    # Reuse the complete create -> clarify -> consent -> patch -> close -> MCP status
    # scenario. Its execution adapter reads ordinary paths and evaluates the patched function.
    fu3.test_existing_mcp_grant_door_replays_the_change_at_close(tmp_path, monkeypatch, committed=False)


def _identity(stat):
    return stat.st_dev, stat.st_ino


def _assert_ordinary_identity(copy, tree):
    for name, data in tree.items():
        with open(bench._literal_path(copy / name), "rb") as literal, open(copy / name, "rb") as ordinary:
            assert _identity(os.fstat(literal.fileno())) == _identity(os.fstat(ordinary.fileno()))
            assert ordinary.read() == data


@pytest.mark.skipif(os.name != "nt", reason="Windows literal versus ordinary path semantics")
@pytest.mark.parametrize("name", ["policy.py.", "policy.py ", "aux.py", "con.py", "pkg/con.py"])
def test_windows_name_is_identical_through_ordinary_path_or_refused(tmp_path, name):
    copy = tmp_path / "repo"
    copy.mkdir()
    tree = {"a/first.py": b"FIRST = True\n", name: b"VALUE = 1\n"}
    try:
        bench._materialize(copy, tree.items())
    except ValueError as exc:
        assert str(exc).startswith(CHANGED)
        assert list(bench._literal_path(copy).iterdir()) == [], "refusal left entries from the write"
    else:
        _assert_ordinary_identity(copy, tree)
        assert name not in ("policy.py.", "policy.py "), "ordinary Win32 paths translate these names"


@pytest.mark.skipif(os.name != "nt", reason="Windows aliases and streams")
@pytest.mark.parametrize("names", [
    ("POLICY.py", "policy.py"),
    ("pkg/one.py", "PKG/two.py"),
    ("pkg/policy.py", "pkg\\policy.py"),
    ("policy.py", "policy.py:stream"),
], ids=["case_file", "case_directory", "backslash", "stream"])
def test_windows_collapsed_or_stream_tree_is_refused_and_removed(tmp_path, names):
    copy = tmp_path / "repo"
    copy.mkdir()
    tree = {"a/first.py": b"FIRST = True\n", **{name: b"VALUE = 1\n" for name in names}}
    with pytest.raises(ValueError, match=CHANGED):
        bench._materialize(copy, tree.items())
    assert list(bench._literal_path(copy).iterdir()) == []


def _ordinary_stat_fault(monkeypatch, name, fault):
    """Fault only the ordinary read handle's stat, keeping literal writes and rollback real."""
    real_open, real_fstat = builtins.open, os.fstat
    ordinary_fds = set()

    def opening(path, mode="r", *args, **kwargs):
        stream = real_open(path, mode, *args, **kwargs)
        if (not isinstance(path, int) and Path(path).name == name and mode == "rb"
                and not os.fspath(path).startswith("\\\\?\\")):
            ordinary_fds.add(stream.fileno())
        elif hasattr(stream, "fileno"):
            ordinary_fds.discard(stream.fileno())
        return stream

    def stat(fd):
        actual = real_fstat(fd)
        if fd not in ordinary_fds:
            return actual
        if fault == "stat_error":
            raise OSError("ordinary file identity unavailable")
        return SimpleNamespace(st_dev=actual.st_dev + (fault == "device"),
                               st_ino=actual.st_ino + (fault == "inode"))

    monkeypatch.setattr(builtins, "open", opening)
    monkeypatch.setattr(os, "fstat", stat)


@pytest.mark.parametrize("fault", ["device", "inode", "stat_error"])
def test_ordinary_identity_failure_refuses_and_rolls_back_all_created_entries(tmp_path, monkeypatch, fault):
    copy = tmp_path / "repo"
    copy.mkdir()
    (copy / "keep").mkdir()
    _ordinary_stat_fault(monkeypatch, "policy.py", fault)
    with pytest.raises(ValueError, match=CHANGED):
        bench._materialize(copy, [("a/first.py", b"FIRST = True\n"), ("new/policy.py", fu2.BASE)])
    assert sorted(p.name for p in copy.iterdir()) == ["keep"]
    assert list((copy / "keep").iterdir()) == []


def test_ordinary_open_failure_refuses_and_rolls_back(tmp_path, monkeypatch):
    copy = tmp_path / "repo"
    copy.mkdir()
    real_open = builtins.open

    def opening(path, mode="r", *args, **kwargs):
        if not isinstance(path, int) and Path(path).name == "policy.py" and mode == "rb":
            raise OSError("ordinary path cannot be opened")
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", opening)
    with pytest.raises(ValueError, match=CHANGED):
        bench._materialize(copy, [("a/first.py", b"FIRST = True\n"), ("new/policy.py", fu2.BASE)])
    assert list(copy.iterdir()) == []


def test_close_identity_mismatch_records_refusal_and_never_executes(world, monkeypatch):
    wf, mid, standard = world
    fu2.r1._permit(wf, standard, fu2._expected({"policy.py": fu2.BASE}))
    fu2.r1._active(wf)
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *args: {
        "content": {"files": {}}, "artifact_id": "patch", "run_id": "run"})
    _ordinary_stat_fault(monkeypatch, "policy.py", "inode")
    cleanup_trees = []
    real_temporary = cl.tempfile.TemporaryDirectory

    class InspectCleanup(real_temporary):
        def __exit__(self, *args):
            cleanup_trees.append(list(bench._literal_path(Path(self.name) / "repo").iterdir()))
            return super().__exit__(*args)

    monkeypatch.setattr(cl.tempfile, "TemporaryDirectory", InspectCleanup)
    seen = fu2._observe(monkeypatch)
    row = cl.at_close(wf, mid)
    [finding] = row["review"]["probes"]
    assert finding["status"] == cl.NOT_RUN, finding
    assert finding["reason"].startswith(CHANGED)
    assert seen == []
    assert cleanup_trees == [[]]
