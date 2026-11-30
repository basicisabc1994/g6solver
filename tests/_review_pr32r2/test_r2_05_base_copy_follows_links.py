# Review 2 of PR #32, finding R2-05: ``_workspace`` makes ``base/`` with ``shutil.copytree(original, workspace/"base")``
# (investigator.py 285), whose default follows every link to a folder, with no deadline and no byte or file cap.
# On POSIX the copy keeps a tracked link that resolves inside it (``repo_tests._copy_links``), so a repository holding
# ``docs/up -> ..`` makes copytree copy the repository into itself again at each level until the system refuses the
# path (about 40 levels of links); two such links double the work at every level.
# On Windows the real copy never holds a link (they are materialised or left out), so this test stands a junction in
# for the link POSIX keeps, in a stand-in copy. The junction targets only this test's own temporary folder.
from __future__ import annotations

import os
import shutil
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

from g6.workforce import repo_tests

pytestmark = pytest.mark.skipif(os.name != "nt", reason="the stand-in for a kept link is a Windows junction")


def run_workspace(tmp_path, monkeypatch, *, link: bool):
    import _winapi

    from g6.harness import investigator as mod

    repo = tmp_path / "user"
    (repo / "docs").mkdir(parents=True)
    (repo / "calc.py").write_text("x = 1\n", encoding="utf-8")
    change = repo_tests.Change(repo, "HEAD", "base", "head", ("calc.py",), {}, {}, ("calc.py",), ())
    seen = {"files": None, "error": None}
    junctions = []

    @contextmanager
    def copy(repo_, *, deadline, **kw):
        folder = Path(tempfile.mkdtemp(prefix="c", dir=tmp_path))
        target = folder / "r"
        (target / "docs").mkdir(parents=True)
        (target / "calc.py").write_text("x = 1\n", encoding="utf-8")
        if link:
            _winapi.CreateJunction(str(target), str(target / "docs" / "up"))   # stands in for docs/up -> ..
            junctions.append(target / "docs" / "up")
        try:
            yield target
        finally:
            base = folder / "base"
            if base.is_dir() and seen["files"] is None:
                seen["files"] = sorted(str(Path(d, f).relative_to(base)) for d, _, fs in os.walk(base) for f in fs)
            for one in [*junctions]:
                for where in (one, folder / "patch" / "docs" / "up"):
                    if os.path.lexists(where):
                        os.rmdir(where)          # removes the junction itself, never its target
            shutil.rmtree(folder, ignore_errors=True)

    @contextmanager
    def revision(change, copy, deadline, **kw):
        yield

    monkeypatch.setattr(repo_tests, "repository_copy", copy)
    monkeypatch.setattr(repo_tests, "_base_revision", revision)
    started = time.monotonic()
    try:
        with mod._workspace(change, time.monotonic() + 30):
            pass
    except Exception as exc:      # what copytree raised, if anything
        seen["error"] = type(exc).__name__
    seen["seconds"] = time.monotonic() - started
    return seen


def test_finding_the_base_copy_does_not_copy_the_repository_again_through_a_kept_link(tmp_path, monkeypatch):
    seen = run_workspace(tmp_path, monkeypatch, link=True)
    nested = [one for one in seen["files"] or [] if one.startswith(os.path.join("docs", "up"))]
    # observed: dozens of nested copies (docs\up\calc.py, docs\up\docs\up\calc.py, ...) before the path is refused
    assert not nested, (len(nested), nested[:3], seen["error"])


def test_control_without_a_link_the_base_copy_is_the_one_file(tmp_path, monkeypatch):
    seen = run_workspace(tmp_path, monkeypatch, link=False)
    assert seen["files"] == ["calc.py"] and seen["error"] is None


def test_control_the_copy_s_own_rule_keeps_a_link_to_its_parent_folder(tmp_path):
    # _copy_links removes a link only where _resolve_inside gives None; docs/up -> .. resolves to the copy's top.
    copy = tmp_path / "copy"
    (copy / "docs").mkdir(parents=True)
    assert repo_tests._resolve_inside(copy, "docs/up", {"docs/up": ".."}) == []
    assert repo_tests._resolve_inside(copy, "up", {"up": ".."}) is None
