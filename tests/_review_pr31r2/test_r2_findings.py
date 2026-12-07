"""Review 2 of PR31 (c797114a): installer findings and their controls.

Everything is under tmp_path; G6_HOME and Path.home point at temporary folders. On Windows, two tests set the
per-directory case-sensitive attribute (fsutil, not an ACL) on a folder the test itself creates under tmp_path.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
import warnings
from pathlib import Path

import pytest

from g6.skills import install


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.chdir(tmp_path)


def _quiet(call, *args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return call(*args, **kwargs)


def _pending(tmp_path):
    return list((tmp_path / "state" / "skill-installs").glob("*.pending"))


def _sources(tmp_path):
    guide, a, b = tmp_path / "guide.md", tmp_path / "a.md", tmp_path / "b.md"
    guide.write_bytes(b"instructions\n")
    a.write_bytes(b"long name bytes\n")
    b.write_bytes(b"short name bytes\n")
    return guide, a, b


def _short_names_made_here(folder: Path) -> bool:
    probe = folder / "probe-8dot3"
    probe.mkdir()
    (probe / "references-long-name.md").write_bytes(b"x")
    made = (probe / "refere~1.md").exists()
    shutil.rmtree(probe)
    return made


# --- R2-1: a payload name the volume aliases (8.3 short name) blocks the destination for good -------------------

@pytest.mark.skipif(os.name != "nt", reason="8.3 short names exist only on Windows volumes")
def test_a_short_name_alias_does_not_block_the_destination_for_good(tmp_path):
    if not _short_names_made_here(tmp_path):
        pytest.skip("this volume makes no 8.3 short names")
    guide, a, b = _sources(tmp_path)
    target = tmp_path / "skills" / "mine"
    first = None
    try:
        first = _quiet(install.install_files,
                       {"SKILL.md": guide, "references-long-name.md": a, "refere~1.md": b}, target)
    except OSError as exc:
        first = f"raised: {exc}"
    # Rule (D-5, F5): a name this system cannot hold as written is refused before the journal is first saved, and the
    # destination stays usable. Observed: the name is journalled, staging fails, and the journal is retained.
    assert not _pending(tmp_path), first
    assert _quiet(install.install_files, {"SKILL.md": guide}, target) == install.INSTALLED


@pytest.mark.skipif(os.name != "nt", reason="8.3 short names exist only on Windows volumes")
def test_a_short_name_alias_block_survives_removing_the_transaction_folder(tmp_path):
    if not _short_names_made_here(tmp_path):
        pytest.skip("this volume makes no 8.3 short names")
    guide, a, b = _sources(tmp_path)
    target = tmp_path / "skills" / "mine"
    try:
        _quiet(install.install_files, {"SKILL.md": guide, "references-long-name.md": a, "refere~1.md": b}, target)
    except OSError:
        pass
    for folder in target.parent.glob(".g6-install-*"):
        shutil.rmtree(folder)  # what D-10's message tells a person to do for a refused name
    try:
        reply = _quiet(install.install_files, {"SKILL.md": guide}, target)
    except OSError as exc:
        reply = f"raised: {exc}"
    assert reply == install.INSTALLED, reply


def test_control_long_names_without_an_alias_install(tmp_path):
    guide, a, b = _sources(tmp_path)
    target = tmp_path / "skills" / "mine"
    files = {"SKILL.md": guide, "references-long-name.md": a, "other.md": b}
    assert _quiet(install.install_files, files, target) == install.INSTALLED
    assert (target / "references-long-name.md").read_bytes() == b"long name bytes\n"
    assert (target / "other.md").read_bytes() == b"short name bytes\n"
    assert not _pending(tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="8.3 short names exist only on Windows volumes")
def test_control_the_alias_fixture_aliases(tmp_path):
    if not _short_names_made_here(tmp_path):
        pytest.skip("this volume makes no 8.3 short names")
    folder = tmp_path / "f"
    folder.mkdir()
    (folder / "references-long-name.md").write_bytes(b"one")
    (folder / "refere~1.md").write_bytes(b"two")
    assert sorted(p.name for p in folder.iterdir()) == ["references-long-name.md"]
    assert (folder / "references-long-name.md").read_bytes() == b"two"


# --- R2-2: recovery looks for a case-sensitive Windows folder under its normcased (lower-case) spelling ----------

def _case_sensitive(folder: Path) -> None:
    folder.mkdir(parents=True)
    done = subprocess.run(["fsutil.exe", "file", "setCaseSensitiveInfo", str(folder), "enable"],
                          capture_output=True, timeout=30)
    if done.returncode:
        pytest.skip("cannot set the per-directory case-sensitive attribute here: " + done.stdout.decode(errors="replace"))


def _hold_skill_md(monkeypatch):
    original = install._remove_tree

    def remove(path):
        if path.name == "SKILL.md":
            raise OSError("fixture file held open")
        return original(path)

    monkeypatch.setattr(install, "_remove_tree", remove)
    return original


@pytest.mark.skipif(os.name != "nt", reason="per-directory case sensitivity is a Windows attribute")
@pytest.mark.parametrize("project", ["MyProject", "myproject"])
def test_a_pending_cleanup_in_a_case_sensitive_folder_is_recovered(tmp_path, monkeypatch, project):
    root = tmp_path / "wsl-made"
    _case_sensitive(root)
    target = root / project / ".claude" / "skills" / "mine"
    guide = tmp_path / "guide.md"
    guide.write_bytes(b"version one\n")
    assert _quiet(install.install_files, {"SKILL.md": guide}, target) == install.INSTALLED
    original = _hold_skill_md(monkeypatch)
    guide.write_bytes(b"version two\n")
    reply = _quiet(install.install_files, {"SKILL.md": guide}, target)
    assert reply.startswith(install.UPDATED + ": " + install.CLEANUP), reply
    monkeypatch.setattr(install, "_remove_tree", original)  # the file is released
    guide.write_bytes(b"version three\n")
    try:
        reply = _quiet(install.install_files, {"SKILL.md": guide}, target)
    except OSError as exc:
        reply = f"raised: {exc}"
    # "MyProject" fails: recovery reads Path(<normcased destination>) and finds no staging folder there.
    assert reply == install.UPDATED, reply
    assert (target / "SKILL.md").read_bytes() == b"version three\n"
    assert not list(target.parent.glob(".g6-install-*")) and not _pending(tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="per-directory case sensitivity is a Windows attribute")
@pytest.mark.parametrize("project", ["MyProject", "myproject"])
def test_a_journal_is_not_retired_while_its_case_sensitive_folder_holds_bytes(tmp_path, monkeypatch, project):
    root = tmp_path / "wsl-made"
    _case_sensitive(root)
    target = root / project / ".claude" / "skills" / "mine"
    guide = tmp_path / "guide.md"
    guide.write_bytes(b"version one\n")
    assert _quiet(install.install_files, {"SKILL.md": guide}, target) == install.INSTALLED
    original = install._cleanup

    def die(*args):
        raise KeyboardInterrupt("fixture: the process ends after the publish decision, before cleanup")

    monkeypatch.setattr(install, "_cleanup", die)
    guide.write_bytes(b"version two\n")
    with pytest.raises(KeyboardInterrupt):
        _quiet(install.install_files, {"SKILL.md": guide}, target)
    monkeypatch.setattr(install, "_cleanup", original)
    assert _pending(tmp_path) and list(target.parent.glob(".g6-install-*"))
    _quiet(install.recover_installs, target)
    left = sorted(p.name for p in target.parent.glob(".g6-install-*"))
    # A journal may be retired only once its transaction folder is gone.
    assert not left or _pending(tmp_path), (left, _pending(tmp_path))


# --- controls on rules the repair kept -------------------------------------------------------------------------

def test_control_two_installers_serialise_on_the_destination_lock(tmp_path):
    guide = tmp_path / "guide.md"
    guide.write_bytes(b"instructions\n")
    target = tmp_path / "skills" / "mine"
    root = tmp_path / "state" / "skill-installs"
    root.mkdir(parents=True)
    key = install.hashlib.sha256(os.path.normcase(str(target.absolute().resolve())).encode()).hexdigest()
    result = {}

    def second():
        result["reply"] = _quiet(install.install_files, {"SKILL.md": guide}, target)

    with install._lock(root / f"{key}.lock"):
        worker = threading.Thread(target=second)
        worker.start()
        time.sleep(0.6)
        assert "reply" not in result and not target.exists()
    worker.join(30)
    assert result.get("reply") == install.INSTALLED


@pytest.mark.parametrize("names", [["a/b", "a"], ["a/b/c", "a/b"], ["x/A/y", "x/a/z"]])
def test_control_partwise_collisions_in_either_order(names):
    with pytest.raises(install.DuplicateDestination):
        install.unique_destinations(names)


def test_control_partwise_shared_folders_are_not_collisions():
    install.unique_destinations(["a/b", "a/c", "a/d/e", "a/d/f", install.MARKER])


# --- mutation killers: rules whose line survived the repair's own tests (pass on c797114a) ----------------------

@pytest.fixture
def folder_link():
    made = []

    def make(target, link):
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        else:
            link.symlink_to(target, target_is_directory=True)
        made.append(link)
        return link

    yield make
    for link in made:
        os.rmdir(link) if os.name == "nt" else link.unlink()


def test_save_refuses_a_linked_state_file_by_name(tmp_path, folder_link):
    # R-F1.3: a state file that is a link is a named refusal (the check at install.py 210-211).
    root = tmp_path / "state" / "skill-installs"
    root.mkdir(parents=True)
    personal = tmp_path / "personal"
    personal.mkdir()
    path = folder_link(personal, root / ("ab" * 32 + ".json"))
    with pytest.raises(OSError, match="G6_SKILL_RECOVERY_REQUIRED") as caught:
        install._save(path, {"version": 1})
    assert str(path) in str(caught.value)
    assert list(personal.iterdir()) == [] and not (root / ("ab" * 32 + ".tmp")).exists()


def test_a_draft_refused_name_journal_whose_folder_was_removed_is_retired(tmp_path):
    # D-10(b) with the journal shape the draft really left: staging failed before "staged", so "work" lists entries.
    guide = tmp_path / "guide.md"
    guide.write_bytes(b"instructions\n")
    target = tmp_path / "skills" / "mine"
    target.parent.mkdir(parents=True)
    root = tmp_path / "state" / "skill-installs"
    root.mkdir(parents=True)
    destination = os.path.normcase(str(target.resolve()))
    digest = install.hashlib.sha256(b"retained bytes").hexdigest()
    after = {"version": 1, "destination": destination, "skill_id": "skill/mine",
             "tree": {"SKILL.md": digest, "notes.": digest}}
    pending = root / (install.hashlib.sha256(destination.encode()).hexdigest() + ".pending")
    install._save(pending, {"before": None, "after": after, "staging": ".g6-install-draft", "phase": "prepared",
                            "work": {"new": None, "new/SKILL.md": digest, "new/notes.": digest}})
    # The person removed the transaction folder, as the refusal told them to.
    reply = _quiet(install.install_files, {"SKILL.md": guide}, target)
    assert reply == install.INSTALLED and not pending.exists()
