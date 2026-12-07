"""Review 3 of the skill installer follow-up (2638d6f2): journal naming after repair 2, the new `_load` catch in
`recover_installs`, and the module's Limit sentences.

Everything is under tmp_path; G6_HOME and Path.home point at temporary folders and both host programs at a path that
does not exist. Junctions are made only under tmp_path and removed by the test that made them.
"""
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


# --- F1: the install's own cleanup (line 700) raises a recovery refusal that does not name the journal -------------

@pytest.mark.parametrize("run", ["this install", "next install"])
def test_a_refusal_from_the_installs_own_cleanup_names_the_journal(tmp_path, monkeypatch, run):
    target = tmp_path / "skills" / "mine"
    guide = _guide(tmp_path)
    save = install._save
    planted = []

    def save_then_plant(path, value):
        save(path, value)
        # Another program writes a file into the transaction folder after the publish (line 695) and before
        # the install's own cleanup (line 700).
        if (not planted and path.suffix == ".pending" and isinstance(value, dict)
                and value.get("phase") == "published"):
            stray = target.parent / value["staging"] / "stray.txt"
            stray.write_bytes(b"a file another program wrote\n")
            planted.append(stray)

    monkeypatch.setattr(install, "_save", save_then_plant)
    first = _outcome(install.install_files, {"SKILL.md": guide}, target)
    monkeypatch.setattr(install, "_save", save)
    (pending,) = _pending(tmp_path)
    (stray,) = planted
    assert (target / "SKILL.md").read_bytes() == b"version one\n"
    assert stray.read_bytes() == b"a file another program wrote\n"
    if run == "next install":
        # Control: the next run's recovery names the same journal.
        outcome = _outcome(install.install_files, {"SKILL.md": guide}, target)
    else:
        outcome = first
    assert outcome.startswith("OSError: " + install.RECOVERY + ": ") and f"Journal: {pending}." in outcome, outcome
    assert pending.exists() and stray.exists()


# --- F2: Limit line 4 says G6 refuses a link only at the destination, its transaction folders and its state ---------

@WINDOWS
@pytest.mark.parametrize("where", ["above the source", "the source itself", "inside the source"])
def test_a_link_at_the_source_is_handled_as_limit_4_states(tmp_path, where):
    import _winapi

    real = tmp_path / "real" / "skill"
    real.mkdir(parents=True)
    (real / "SKILL.md").write_bytes(b"skill\n")
    if where == "above the source":
        link = tmp_path / "above"
        _winapi.CreateJunction(str(real.parent), str(link))
        source = link / "skill"
    elif where == "the source itself":
        link = tmp_path / "linked-skill"
        _winapi.CreateJunction(str(real), str(link))
        source = link
    else:
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "data.txt").write_bytes(b"data\n")
        link = real / "linked"
        _winapi.CreateJunction(str(outside), str(link))
        source = real
    try:
        outcome = _outcome(install.source_files, source)
    finally:
        os.rmdir(link)  # removes the junction only, never its target
    # LEAD NOTE 2026-12-02 (ruling F2): the Limit now says G6 also refuses a link at and below its source; a link
    # above the source is still followed.
    limit = ("Limit: G6 follows a link above the destination, above its state folder and above its source; it refuses "
             "a link only at the destination itself, in its own transaction folders, at its state folder and state "
             "files, and at and below its source.")
    assert limit in install.__doc__
    if where == "above the source":
        assert outcome.startswith("returned "), outcome
    else:
        assert not outcome.startswith("returned "), outcome


# --- F3: Limit line 16 says only a POSIX path holding `Journal:` skips naming; a journal-listed name does too -------

@pytest.mark.parametrize("name", ["Journal: x", "notes: x"])
def test_on_any_system_a_refusal_names_the_journal_unless_its_path_holds_the_word(tmp_path, name):
    target = tmp_path / "skills" / "mine"
    staging = target.parent / ".g6-install-x"
    staging.mkdir(parents=True)
    (staging / "stray.txt").write_bytes(b"left in the transaction folder\n")
    destination = os.path.normcase(str(target.resolve()))
    root = _root(tmp_path)
    root.mkdir(parents=True)
    pending = root / (hashlib.sha256(destination.encode("utf-8")).hexdigest() + ".pending")
    after = {"version": 1, "destination": destination, "skill_id": "skill/mine",
             "tree": {name: hashlib.sha256(b"x").hexdigest()}}
    # A journal written under other name rules (an earlier release, or by hand) lists a name this system cannot hold.
    install._save(pending, {"before": None, "after": after, "staging": staging.name, "path": str(target.resolve()),
                            "phase": "published", "staged": True, "work": {}})
    outcome = _outcome(install.recover_installs, target)
    assert "cannot hold" in outcome, outcome
    # LEAD NOTE 2026-12-02 (ruling F3): the Limit now says a refusal whose message already contains `Journal:` (a POSIX
    # path, or a file name an earlier journal listed) is passed on without naming the journal.
    assert ("Limit: a recovery refusal whose message already contains `Journal:` (a POSIX path, or a file name an "
            "earlier journal listed) is passed on without naming the journal." in install.__doc__)
    assert outcome.startswith("OSError: " + install.RECOVERY + ": "), outcome
    if "Journal:" in name:
        assert f"Journal: {pending}." not in outcome, outcome
    else:
        assert f"Journal: {pending}." in outcome, outcome
    assert pending.exists() and (staging / "stray.txt").exists()


# --- F4: Limit line 10's new parenthetical says the twin "installs"; a twin holding a personal folder is kept -------

def _case_sensitive(folder: Path) -> None:
    import subprocess

    folder.mkdir(parents=True)
    done = subprocess.run(["fsutil.exe", "file", "setCaseSensitiveInfo", str(folder), "enable"],
                          capture_output=True, timeout=30)
    if done.returncode:
        pytest.skip("cannot set the per-directory case-sensitive attribute here")


@WINDOWS
@pytest.mark.parametrize("twin", ["absent", "a personal folder"])
def test_a_twin_in_another_parent_with_only_the_empty_folder_held_replies_as_limit_10_states(
        tmp_path, monkeypatch, twin):
    root = tmp_path / "wsl-made"
    _case_sensitive(root)
    first = root / "MyProject" / "skills" / "mine"
    second = root / "myproject" / "skills" / "mine"
    if twin == "a personal folder":
        second.mkdir(parents=True)
        (second / "notes.md").write_bytes(b"my own skill\n")
    guide = _guide(tmp_path)
    assert _quiet(install.install_files, {"SKILL.md": guide}, first) == install.INSTALLED
    original = install._remove_tree

    def remove(path):
        # Another program has the empty transaction folder as its working folder. Compare spellings as strings:
        # WindowsPath equality ignores case, and these twins differ only in case.
        if str(path.parent) == str(first.parent) and path.name.startswith(".g6-"):
            raise PermissionError(13, "fixture: held open", str(path))
        return original(path)

    monkeypatch.setattr(install, "_remove_tree", remove)
    guide.write_bytes(b"version two\n")
    assert _quiet(install.install_files, {"SKILL.md": guide}, first).startswith(install.UPDATED + ": ")
    (pending,) = _pending(tmp_path)
    reply = _outcome(install.install_files, {"SKILL.md": guide}, second)
    assert (first / "SKILL.md").read_bytes() == b"version two\n"
    if twin == "a personal folder":
        assert sorted(p.name for p in second.iterdir()) == ["notes.md"]
        assert (second / "notes.md").read_bytes() == b"my own skill\n"
    # Limit 10 for twins in different parents: "otherwise stops with G6_SKILL_RECOVERY_REQUIRED naming that journal
    # (or installs and retires the journal, leaving the empty transaction folder, when only that empty folder is held)".
    stopped = reply.startswith("OSError: " + install.RECOVERY + ": ") and f"Journal: {pending}." in reply
    installed = reply.startswith(("returned '" + install.INSTALLED, 'returned "' + install.INSTALLED))
    # LEAD NOTE 2026-12-02 (ruling F4): the Limit now says G6 installs only when the other twin holds no folder G6
    # did not install; a twin holding a personal folder is kept (G6_SKILL_KEPT_PERSONAL), its files untouched.
    kept = reply.startswith("returned ") and "G6_SKILL_KEPT_PERSONAL" in reply
    # LEAD NOTE 2026-12-02 (review 4, R4-1): pin the corrected Limit 10 words too, so a revert of them fails here.
    assert ("(or retires the journal, leaving the empty transaction folder, and installs unless the other holds a "
            "folder G6 did not install, when only that empty folder is held)" in install.__doc__)
    if twin == "a personal folder":
        assert stopped or kept, (reply, "journal kept" if pending.exists() else "journal retired")
    else:
        assert stopped or installed, (reply, "journal kept" if pending.exists() else "journal retired")


# --- F5: Limit line 8 says every copy is kept when G6's state folder is lost ---------------------------------------

@pytest.mark.parametrize("copy", ["one G6 installed", "a listed historical copy"])
def test_every_copy_is_kept_when_the_state_folder_is_lost(tmp_path, monkeypatch, copy):
    target = tmp_path / "skills" / "mine"
    guide = _guide(tmp_path)
    if copy == "one G6 installed":
        assert _quiet(install.install_files, {"SKILL.md": guide}, target) == install.INSTALLED
    else:
        target.mkdir(parents=True)
        (target / "SKILL.md").write_bytes(b"version one\n")
        listed = install.tree_digest(install._tree(target))
        monkeypatch.setattr(install, "release_trees", lambda: {"skill/mine": {listed}})
    before = (target / "SKILL.md").read_bytes()
    # G6's state folder is lost: a new, empty one takes its place.
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state-after-loss"))
    guide.write_bytes(b"version two\n")
    # LEAD NOTE 2026-12-02 (ruling F5): the Limit now says every copy whose bytes are not listed is kept when the
    # state folder is lost, even one G6 installed; a copy whose bytes equal a listed tree is refreshed.
    assert ("any other copy with no record is kept, and so is every copy whose bytes are not listed, even one G6 "
            "installed, when G6's state folder is lost." in install.__doc__)
    reply = _outcome(install.install_files, {"SKILL.md": guide}, target)
    if copy == "one G6 installed":
        assert reply == "returned " + repr(install.KEPT), reply
        assert (target / "SKILL.md").read_bytes() == before
    else:
        assert reply.startswith("returned ") and install.UPDATED in reply, reply
        assert (target / "SKILL.md").read_bytes() == b"version two\n"


# --- controls for the new `_load` catch (lines 562-565) --------------------------------------------------------------

@pytest.mark.parametrize("kind", ["folder named like a journal", "read refused"])
def test_control_a_journal_that_is_not_a_link_is_not_called_linked(tmp_path, monkeypatch, kind):
    target = tmp_path / "skills" / "mine"
    target.parent.mkdir(parents=True)
    root = _root(tmp_path)
    root.mkdir(parents=True)
    destination = os.path.normcase(str(target.resolve()))
    pending = root / (hashlib.sha256(destination.encode("utf-8")).hexdigest() + ".pending")
    if kind == "folder named like a journal":
        pending.mkdir()
    else:
        pending.write_bytes(b"{}")
        read = Path.read_bytes

        def refuse(self):
            if self == pending:
                raise PermissionError(13, "fixture: read refused", str(self))
            return read(self)

        monkeypatch.setattr(Path, "read_bytes", refuse)
    outcome = _outcome(install.install_files, {"SKILL.md": _guide(tmp_path)}, target)
    assert outcome.startswith("OSError: " + install.RECOVERY + ": unreadable transaction destination Journal: "
                              + str(pending) + "."), outcome
    assert os.path.lexists(pending) and not target.exists()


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


# --- control: an edit caught at the check before the rename (line 672) is refused naming the journal ----------------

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
