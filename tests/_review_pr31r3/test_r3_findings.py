"""Review 3 of PR31 (558fdb9a): findings on the repair c797114a..558fdb9a, their controls and mutation killers.

Everything is under tmp_path; G6_HOME and Path.home point at temporary folders. One test sets the per-directory
case-sensitive attribute (fsutil, not an ACL) on a folder the test itself creates under tmp_path; one creates a
junction under tmp_path and removes it.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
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


def _guide(tmp_path, text=b"version one\n"):
    guide = tmp_path / "guide.md"
    guide.write_bytes(text)
    return guide


def _interrupt_after_swap(monkeypatch, target):
    """Leave a 'prepared' journal with old/ beside a published new copy, as a process that dies right after the swap
    does: the in-process rollback is skipped (the process is gone)."""
    sync, recover = install._sync_dir, install._recover

    def sync_dir(path):
        if any(target.parent.glob(".g6-install-*/old")):
            raise KeyboardInterrupt("fixture: the process ends right after the swap")
        return sync(path)

    monkeypatch.setattr(install, "_sync_dir", sync_dir)
    monkeypatch.setattr(install, "_recover", lambda *args: [])
    return sync, recover


# --- R3-1: the refusal wrapper in recover_installs matches RECOVERY anywhere in the text ------------------------

@pytest.mark.skipif(os.name != "nt", reason="a held file blocks renaming its folder only on Windows")
@pytest.mark.parametrize("parent", ["G6_SKILL_RECOVERY_REQUIRED", "plain"])
def test_a_plain_oserror_from_recovery_passes_through_unchanged(tmp_path, monkeypatch, parent):
    target = tmp_path / parent / "skills" / "mine"
    guide = _guide(tmp_path)
    assert _quiet(install.install_files, {"SKILL.md": guide}, target) == install.INSTALLED
    guide.write_bytes(b"version two\n")
    sync, recover = _interrupt_after_swap(monkeypatch, target)
    with pytest.raises(KeyboardInterrupt):
        _quiet(install.install_files, {"SKILL.md": guide}, target)
    monkeypatch.setattr(install, "_sync_dir", sync)
    monkeypatch.setattr(install, "_recover", recover)
    pending, = _pending(tmp_path)
    assert json.loads(pending.read_bytes())["phase"] == "prepared"
    held = (target / "SKILL.md").open("rb")  # another program holds a file of the new copy open
    try:
        try:
            _quiet(install.recover_installs, target)
            outcome = "returned"
        except OSError as exc:
            outcome = type(exc).__name__ + ": " + str(exc)
        except Exception as exc:  # noqa: BLE001 - the observed type is the finding
            outcome = "ESCAPED " + type(exc).__name__ + ": " + str(exc)
    finally:
        held.close()
    # Ruling (R2-1, the message): any other OSError passes through unchanged. A folder name may hold the code's
    # letters (Windows forbids only the ": " that follows it), so a path in a plain error must not change its type.
    assert outcome.startswith("PermissionError: "), outcome
    assert pending.exists()
    # Control: once the file is released the same journal recovers (rolled back to version one).
    _quiet(install.recover_installs, target)
    assert not pending.exists() and (target / "SKILL.md").read_bytes() == b"version one\n"


# --- R3-2: the new Limit sentence says "read whole once"; a listed release copy is read whole five times ----------

def _count_reads(monkeypatch, path: Path, content: bytes):
    reads = []
    original = Path.read_bytes

    def read_bytes(self):
        data = original(self)
        if os.path.normcase(str(self)) == os.path.normcase(str(path)) and data == content:
            reads.append(1)
        return data

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    return reads


@pytest.mark.parametrize("listed", [True, False])
def test_a_recordless_folder_is_read_as_the_limit_states(tmp_path, monkeypatch, listed):
    target = tmp_path / "skills" / "mine"
    target.mkdir(parents=True)
    old = b"a copy an earlier release installed\n"
    (target / "SKILL.md").write_bytes(old)
    digest = install.tree_digest(install._tree(target))
    monkeypatch.setattr(install, "release_trees", lambda: {"skill/mine": {digest}} if listed else {})
    reads = _count_reads(monkeypatch, target / "SKILL.md", old)
    reply = _quiet(install.install_files, {"SKILL.md": _guide(tmp_path, b"this release\n")}, target)
    assert reply == (install.UPDATED if listed else install.KEPT)
    # LEAD NOTE 2026-12-01 (ruling R3-2, the Limit text corrected, not the code): a person's recordless folder is read
    # once; a listed release copy is read whole again at each later check before it is replaced.
    assert (len(reads) >= 2) if listed else (len(reads) == 1), (listed, len(reads))
    assert ("Limit: a folder with no record at a G6 skill's name is read whole to compare its digest with "
            "release_trees.json; a copy whose digest is listed is read whole again at each later check before it is "
            "replaced.") in install.__doc__


# --- R3-3 (mutation killer, passes): the journal's path is the RESOLVED target ----------------------------------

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


def test_a_journal_written_through_a_link_above_recovers(tmp_path, monkeypatch, folder_link):
    real = tmp_path / "real"
    (real / "skills").mkdir(parents=True)
    linked = folder_link(real, tmp_path / "linked")
    target = linked / "skills" / "mine"
    guide = _guide(tmp_path)
    cleanup = install._cleanup

    def die(*args):
        raise KeyboardInterrupt("fixture: the process ends after the publish decision, before cleanup")

    monkeypatch.setattr(install, "_cleanup", die)
    with pytest.raises(KeyboardInterrupt):
        _quiet(install.install_files, {"SKILL.md": guide}, target)
    monkeypatch.setattr(install, "_cleanup", cleanup)
    pending, = _pending(tmp_path)
    assert json.loads(pending.read_bytes())["path"] == str((real / "skills" / "mine").resolve())
    assert _quiet(install.recover_installs, target) == []
    assert not pending.exists() and not list((real / "skills").glob(".g6-install-*"))


@pytest.mark.parametrize("name", ["nested~1/x.md", "REFERE~1", "x/notes~2"])
def test_a_short_name_shape_without_a_following_dot_is_refused(tmp_path, name):
    # Ruling R2-1: a part that holds "~" followed by a digit is refused, a folder part or a name without a suffix too.
    guide = _guide(tmp_path)
    target = tmp_path / "skills" / "mine"
    with pytest.raises(OSError, match="G6_SKILL_SOURCE_INVALID"):
        _quiet(install.install_files, {"SKILL.md": guide, name: guide}, target)
    assert not _pending(tmp_path) and not target.exists()


def test_a_journal_path_spelled_through_a_link_is_refused(tmp_path, folder_link):
    # Ruling R2-2 (pin): a present "path" that does not normcase to the destination is refused, even when it resolves
    # to the same folder.
    target = tmp_path / "skills" / "mine"
    target.parent.mkdir(parents=True)
    alias = folder_link(tmp_path / "skills", tmp_path / "alias")
    root = tmp_path / "state" / "skill-installs"
    root.mkdir(parents=True)
    destination = os.path.normcase(str(target.resolve()))
    digest = hashlib.sha256(b"x").hexdigest()
    pending = root / (hashlib.sha256(destination.encode()).hexdigest() + ".pending")
    install._save(pending, {"before": None, "after": {"version": 1, "destination": destination, "skill_id": "skill/mine",
                                                      "tree": {"SKILL.md": digest}},
                            "staging": ".g6-install-x", "phase": "prepared", "path": str(alias / "mine"), "work": {}})
    with pytest.raises(OSError, match="invalid transaction destination Journal: "):
        _quiet(install.recover_installs, target)
    assert pending.exists()


# --- R3-4: case twins in a case-sensitive folder: install_files' own _recover uses the caller's spelling ---------

def _case_sensitive(folder: Path) -> None:
    folder.mkdir(parents=True)
    done = subprocess.run(["fsutil.exe", "file", "setCaseSensitiveInfo", str(folder), "enable"],
                          capture_output=True, timeout=30)
    if done.returncode:
        pytest.skip("cannot set the per-directory case-sensitive attribute here")


@pytest.mark.skipif(os.name != "nt", reason="per-directory case sensitivity is a Windows attribute")
@pytest.mark.parametrize("other", ["myproject", "Elsewhere"])
def test_a_twin_install_while_a_cleanup_is_held_stops_as_the_limit_states(tmp_path, monkeypatch, other):
    root = tmp_path / "wsl-made"
    _case_sensitive(root)
    first = root / "MyProject" / ".claude" / "skills" / "mine"
    guide = _guide(tmp_path)
    assert _quiet(install.install_files, {"SKILL.md": guide}, first) == install.INSTALLED
    original = install._remove_tree

    def remove(path):
        if path.name == "SKILL.md":
            raise OSError("fixture file held open")
        return original(path)

    monkeypatch.setattr(install, "_remove_tree", remove)
    guide.write_bytes(b"version two\n")
    assert _quiet(install.install_files, {"SKILL.md": guide}, first).startswith(install.UPDATED + ": ")
    second = root / other / ".claude" / "skills" / "mine"
    try:
        reply = _quiet(install.install_files, {"SKILL.md": guide}, second)
    except OSError as exc:
        reply = f"raised: {exc}"
    # LEAD NOTE 2026-12-01 (ruling R3-3, stated limit, older than repair 2): case twins share one record and one
    # journal; while the cleanup is held, the twin's install stops with the recovery code (since the installer
    # follow-up's F3, its refusal names the journal) and removes nothing. "Elsewhere" has its own key, so it installs.
    if other == "Elsewhere":
        assert reply.startswith(install.INSTALLED), reply
    else:
        # LEAD NOTE 2026-12-01 (follow-up review 4, R4-2): these twins differ in a parent folder, so the refusal
        # starts with the code. LEAD NOTE 2026-12-01 (installer follow-up review 1, F3): install_files now names the
        # journal in every recovery refusal, this one included.
        assert reply.startswith("raised: " + install.RECOVERY + ": ") and "Journal:" in reply, reply
        assert (first / "SKILL.md").exists()
    # LEAD NOTE 2026-12-01 (installer follow-up review 1, F3 and F4): the Limit names the personal-folder reply and
    # says the refusal names the journal.
    # repair 2 (2026-12-01): Limit 10 names the empty-folder case
    # repair 3 (2026-12-01): Limit reworded (F4)
    assert ("Limit: in a case-sensitive folder, two destinations whose names differ only in case share one state "
            "record and one install journal; while a cleanup for one is held, an install to the other replies "
            "G6_SKILL_NOT_INSTALLED when the two share a parent folder (G6_SKILL_KEPT_PERSONAL when the other already "
            "holds a folder G6 did not install), and otherwise stops with G6_SKILL_RECOVERY_REQUIRED naming that "
            "journal (or retires the journal, leaving the empty transaction folder, and installs unless the other "
            "holds a folder G6 did not install, when only that empty folder is held); nothing is removed.") in install.__doc__


# --- controls ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["v~a.md", "notes~.md", "x~ ~y.md"])
def test_control_tilde_without_a_digit_installs(tmp_path, name):
    guide = _guide(tmp_path)
    target = tmp_path / "skills" / "mine"
    assert _quiet(install.install_files, {"SKILL.md": guide, name: guide}, target) == install.INSTALLED


def test_control_a_personal_skill_with_a_short_name_shape_is_kept_untouched(tmp_path):
    target = tmp_path / "skills" / "mine"
    target.mkdir(parents=True)
    (target / "notes~1.md").write_bytes(b"mine\n")
    assert _quiet(install.install_files, {"SKILL.md": _guide(tmp_path)}, target) == install.KEPT
    assert [p.name for p in target.iterdir()] == ["notes~1.md"] and not _pending(tmp_path)


def test_control_a_destination_path_with_a_short_name_shape_installs(tmp_path):
    target = tmp_path / "PROGRA~1" / "skills" / "mine"
    assert _quiet(install.install_files, {"SKILL.md": _guide(tmp_path)}, target) == install.INSTALLED


def test_control_every_shipped_skill_file_name_is_portable():
    from g6.core import skills

    roots = [skills.guide_dir(), *(skills.skill_dir(c) for c in skills.components_with_skills()),
             *skills.vendored().values()]
    bad = [(str(root), name) for root in roots for name in install.source_files(root) if not install._portable(name)]
    assert bad == []


def test_control_a_mismatched_path_refusal_keeps_the_journal(tmp_path):
    target = tmp_path / "skills" / "mine"
    guide = _guide(tmp_path)
    assert _quiet(install.install_files, {"SKILL.md": guide}, target) == install.INSTALLED
    root = tmp_path / "state" / "skill-installs"
    destination = os.path.normcase(str(target.resolve()))
    pending = root / (hashlib.sha256(destination.encode()).hexdigest() + ".pending")
    after = json.loads(next(p for p in root.glob("*.json")).read_bytes())
    install._save(pending, {"before": None, "after": after, "staging": ".g6-install-x", "phase": "published",
                            "path": str(tmp_path / "skills" / "other"), "work": {}})
    with pytest.raises(OSError, match="invalid transaction destination Journal: "):
        _quiet(install.install_files, {"SKILL.md": guide}, target)
    assert pending.exists() and (target / "SKILL.md").read_bytes() == b"version one\n"
