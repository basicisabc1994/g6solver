"""Review PR31 F3/F4: copies made by the release (no state record) and the plugin sync tool on a clone.

Home, cwd and G6_HOME are all under tmp_path; no client program is started (subprocess.run is replaced).
"""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.cli import main, setup
from g6.core import skills

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("review_pr31_sync", ROOT / "tools/sync_plugin_skill.py")
sync = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync)

# LEAD NOTE 2026-11-30 (R-F3, D-3, D-12): added by the lead. The reviewer built the "release copy" from a fixture
# tree that is in no release (X6); the corrected node reads the guide of a listed source from git instead.
RELEASE = "1744ed4004ad27ca4504ddec82aaca961f5230a3"  # a source the shipped list names (D-12)
RELEASE_GUIDE = "src/g6/skills/using-g6"


def _git(*args: str) -> bytes:
    """Popen, not subprocess.run: the world fixture replaces run."""
    try:
        process = subprocess.Popen(["git", "-C", str(ROOT), *args], stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL)
    except OSError:
        return b""
    out, _ = process.communicate(timeout=60)
    return out if process.returncode == 0 else b""


@pytest.fixture
def world(tmp_path, monkeypatch):
    home, project = tmp_path / "home", tmp_path / "project"
    home.mkdir()
    project.mkdir()
    monkeypatch.chdir(project)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    guide = tmp_path / "package" / skills.GUIDE
    guide.mkdir(parents=True)
    (guide / "SKILL.md").write_bytes(b"release instructions\n")
    monkeypatch.setattr(skills, "guide_dir", lambda: guide)
    monkeypatch.setattr(skills, "components_with_skills", lambda: [])
    monkeypatch.setattr(skills, "vendor_sources", lambda: {})
    monkeypatch.setattr(skills, "vendor_dir", lambda: tmp_path / "unused-superpowers")
    monkeypatch.setattr(setup, "STEPS", ())
    monkeypatch.setattr(setup, "codex_agents", lambda *args: None)
    monkeypatch.setattr("g6.core.outside.find_program", lambda name: "fake-client")
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: SimpleNamespace(returncode=0))
    return home, guide


def test_control_a_copy_this_version_installed_is_refreshed_by_setup(world):
    home, guide = world
    target = home / ".claude" / "skills" / skills.GUIDE
    assert main(["skills", "install", "--user"]) == 0
    assert (target / "SKILL.md").read_bytes() == b"release instructions\n"
    (guide / "SKILL.md").write_bytes(b"this version's instructions\n")
    assert main(["setup", "--client", "claude", "--refuse-unconfined"]) == 0
    assert (target / "SKILL.md").read_bytes() == b"this version's instructions\n"


def test_setup_refreshes_the_unchanged_copy_the_release_installed(world, capsys):
    home, guide = world
    target = home / ".claude" / "skills" / skills.GUIDE
    # LEAD NOTE 2026-11-30 (R-F3, D-3, X6): the reviewer copied the fixture's guide (bytes in no release) with a
    # plain copytree. Only a tree a release installed is refreshed, so the destination is the release's guide from git.
    names = _git("ls-tree", "-r", "--name-only", RELEASE, "--", RELEASE_GUIDE).decode("utf-8").splitlines()
    if not names:
        pytest.skip("this clone cannot read the release's guide from git")
    for name in names:
        path = target / Path(name).relative_to(RELEASE_GUIDE)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(_git("show", f"{RELEASE}:{name}"))
    (guide / "SKILL.md").write_bytes(b"this version's instructions\n")
    code = main(["setup", "--client", "claude", "--refuse-unconfined"])
    out = capsys.readouterr().out
    # LEAD NOTE 2026-11-30 (R-F3, D-3): the reviewer accepted a refresh or a non-zero exit. A copy an earlier
    # release installed is G6's: setup exits 0, refreshes it, gives it its record and says UPDATED.
    assert code == 0, out
    assert (target / "SKILL.md").read_bytes() == b"this version's instructions\n", out
    assert sorted(p.name for p in target.iterdir()) == [".g6-installed.json", "SKILL.md"], out
    assert "using-g6: G6_SKILL_UPDATED" in out and "not refreshed" not in out


def test_control_a_copy_in_no_release_stays_kept_and_setup_says_how_to_refresh_it(world, capsys):
    # LEAD NOTE 2026-11-30 (R-F3, D-3): a control the lead adds; the reviewer had none for a recordless copy that is
    # in no release. Such a tree stays kept, setup still exits 0, and it names the command that refreshes the guide.
    home, guide = world
    target = home / ".claude" / "skills" / skills.GUIDE
    target.parent.mkdir(parents=True)
    shutil.copytree(guide, target, ignore=shutil.ignore_patterns("__pycache__"))
    (guide / "SKILL.md").write_bytes(b"this version's instructions\n")
    code = main(["setup", "--client", "claude", "--refuse-unconfined"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert (target / "SKILL.md").read_bytes() == b"release instructions\n"
    assert "using-g6: G6_SKILL_KEPT_PERSONAL" in out and "using-g6: not refreshed" in out
    assert str(target) in out and "g6 skills install using-g6 --user" in out


def test_plugin_write_makes_a_clones_drifted_copy_equal(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    source, shipped = tmp_path / "src-guide", tmp_path / "plugin-guide"
    (source / "references").mkdir(parents=True)
    (source / "SKILL.md").write_bytes(b"guide v2\n")
    (source / "references" / "a.md").write_bytes(b"reference\n")
    # A clone: the committed plugin copy is plain files, one commit behind the source, with no state on this machine.
    (shipped / "references").mkdir(parents=True)
    (shipped / "SKILL.md").write_bytes(b"guide v1\n")
    (shipped / "references" / "a.md").write_bytes(b"reference\n")
    assert sync.problems(source, shipped) == ["SKILL.md differs"]
    monkeypatch.setattr(sync, "SOURCE", source)
    monkeypatch.setattr(sync, "SHIPPED", shipped)
    bundle_source, bundle_shipped = tmp_path / "bundle-src", tmp_path / "bundle-plugin"
    for name, data in {"LICENSE": b"licence\n", "VENDORED.md": b"record\n", "skill/SKILL.md": b"skill\n"}.items():
        (bundle_source / name).parent.mkdir(parents=True, exist_ok=True)
        (bundle_source / name).write_bytes(data)
    monkeypatch.setattr(sync, "BUNDLE_SOURCE", bundle_source)
    monkeypatch.setattr(sync, "BUNDLE_SHIPPED", bundle_shipped)
    code = sync.main(["--write"])
    left = sync.problems(source, shipped)
    # The tool's own words: "--write makes the copy equal". It may refuse, but not exit 0 with the drift in place.
    # LEAD NOTE 2026-11-30 (R-F4, D-4): the reviewer accepted an equal copy or a non-zero exit. The repository tool
    # replaces the copy plainly: equal and exit 0, with no record file in the copy and nothing under G6_HOME.
    assert left == [] and code == 0, (code, left, capsys.readouterr().out)
    assert not (shipped / ".g6-installed.json").exists() and not (tmp_path / "state").exists()


def test_control_plugin_write_creates_an_absent_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    source, shipped = tmp_path / "src-guide", tmp_path / "plugin-guide"
    source.mkdir()
    (source / "SKILL.md").write_bytes(b"guide v2\n")
    sync.write(source, shipped)
    assert sync.problems(source, shipped) == []
