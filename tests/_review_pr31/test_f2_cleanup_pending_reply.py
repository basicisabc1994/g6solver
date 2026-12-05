"""Review PR31 F2: with a retained cleanup journal, the next run answers INSTALLED/UPDATED without writing anything.

A staged file is held open by another reader (a scanner, an indexer, an editor), the ordinary Windows case in which a
rename and a delete are refused. Elsewhere the same refusal is injected. Everything is under tmp_path.
"""
from __future__ import annotations

import os
import warnings
from pathlib import Path

import pytest

from g6.skills import install


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    source = tmp_path / "source.md"
    source.write_bytes(b"instructions\n")
    return {"SKILL.md": source}


@pytest.fixture
def held(monkeypatch):
    """Hold the staged new/SKILL.md the way another reader does; close with ``held['close']()``."""
    box = {"handles": [], "on": True}
    original_write, original_rename, original_remove = install._write_bytes, Path.rename, install._remove_tree

    def write(path, data):
        original_write(path, data)
        if box["on"] and path.name == "SKILL.md" and path.parent.name == "new" and not box["handles"]:
            box["handles"].append(open(path, "rb"))

    def close():
        box["on"] = False
        for handle in box["handles"]:
            handle.close()

    box["close"] = close
    monkeypatch.setattr(install, "_write_bytes", write)
    if os.name != "nt":
        # POSIX allows renaming and deleting open files; inject the refusal a busy file gives on Windows.
        def rename(path, destination):
            if box["on"] and box["handles"] and path.name == "new":
                raise PermissionError(13, "in use")
            return original_rename(path, destination)

        def remove(path):
            if box["on"] and box["handles"] and path.name == "SKILL.md" and path.parent.name == "new":
                raise PermissionError(13, "in use")
            return original_remove(path)

        monkeypatch.setattr(Path, "rename", rename)
        monkeypatch.setattr(install, "_remove_tree", remove)
    yield box
    close()


def _first_run_fails_honestly(files, target):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with pytest.raises(OSError):
            install.install_files(files, target)
    assert not target.exists(), "fixture: the first run must leave no destination"
    pending = list((Path(os.environ["G6_HOME"]) / "skill-installs").glob("*.pending"))
    assert len(pending) == 1, "fixture: the first run must retain its cleanup journal"


def test_control_once_the_file_is_released_the_next_run_installs(files, tmp_path, held):
    target = tmp_path / "skills" / "using-g6"
    _first_run_fails_honestly(files, target)
    held["close"]()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        reply = install.install_files(files, target)
    assert reply.startswith(install.INSTALLED), reply
    assert (target / "SKILL.md").read_bytes() == b"instructions\n"


def test_reply_does_not_say_installed_while_the_destination_is_missing(files, tmp_path, held):
    target = tmp_path / "skills" / "using-g6"
    _first_run_fails_honestly(files, target)
    # LEAD NOTE 2026-11-30 (R-F2, D-2): the reviewer accepted an OSError, or any reply other than INSTALLED/UPDATED.
    # A retained cleanup journal now gives one distinct reply, G6_SKILL_NOT_INSTALLED, and no destination.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        reply = install.install_files(files, target)  # the file is still held
    assert reply.startswith("G6_SKILL_NOT_INSTALLED") and not target.exists(), reply
