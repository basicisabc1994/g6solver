# SPDX-License-Identifier: Apache-2.0
"""Follow-up repair 3: preserve linked-journal refusals and pre-rename rollback."""
from __future__ import annotations

import hashlib
import os
import warnings
from pathlib import Path

import pytest

from g6.skills import install

WINDOWS = pytest.mark.skipif(os.name != "nt", reason="Windows-only fixture (junction)")
NO_HOST = r"C:\nonexistent\g6-no-host.exe"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("G6_CLAUDE", NO_HOST)
    monkeypatch.setenv("G6_CODEX", NO_HOST)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.chdir(tmp_path)


def _quiet(call, *args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return call(*args, **kwargs)


def _outcome(call, *args, **kwargs):
    try:
        return "returned " + repr(_quiet(call, *args, **kwargs))
    except OSError as exc:
        return "OSError: " + str(exc)
    except Exception as exc:  # noqa: BLE001 - the observed type is the finding
        return "ESCAPED " + type(exc).__name__ + ": " + str(exc)


def _root(tmp_path):
    return tmp_path / "state" / "skill-installs"


def _pending(tmp_path):
    return list(_root(tmp_path).glob("*.pending"))


def _guide(tmp_path, text=b"version one\n"):
    guide = tmp_path / "guide.md"
    guide.write_bytes(text)
    return guide


@WINDOWS
def test_control_a_linked_journal_is_refused_by_its_own_wording_and_cause(tmp_path):
    import _winapi

    target = tmp_path / "skills" / "mine"
    target.parent.mkdir(parents=True)
    root = _root(tmp_path)
    root.mkdir(parents=True)
    destination = os.path.normcase(str(target.resolve()))
    pending = root / (hashlib.sha256(destination.encode("utf-8")).hexdigest() + ".pending")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    _winapi.CreateJunction(str(elsewhere), str(pending))
    try:
        with pytest.raises(OSError) as caught:
            _quiet(install.recover_installs, target)
    finally:
        os.rmdir(pending)  # removes the junction only, never its target
    assert str(caught.value).startswith(
        f"{install.RECOVERY}: linked transaction journal Journal: {pending}. No install runs while it is there."), \
        str(caught.value)
    assert isinstance(caught.value.__cause__, OSError)
    assert str(caught.value.__cause__) == f"{install.RECOVERY}: linked state file {pending}"
    assert elsewhere.is_dir() and not target.exists()


def test_control_an_edit_caught_before_the_rename_names_the_journal_or_keeps(tmp_path, monkeypatch):
    target = tmp_path / "skills" / "mine"
    guide = _guide(tmp_path)
    assert _quiet(install.install_files, {"SKILL.md": guide}, target) == install.INSTALLED
    guide.write_bytes(b"version two\n")
    save = install._save
    done = []

    def save_then_edit(path, value):
        save(path, value)
        # The person's edit lands after the check at line 622 and before the check at line 672.
        if not done and path.suffix == ".pending" and isinstance(value, dict) and value.get("staged"):
            (target / "SKILL.md").write_bytes(b"my edit\n")
            done.append(True)

    monkeypatch.setattr(install, "_save", save_then_edit)
    outcome = _outcome(install.install_files, {"SKILL.md": guide}, target)
    monkeypatch.setattr(install, "_save", save)
    assert (target / "SKILL.md").read_bytes() == b"my edit\n"
    assert outcome == "returned " + repr(install.KEPT), outcome
    assert not _pending(tmp_path)
    assert not list(target.parent.glob(".g6-install-*"))
