"""Review PR31 F1: a link or junction anywhere ABOVE the skills folder (a relocated home, a dotfiles link).

Every folder here is under pytest's tmp_path; G6_HOME is a temporary folder; the real home is never opened.
"""
from __future__ import annotations

import os
import warnings
from pathlib import Path

import pytest

from g6.skills import install


def _link(link: Path, real: Path) -> None:
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(real), str(link))
    else:
        os.symlink(real, link, target_is_directory=True)


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    source = tmp_path / "source.md"
    source.write_bytes(b"instructions\n")
    return {"SKILL.md": source}


@pytest.fixture
def relocated(tmp_path):
    """tmp/home is a junction (symlink on POSIX) to tmp/disk-d/home, as a relocated profile folder is."""
    real = tmp_path / "disk-d" / "home"
    real.mkdir(parents=True)
    link = tmp_path / "home"
    _link(link, real)
    yield link, real
    if os.path.lexists(link):
        os.rmdir(link) if os.name == "nt" else os.unlink(link)


def test_control_plain_home_installs(files, tmp_path):
    target = tmp_path / "plain-home" / ".claude" / "skills" / "using-g6"
    assert install.install_files(files, target) == install.INSTALLED
    assert (target / "SKILL.md").read_bytes() == b"instructions\n"


def test_control_link_fixture_is_a_real_link(relocated):
    link, real = relocated
    (real / "probe").write_bytes(b"x")
    assert (link / "probe").read_bytes() == b"x"
    assert not install._plain(link)


def test_relocated_home_is_not_reported_as_a_kept_personal_skill(files, relocated):
    link, real = relocated
    target = link / ".claude" / "skills" / "using-g6"
    assert not os.path.lexists(target), "fixture: nothing personal is at the destination"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        reply = install.install_files(files, target)
    installed = (real / ".claude" / "skills" / "using-g6" / "SKILL.md").is_file()
    # Nothing was there. Either the skill is installed, or the reply must not say a personal skill was kept.
    # LEAD NOTE 2026-11-30 (R-F1, D-1): the reviewer accepted either an install or any reply other than KEPT.
    # A link above the skills folder is followed, so the install must land under the real folder as INSTALLED.
    assert installed and reply == install.INSTALLED, (reply, installed)


def test_state_under_a_relocated_home_does_not_stop_every_install(files, relocated, tmp_path, monkeypatch):
    link, _real = relocated
    monkeypatch.setenv("G6_HOME", str(link / ".g6"))  # the default ~/.g6 of a person whose home is relocated
    target = tmp_path / "project" / ".claude" / "skills" / "using-g6"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert install.install_files(files, target) == install.INSTALLED
    assert (target / "SKILL.md").read_bytes() == b"instructions\n"


def test_source_under_a_linked_folder_is_still_readable(relocated):
    link, real = relocated
    package = real / "site-packages" / "skill"
    package.mkdir(parents=True)
    (package / "SKILL.md").write_bytes(b"instructions\n")
    found = install.source_files(link / "site-packages" / "skill")
    assert set(found) == {"SKILL.md"}
