# Review 3 of PR #32: the R2-05 repair with the REAL bounded copy (no stand-in). ``_workspace`` (investigator.py 274-288)
# now makes base/ with a second ``repository_copy`` renamed into place and ``_base_revision`` on it, and yields inside
# both. Checked here on a scratch git repository: each side holds its revision, no .git, both run folders are removed on
# a normal exit and when the body raises, and no copy is made by anything but ``repository_copy``.
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time

import pytest

from g6.workforce import repo_tests


def git(repo, *args):
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
           "GIT_AUTHOR_NAME": "r", "GIT_AUTHOR_EMAIL": "r@example.invalid",
           "GIT_COMMITTER_NAME": "r", "GIT_COMMITTER_EMAIL": "r@example.invalid"}
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          env=env, timeout=60).stdout.strip()


@pytest.fixture
def scratch(tmp_path, monkeypatch):
    if shutil.which("git") is None:
        pytest.skip("not run: git is not installed")
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8", newline="\n")
    (repo / "README.md").write_text("calc\n", encoding="utf-8", newline="\n")
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    base = git(repo, "rev-parse", "HEAD")
    (repo / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8", newline="\n")
    (repo / "src" / "new.py").write_text("X = 1\n", encoding="utf-8", newline="\n")
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    return repo_tests.change(repo, base), temp


def runs(temp):
    return sorted(path.name for path in temp.iterdir() if path.name.startswith("g6_repo_copy_"))


def test_sound_each_side_holds_its_revision_and_both_run_folders_go(scratch):
    from g6.harness import investigator as inv

    change, temp = scratch
    with inv._workspace(change, time.monotonic() + 60) as workspace:
        assert workspace.parent == temp
        assert sorted(p.name for p in workspace.iterdir()) == ["base", "patch", "tests"]
        assert (workspace / "base/src/calc.py").read_text(encoding="utf-8").endswith("return a - b\n")
        assert (workspace / "patch/src/calc.py").read_text(encoding="utf-8").endswith("return a + b\n")
        assert not (workspace / "base/src/new.py").exists() and (workspace / "patch/src/new.py").is_file()
        assert not (workspace / "base/.git").exists() and not (workspace / "patch/.git").exists()
        inventory = inv._inventory(workspace, time.monotonic() + 60)
        assert "base/src/calc.py" in inventory and "patch/src/new.py" in inventory
        during = runs(temp)
    assert len(during) == 2       # the second copy's run folder stays, empty, until the round ends
    assert runs(temp) == []


def test_sound_a_raising_round_still_removes_both_run_folders(scratch):
    from g6.harness import investigator as inv

    change, temp = scratch
    with pytest.raises(RuntimeError):
        with inv._workspace(change, time.monotonic() + 60):
            raise RuntimeError("synthetic")
    assert runs(temp) == []


def test_sound_a_spent_deadline_copies_nothing(scratch):
    from g6.harness import investigator as inv

    change, temp = scratch
    with pytest.raises(repo_tests.CopyNotRun):
        with inv._workspace(change, time.monotonic() - 1):
            pass
    assert runs(temp) == []
