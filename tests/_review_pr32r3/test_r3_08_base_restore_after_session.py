# Review 3 of PR #32, finding R3-08: ``_workspace`` now yields INSIDE ``_base_revision`` (investigator.py 286-288), so the
# base revision's restore (repo_tests 4440-4443: write each file's copied bytes back, or unlink it) runs on base/ AFTER
# the session wrote in the workspace. A file the patch adds is removed from base/ and written back on exit. A session that
# makes a folder of that name (the Write tool makes parent folders) makes the restore raise on exit; the error leaves
# ``_workspace`` and the outer handler (investigator.py 718-719) replaces the true stop reason, "refused workspace edits",
# with "investigation unavailable (<Class>)". At 9afa46ae the restore ran before the session, on the copy that was then
# copied to base/. Real bounded copies of a scratch git repository; no probe runs (the runner fails the test if called).
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile

import pytest

from g6.workforce import repo_tests


def git(repo, *args):
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
           "GIT_AUTHOR_NAME": "r", "GIT_AUTHOR_EMAIL": "r@example.invalid",
           "GIT_COMMITTER_NAME": "r", "GIT_COMMITTER_EMAIL": "r@example.invalid"}
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          env=env, timeout=60).stdout.strip()


@pytest.fixture
def change(tmp_path, monkeypatch):
    if shutil.which("git") is None:
        pytest.skip("not run: git is not installed")
    from g6.harness import verification_search

    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8", newline="\n")
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    base = git(repo, "rev-parse", "HEAD")
    (repo / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8", newline="\n")
    (repo / "src" / "new.py").write_text("X = 1\n", encoding="utf-8", newline="\n")
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))

    def never(*args, **kwargs):
        pytest.fail("no probe may run in a round that edited base/")
    monkeypatch.setattr(verification_search, "_run_check", never)
    return repo_tests.change(repo, base)


def investigate(change, write):
    from g6.harness import investigator as inv

    session = inv.ScriptedSession([write])
    return inv.investigate(change, "add returns the sum of two integers.",
                           session_factory=inv.SessionFactory({"codex": lambda: session}),
                           budget=inv.InvestigationBudget(max_rounds=1, wall_s=120))


def test_finding_a_folder_where_the_patch_adds_a_file_is_reported_as_the_refused_edit_it_is(change):
    def write(request):
        target = request.workspace / "base" / "src" / "new.py" / "x.py"
        target.parent.mkdir(parents=True)
        target.write_text("x = 1\n", encoding="utf-8")
    report = investigate(change, write)
    assert any(row["path"].startswith("base/src/new.py") for row in report.refused), report.refused
    # observed: "investigation unavailable (PermissionError)": the restore of base/src/new.py raised on exit
    assert report.stop_reason == "refused workspace edits", (report.stop_reason, report.refused)


def test_control_an_overwritten_base_file_is_reported_as_a_refused_edit(change):
    def write(request):
        (request.workspace / "base" / "src" / "calc.py").write_text("tampered = 1\n", encoding="utf-8")
    report = investigate(change, write)
    assert report.stop_reason == "refused workspace edits", (report.stop_reason, report.refused)
    assert [row["path"] for row in report.refused] == ["base/src/calc.py"]
