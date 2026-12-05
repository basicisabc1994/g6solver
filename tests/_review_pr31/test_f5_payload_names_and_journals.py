"""Review PR31 F5/F6: payload names Windows rewrites, and one unreadable journal of another destination.

Everything is under tmp_path; G6_HOME is a temporary folder.
"""
from __future__ import annotations

import os
import warnings
from pathlib import Path

import pytest

from g6.skills import install


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    path = tmp_path / "source.md"
    path.write_bytes(b"instructions\n")
    return path


def _quiet(call, *args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return call(*args, **kwargs)


def test_control_a_refused_payload_leaves_the_destination_usable(source, tmp_path):
    target = tmp_path / "skills" / "mine"
    with pytest.raises(OSError, match="G6_SKILL_SOURCE_INVALID"):
        _quiet(install.install_files, {"SKILL.md": source, "../escape.md": source}, target)
    assert not (tmp_path / "skills" / "escape.md").exists() and not (tmp_path / "escape.md").exists()
    assert _quiet(install.install_files, {"SKILL.md": source}, target) == install.INSTALLED


@pytest.mark.parametrize("name", ["notes.", "notes ", "NUL", "ab:cd", "nested./data.txt"])
def test_a_name_windows_rewrites_does_not_block_the_destination_for_good(source, tmp_path, name):
    target = tmp_path / "skills" / "mine"
    # LEAD NOTE 2026-11-30 (R-F5, D-5): the reviewer ran this on Windows only (skipif removed) and accepted either a
    # success under the exact name or any OSError. Such a name is refused on every platform, before any journal.
    with pytest.raises(OSError, match="G6_SKILL_SOURCE_INVALID"):
        _quiet(install.install_files, {"SKILL.md": source, name: source}, target)
    assert not list((Path(os.environ["G6_HOME"]) / "skill-installs").glob("*.pending"))
    assert _quiet(install.install_files, {"SKILL.md": source}, target) == install.INSTALLED
    assert (target / "SKILL.md").read_bytes() == b"instructions\n"


def test_control_no_stray_journal_installs(source, tmp_path):
    assert _quiet(install.install_files, {"SKILL.md": source}, tmp_path / "skills" / "mine") == install.INSTALLED


def test_an_unreadable_journal_of_another_destination_is_named(source, tmp_path):
    root = Path(os.environ["G6_HOME"]) / "skill-installs"
    root.mkdir(parents=True)
    stray = root / ("ab" * 32 + ".pending")
    stray.write_bytes(b"\0\0\0 not json")
    # LEAD NOTE 2026-11-30 (R-F6, D-6): the reviewer accepted an install, or an OSError naming the journal or its
    # folder. An unreadable journal still stops installs; the refusal names the file, and its bytes stay as they are.
    with pytest.raises(OSError, match="G6_SKILL_RECOVERY_REQUIRED") as caught:
        _quiet(install.install_files, {"SKILL.md": source}, tmp_path / "skills" / "mine")
    assert str(stray) in str(caught.value), str(caught.value)
    assert stray.read_bytes() == b"\0\0\0 not json" and not (tmp_path / "skills" / "mine").exists()
