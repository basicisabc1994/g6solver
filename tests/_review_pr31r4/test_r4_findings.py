"""Review 4 of PR31 (79b90c09): the repair 558fdb9a..79b90c09, its wrapper and its two new Limit sentences.

Everything is under tmp_path; G6_HOME and Path.home point at temporary folders. Some tests set the per-directory
case-sensitive attribute (fsutil, not an ACL) on a folder the test itself creates under tmp_path.
"""
from __future__ import annotations

import hashlib
import os  # LEAD NOTE 2026-12-01: an unused `json` import dropped (ruff F401)
import subprocess
import warnings
from pathlib import Path

import pytest

from g6.skills import install

WINDOWS = pytest.mark.skipif(os.name != "nt", reason="a held file blocks its removal only on Windows")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.chdir(tmp_path)


def _quiet(call, *args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return call(*args, **kwargs)


def _root(tmp_path):
    return tmp_path / "state" / "skill-installs"


def _pending(tmp_path):
    return list(_root(tmp_path).glob("*.pending"))


def _guide(tmp_path, text=b"version one\n"):
    guide = tmp_path / "guide.md"
    guide.write_bytes(text)
    return guide


def _case_sensitive(folder: Path) -> None:
    folder.mkdir(parents=True)
    done = subprocess.run(["fsutil.exe", "file", "setCaseSensitiveInfo", str(folder), "enable"],
                          capture_output=True, timeout=30)
    if done.returncode:
        pytest.skip("cannot set the per-directory case-sensitive attribute here")


def _draft(target: Path, tmp_path, *, name="notes.md", phase="prepared", work=None, staging=".g6-install-draft"):
    """A journal as an earlier draft wrote it (no top-level 'path')."""
    root = _root(tmp_path)
    root.mkdir(parents=True, exist_ok=True)
    destination = os.path.normcase(str(target.resolve()))
    digest = hashlib.sha256(b"retained bytes").hexdigest()
    after = {"version": 1, "destination": destination, "skill_id": "skill/mine",
             "tree": {"SKILL.md": digest, name: digest}}
    pending = root / (hashlib.sha256(destination.encode()).hexdigest() + ".pending")
    journal = {"before": None, "after": after, "staging": staging, "phase": phase,
               "work": work if work is not None else {"new": None, "new/SKILL.md": digest, "new/" + name: digest}}
    install._save(pending, journal)
    return pending, journal


# --- R4-1: _cleanup still matches the code ANYWHERE (line 415): a plain held-file error is raised, not noticed ----

@WINDOWS
@pytest.mark.parametrize("parent", ["G6_SKILL_RECOVERY_REQUIRED", "plain"])
def test_a_held_garbage_file_gives_a_cleanup_notice_whatever_the_folder_is_named(tmp_path, monkeypatch, parent):
    target = tmp_path / parent / "skills" / "mine"
    guide = _guide(tmp_path)
    assert _quiet(install.install_files, {"SKILL.md": guide}, target) == install.INSTALLED
    guide.write_bytes(b"version two\n")
    cleanup, held = install._cleanup, []

    def hold_then_cleanup(staging, pending, journal):
        old = staging / "old" / "SKILL.md"
        if old.exists() and not held:
            held.append(old.open("rb"))  # another program holds a file of the earlier copy open
        return cleanup(staging, pending, journal)

    monkeypatch.setattr(install, "_cleanup", hold_then_cleanup)
    try:
        try:
            reply = _quiet(install.install_files, {"SKILL.md": guide}, target)
        except OSError as exc:
            reply = "raised " + type(exc).__name__ + ": " + str(exc)
        # While the file is still held, the next run's recovery.
        try:
            again = _quiet(install.recover_installs, target)
            again = "returned " + repr(again)
        except OSError as exc:
            again = "raised " + type(exc).__name__ + ": " + str(exc)
    finally:
        for stream in held:
            stream.close()
    assert held, "fixture: the earlier copy was never held"
    # The new copy is published and its record saved in both cases (observed below), so the reply must say so.
    assert (target / "SKILL.md").read_bytes() == b"version two\n"
    assert reply.startswith(install.UPDATED + ": " + install.CLEANUP + ": "), reply
    assert again.startswith("returned ["), again
    # Control: once released, the journal retires.
    monkeypatch.setattr(install, "_cleanup", cleanup)
    assert _quiet(install.recover_installs, target) == [] and not _pending(tmp_path)


# --- R4-2: the case-twin Limit (line 10) is false for twins that share a parent ----------------------------------

@pytest.mark.skipif(os.name != "nt", reason="per-directory case sensitivity is a Windows attribute")
@pytest.mark.parametrize("where", ["project", "leaf"])
def test_a_twin_install_while_a_cleanup_is_held_stops_with_the_recovery_code(tmp_path, monkeypatch, where):
    root = tmp_path / "wsl-made"
    _case_sensitive(root)
    if where == "project":
        first = root / "MyProject" / "skills" / "mine"
        second = root / "myproject" / "skills" / "mine"
    else:
        (root / "MyProject" / "skills").mkdir(parents=True)
        first = root / "MyProject" / "skills" / "Mine"
        second = root / "MyProject" / "skills" / "mine"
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
    try:
        reply = _quiet(install.install_files, {"SKILL.md": guide}, second)
    except OSError as exc:
        reply = f"raised: {exc}"
    assert not second.exists() and (first / "SKILL.md").read_bytes() == b"version two\n"
    # LEAD NOTE 2026-12-01 (ruling R4-2, the Limit text corrected): twins sharing a parent folder share the staging
    # folder, so the install replies G6_SKILL_NOT_INSTALLED; twins differing in a parent stop with the recovery code
    # (naming the journal since the installer follow-up's F3). Nothing is removed in either.
    if where == "leaf":
        assert reply.startswith("G6_SKILL_NOT_INSTALLED: "), reply
    else:
        # LEAD NOTE 2026-12-01 (installer follow-up review 1, F3): install_files now names the journal in every
        # recovery refusal, this one included.
        assert reply.startswith("raised: " + install.RECOVERY + ": ") and "Journal:" in reply, reply
    # LEAD NOTE 2026-12-01 (installer follow-up review 1, F3 and F4): the Limit names the personal-folder reply and
    # says the refusal names the journal.
    # repair 2 (2026-12-01): Limit 10 names the empty-folder case
    # repair 3 (2026-12-01): Limit reworded (F4)
    assert ("an install to the other replies G6_SKILL_NOT_INSTALLED when the two share a parent folder "
            "(G6_SKILL_KEPT_PERSONAL when the other already holds a folder G6 did not install), and otherwise "
            "stops with G6_SKILL_RECOVERY_REQUIRED naming that journal (or retires the journal, leaving the empty "
            "transaction folder, and installs unless the other holds a folder G6 did not install, when only that "
            "empty folder is held); nothing is removed.") in install.__doc__


# --- R4-3: a draft journal is retired while its real folder still holds bytes (section 3 of review 3) -----------

@pytest.mark.skipif(os.name != "nt", reason="per-directory case sensitivity is a Windows attribute")
@pytest.mark.parametrize("project", ["MyProject", "myproject"])
def test_a_draft_journal_is_not_retired_while_its_folder_holds_bytes(tmp_path, project):
    root = tmp_path / "wsl-made"
    _case_sensitive(root)
    target = root / project / "skills" / "mine"
    target.parent.mkdir(parents=True)
    pending, _ = _draft(target, tmp_path, name="notes~1.md")
    staging = target.parent / ".g6-install-draft"
    (staging / "new").mkdir(parents=True)
    (staging / "new" / "SKILL.md").write_bytes(b"retained bytes")
    try:
        outcome = _quiet(install.recover_installs, target)
    except OSError as exc:
        outcome = str(exc)
    assert staging.exists() and (staging / "new" / "SKILL.md").read_bytes() == b"retained bytes"
    # LEAD NOTE 2026-12-01 (ruling R4-3, stated limit): a journal with no recorded spelling is recovered at the
    # lower-case spelling, so in a case-sensitive folder named in another case it is retired while its folder remains;
    # nothing is deleted (asserted above). Where the spellings agree, the journal is kept.
    assert pending.exists() is (project == "myproject"), (project, outcome)
    # LEAD NOTE 2026-12-01 (installer follow-up review 1): the Limit now says it is a Windows case.
    assert ("Limit: On Windows, a journal written before install journals recorded the destination's spelling is "
            "recovered at the "
            "lower-case spelling, so in a case-sensitive folder it can be retired while its transaction folder "
            "remains; nothing is deleted.") in install.__doc__


# --- R4-4: a parseable journal of the wrong shape escapes as ValueError, unnamed --------------------------------

def test_a_malformed_journal_is_refused_by_name(tmp_path):
    target = tmp_path / "skills" / "mine"
    target.parent.mkdir(parents=True)
    pending, _ = _draft(target, tmp_path, work="x")
    try:
        _quiet(install.recover_installs, target)
        outcome = "returned"
    except OSError as exc:
        outcome = "OSError: " + str(exc)
    except Exception as exc:  # noqa: BLE001 - the observed type is the finding
        outcome = "ESCAPED " + type(exc).__name__ + ": " + str(exc)
    assert outcome.startswith("OSError: " + install.RECOVERY + ": ") and f"Journal: {pending}." in outcome, outcome
    assert pending.exists()


# --- mutation killers and controls (pass at 79b90c09) -----------------------------------------------------------

def test_a_refusal_that_quotes_the_code_twice_is_wrapped_whole(tmp_path):
    target = tmp_path / "skills" / "mine"
    target.parent.mkdir(parents=True)
    pending, journal = _draft(target, tmp_path, work={"new": None})
    journal["intent"] = {"name": "new/SKILL.md", "data": b"abc".hex()}
    install._save(pending, journal)
    (target.parent / ".g6-install-draft" / "new").mkdir(parents=True)
    (target.parent / ".g6-install-draft" / "new" / "SKILL.md").write_bytes(b"xyz")
    with pytest.raises(OSError) as caught:
        _quiet(install.recover_installs, target)
    assert str(caught.value).startswith(
        "G6_SKILL_RECOVERY_REQUIRED: cannot check staged inventory: G6_SKILL_RECOVERY_REQUIRED: changed interrupted "
        f"write Journal: {pending}. No install runs while it is there."), str(caught.value)
    assert str(caught.value).count("Journal:") == 1 and pending.exists()


@pytest.mark.parametrize("message", ["[Errno 5] G6_SKILL_RECOVERY_REQUIRED: x", " G6_SKILL_RECOVERY_REQUIRED: x",
                                     "G6_SKILL_RECOVERY_REQUIREDx", "g6_skill_recovery_required: x"])
def test_control_errors_not_starting_with_the_code_pass_through_unchanged(tmp_path, monkeypatch, message):
    target = tmp_path / "skills" / "mine"
    target.parent.mkdir(parents=True)
    pending, _ = _draft(target, tmp_path)
    error = OSError(message)

    def refuse(*args):
        raise error

    monkeypatch.setattr(install, "_recover", refuse)
    with pytest.raises(OSError) as caught:
        install.recover_installs(target)
    assert caught.value is error and pending.exists()


def test_control_a_refusal_with_only_the_code_is_wrapped(tmp_path, monkeypatch):
    target = tmp_path / "skills" / "mine"
    target.parent.mkdir(parents=True)
    pending, _ = _draft(target, tmp_path)

    def refuse(*args):
        raise OSError("G6_SKILL_RECOVERY_REQUIRED: ")

    monkeypatch.setattr(install, "_recover", refuse)
    with pytest.raises(OSError) as caught:
        install.recover_installs(target)
    assert str(caught.value).startswith(f"G6_SKILL_RECOVERY_REQUIRED:  Journal: {pending}.")


@pytest.mark.parametrize("follow", ["remove the folder", "move the journal out"])
def test_control_either_d10a_instruction_leaves_a_usable_destination_and_deletes_nothing(tmp_path, follow):
    target = tmp_path / "skills" / "mine"
    target.parent.mkdir(parents=True)
    pending, _ = _draft(target, tmp_path, name="notes~1.md")
    staging = target.parent / ".g6-install-draft"
    staging.mkdir()
    (staging / "kept.md").write_bytes(b"bytes G6 did not record\n")
    with pytest.raises(OSError) as caught:
        _quiet(install.recover_installs, target)
    text = str(caught.value)
    assert "Move or remove that folder" in text and "move that file out of the folder" in text
    moved = tmp_path / "moved"
    moved.mkdir()
    if follow == "remove the folder":
        os.replace(staging, moved / staging.name)
    else:
        os.replace(pending, moved / pending.name)
    assert _quiet(install.install_files, {"SKILL.md": _guide(tmp_path)}, target) == install.INSTALLED
    assert not pending.exists()
    kept = (moved / staging.name / "kept.md") if follow == "remove the folder" else (staging / "kept.md")
    assert kept.read_bytes() == b"bytes G6 did not record\n"


@pytest.mark.parametrize("listed", [True, False])
def test_control_the_read_limit_counts_reads_before_and_after_the_swap(tmp_path, monkeypatch, listed):
    target = tmp_path / "skills" / "mine"
    target.mkdir(parents=True)
    old = b"a copy an earlier release installed\n"
    (target / "SKILL.md").write_bytes(old)
    digest = install.tree_digest(install._tree(target))
    monkeypatch.setattr(install, "release_trees", lambda: {"skill/mine": {digest}} if listed else {})
    reads, swapped = [], []
    original, rename = Path.read_bytes, Path.rename

    def read_bytes(self):
        data = original(self)
        if data == old:
            reads.append("after" if swapped else "before")
        return data

    def renamed(self, other):
        result = rename(self, other)
        if Path(other).name == "old":
            swapped.append(1)
        return result

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    monkeypatch.setattr(Path, "rename", renamed)
    reply = _quiet(install.install_files, {"SKILL.md": _guide(tmp_path, b"this release\n")}, target)
    assert reply == (install.UPDATED if listed else install.KEPT)
    if listed:
        assert reads.count("before") == 5 and reads.count("after") >= 1, reads
    else:
        assert reads == ["before"], reads
