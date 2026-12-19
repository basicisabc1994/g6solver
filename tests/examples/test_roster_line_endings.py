"""Byte-pinned roster examples survive a checkout with Windows line endings."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GIT = shutil.which("git")
pytestmark = pytest.mark.skipif(GIT is None, reason="git is required to test checkout line endings")


def test_roster_text_attributes_are_lf():
    tracked = subprocess.run(
        [GIT, "ls-files", "-z", "--", "examples/roster/"],
        cwd=ROOT, capture_output=True, text=True, check=True, timeout=20,
    )
    paths = [path for path in tracked.stdout.split("\0") if Path(path).suffix in {".json", ".csv", ".md"}]
    assert paths, "no roster text files found"
    attributes = subprocess.run(
        [GIT, "check-attr", "eol", "--", *paths],
        cwd=ROOT, capture_output=True, text=True, check=True, timeout=20,
    )
    assert attributes.stdout.splitlines() == [f"{path}: eol: lf" for path in paths]


@pytest.fixture(scope="module")
def windows_clone(tmp_path_factory):
    clone = tmp_path_factory.mktemp("windows-clone") / "repo"
    # Clone HEAD locally, but also apply the working attributes at checkout time:
    # this tests an uncommitted attribute fix without changing the source index.
    # No hard links: the throwaway clone owns its object files.
    done = subprocess.run(
        [GIT, "-c", "core.autocrlf=true", "-c", f"core.attributesFile={ROOT / '.gitattributes'}",
         "clone", "--no-hardlinks", str(ROOT), str(clone)],
        cwd=ROOT, capture_output=True, text=True, timeout=120,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return clone


@pytest.mark.parametrize("directory", ["", "hard", "hard/change"], ids=["cafe", "ward", "repair"])
def test_windows_clone_roster_checks(windows_clone, tmp_path, directory):
    demo = Path("examples/roster")
    case = demo / directory
    expected = case / "expected.json"
    reference = json.loads((windows_clone / expected).read_text(encoding="utf-8"))
    roster = tmp_path / "roster.json"
    roster.write_text(json.dumps(reference["roster"]), encoding="utf-8")
    command = [sys.executable, "-I", "-S", str(demo / "check_roster.py"),
               str(case / "problem.json"), str(roster), "--expected", str(expected)]
    if directory == "hard/change":
        command.append("--claimed-optimal")
    done = subprocess.run(
        command, cwd=windows_clone, capture_output=True, text=True, timeout=20,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "PASS input" in done.stdout
    if directory:
        assert '"rules_broken": 0' in done.stdout
    else:
        assert "Rules broken: 0" in done.stdout
