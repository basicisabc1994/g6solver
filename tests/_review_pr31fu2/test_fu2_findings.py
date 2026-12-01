"""Review 2 of the skill installer follow-up (5836cd9f): the journal-naming wrapper, the new ValueError catch and the
module's Limit sentences.

Everything is under tmp_path; G6_HOME and Path.home point at temporary folders and both host programs at a path that
does not exist. Some tests set the per-directory case-sensitive attribute (fsutil, not an ACL) or make a junction, only
on folders the test itself creates under tmp_path.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import warnings
from pathlib import Path

import pytest

from g6.skills import install

WINDOWS = pytest.mark.skipif(os.name != "nt", reason="Windows-only fixture (case-sensitive folder or junction)")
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


def _case_sensitive(folder: Path) -> None:
    folder.mkdir(parents=True)
    done = subprocess.run(["fsutil.exe", "file", "setCaseSensitiveInfo", str(folder), "enable"],
                          capture_output=True, timeout=30)
    if done.returncode:
        pytest.skip("cannot set the per-directory case-sensitive attribute here")


def _key(target: Path) -> str:
    return hashlib.sha256(os.path.normcase(str(target.resolve())).encode("utf-8")).hexdigest()


# --- A: the refusal raised by the in-install rollback (lines 692-695 -> 491) does not name the journal -------------

@pytest.mark.parametrize("run", ["this install", "next install"])
def test_an_edit_between_check_and_rename_is_refused_naming_the_journal(tmp_path, monkeypatch, run):
    target = tmp_path / "skills" / "mine"
    guide = _guide(tmp_path)
    assert _quiet(install.install_files, {"SKILL.md": guide}, target) == install.INSTALLED
    guide.write_bytes(b"version two\n")
    rename = Path.rename

    def edit_then_rename(self, other):
        # The person's edit lands after G6's last check (line 668) and before its rename (line 671); Limit line 13.
        if Path(self) == target and Path(other).name == "old":
            (target / "SKILL.md").write_bytes(b"my edit\n")
        return rename(self, other)

    monkeypatch.setattr(Path, "rename", edit_then_rename)
    first = _outcome(install.install_files, {"SKILL.md": guide}, target)
    monkeypatch.setattr(Path, "rename", rename)
    (pending,) = _pending(tmp_path)
    # Limit line 13 holds: the destination has the new copy and the edit is kept in the transaction folder.
    assert (target / "SKILL.md").read_bytes() == b"version two\n"
    (kept,) = target.parent.glob(".g6-install-*/old/SKILL.md")
    assert kept.read_bytes() == b"my edit\n"
    if run == "next install":
        # Control: the next run names the journal.
        outcome = _outcome(install.install_files, {"SKILL.md": guide}, target)
    else:
        outcome = first
    assert outcome.startswith("OSError: " + install.RECOVERY + ": ") and f"Journal: {pending}." in outcome, outcome
    assert pending.exists()


# --- B: Limit line 12 for a fault in the in-install rollback (line 694) ---------------------------------------------

@pytest.mark.parametrize("where", ["in-install rollback", "next run"])
def test_a_typeerror_during_recovery_is_reported_as_the_limit_states(tmp_path, monkeypatch, where):
    target = tmp_path / "skills" / "mine"
    target.parent.mkdir(parents=True)
    guide = _guide(tmp_path)
    rename = Path.rename

    def refuse_publish(self, other):
        if Path(other) == target:
            raise PermissionError(13, "fixture: publish refused", str(other))
        return rename(self, other)

    def broken(*args, **kwargs):
        raise TypeError("a fault inside G6")

    if where == "next run":
        # Control: leave a prepared journal behind first, then recover it on the next run with the same fault.
        recover = install._recover
        monkeypatch.setattr(Path, "rename", refuse_publish)
        monkeypatch.setattr(install, "_recover", lambda *args: [])
        with pytest.raises(PermissionError):
            _quiet(install.install_files, {"SKILL.md": guide}, target)
        monkeypatch.setattr(Path, "rename", rename)
        monkeypatch.setattr(install, "_recover", recover)
        monkeypatch.setattr(install, "_staging_inventory", broken)
        outcome = _outcome(install.recover_installs, target)
    else:
        monkeypatch.setattr(Path, "rename", refuse_publish)
        monkeypatch.setattr(install, "_staging_inventory", broken)
        outcome = _outcome(install.install_files, {"SKILL.md": guide}, target)
    (pending,) = _pending(tmp_path)
    assert ("Limit: an unexpected ValueError, TypeError or KeyError during recovery is reported as a malformed "
            "transaction naming its journal; the journal is kept.") in install.__doc__
    assert outcome.startswith("OSError: " + install.RECOVERY + ": malformed transaction Journal: " + str(pending)), \
        outcome
    assert pending.exists() and not target.exists()


# --- C: Limit line 10 for twins in different parents when the cleanup is held at the staging folder itself ---------

@WINDOWS
@pytest.mark.parametrize("held", ["a file", "the staging folder"])
def test_a_twin_in_another_parent_stops_as_the_limit_states(tmp_path, monkeypatch, held):
    root = tmp_path / "wsl-made"
    _case_sensitive(root)
    first = root / "MyProject" / "skills" / "mine"
    second = root / "myproject" / "skills" / "mine"
    guide = _guide(tmp_path)
    assert _quiet(install.install_files, {"SKILL.md": guide}, first) == install.INSTALLED
    original = install._remove_tree

    def remove(path):
        # Another program holds a file of the earlier copy, or has the transaction folder as its working folder.
        # Compare spellings: WindowsPath equality ignores case, and these twins differ only in case.
        if str(path.parent) == str(first.parent) and held == "the staging folder" and path.name.startswith(".g6-"):
            raise PermissionError(13, "fixture: held open", str(path))
        if path.name == "SKILL.md" and held == "a file" and str(path).startswith(str(first.parent) + os.sep):
            raise PermissionError(13, "fixture: held open", str(path))
        return original(path)

    monkeypatch.setattr(install, "_remove_tree", remove)
    guide.write_bytes(b"version two\n")
    assert _quiet(install.install_files, {"SKILL.md": guide}, first).startswith(install.UPDATED + ": ")
    (pending,) = _pending(tmp_path)
    held_journal = pending.read_bytes()
    (staging,) = first.parent.glob(".g6-install-*")
    reply = _outcome(install.install_files, {"SKILL.md": guide}, second)
    assert (first / "SKILL.md").read_bytes() == b"version two\n" and staging.exists()
    journal_after = pending.read_bytes() if pending.exists() else None
    if held == "the staging folder":
        # LEAD NOTE 2026-12-01 (ruling C, stated limit): Limit 10 now states that when only the empty transaction
        # folder is held, an install to a twin in another parent installs and retires the journal, leaving that empty
        # folder; nothing is removed. Assert that text and the behaviour it describes. The control [a file] is unchanged.
        # repair 3 (2026-12-01): Limit reworded (F4)
        limit = ("Limit: in a case-sensitive folder, two destinations whose names differ only in case share one state "
                 "record and one install journal; while a cleanup for one is held, an install to the other replies "
                 "G6_SKILL_NOT_INSTALLED when the two share a parent folder (G6_SKILL_KEPT_PERSONAL when the other "
                 "already holds a folder G6 did not install), and otherwise stops with G6_SKILL_RECOVERY_REQUIRED "
                 "naming that journal (or retires the journal, leaving the empty transaction folder, and installs "
                 "unless the other holds a folder G6 did not install, when only that empty folder is held); "
                 "nothing is removed.")
        assert " ".join(limit.split()) in " ".join(install.__doc__.split())
        assert reply.startswith(("returned '" + install.INSTALLED + ": ", 'returned "' + install.INSTALLED + ": ")), \
            reply
        assert journal_after is None and not pending.exists(), "journal kept"
        assert staging.is_dir() and not any(staging.iterdir()), sorted(p.name for p in staging.iterdir())
        assert (second / "SKILL.md").read_bytes() == b"version two\n"
        return
    # The Limit: "... and otherwise stops with G6_SKILL_RECOVERY_REQUIRED naming that journal; nothing is removed."
    assert reply.startswith("OSError: " + install.RECOVERY + ": ") and f"Journal: {pending}." in reply, \
        (reply, "journal kept" if journal_after == held_journal else
         ("journal replaced" if journal_after else "journal retired"), sorted(p.name for p in staging.iterdir()),
         "twin installed" if second.exists() else "twin absent")
    assert journal_after == held_journal and not second.exists()


# --- D: a journal that is a link is refused without the journal form (line 561 -> 188) ------------------------------

@WINDOWS
@pytest.mark.parametrize("kind", ["junction", "garbage bytes"])
def test_a_journal_g6_cannot_read_is_refused_naming_the_journal(tmp_path, kind):
    import _winapi

    target = tmp_path / "skills" / "mine"
    target.parent.mkdir(parents=True)
    root = _root(tmp_path)
    root.mkdir(parents=True)
    pending = root / f"{_key(target)}.pending"
    if kind == "junction":
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        _winapi.CreateJunction(str(elsewhere), str(pending))
    else:
        # Control: an unreadable regular journal is refused in the journal form.
        pending.write_bytes(b"\xff not json")
    outcome = _outcome(install.install_files, {"SKILL.md": _guide(tmp_path)}, target)
    try:
        assert outcome.startswith("OSError: " + install.RECOVERY + ": ") and f"Journal: {pending}." in outcome, outcome
        assert not target.exists()
    finally:
        if kind == "junction":
            os.rmdir(pending)  # removes the junction only, never its target


# --- E: the wrapper skips naming when "Journal:" occurs anywhere in the message (line 529) --------------------------

@pytest.mark.parametrize("folder", ["Journal: notes", "notes"])
def test_a_refusal_whose_path_holds_the_word_journal_still_names_the_journal(tmp_path, monkeypatch, folder):
    # A POSIX folder may be named "Journal: notes"; Windows cannot hold the colon, so the message is injected.
    target = tmp_path / "skills" / "mine"
    target.parent.mkdir(parents=True)
    root = _root(tmp_path)
    root.mkdir(parents=True)
    pending = root / f"{_key(target)}.pending"
    pending.write_bytes(b"{}")

    def refuse(*args):
        raise OSError(f"{install.RECOVERY}: retained changed transaction tree at /home/u/{folder}/skills/.g6-install-x")

    monkeypatch.setattr(install, "_recover", refuse)
    outcome = _outcome(install._recover_named, target, pending, root / "x.json", "d", "skill/mine")
    if folder == "Journal: notes":
        # LEAD NOTE 2026-12-01 (ruling E, stated limit): on POSIX a recovery refusal whose path itself contains
        # `Journal:` is passed on without naming the journal again. Assert that Limit text and that the refusal passes
        # through unchanged and unnamed. The control [notes] is unchanged.
        # repair 3 (2026-12-01): Limit reworded (F3)
        limit = ("Limit: a recovery refusal whose message already contains `Journal:` (a POSIX path, or a file name "
                 "an earlier journal listed) is passed on without naming the journal.")
        assert " ".join(limit.split()) in " ".join(install.__doc__.split())
        assert outcome == ("OSError: " + install.RECOVERY + ": retained changed transaction tree at "
                           f"/home/u/{folder}/skills/.g6-install-x"), outcome
        assert f"Journal: {pending}." not in outcome
        return
    assert outcome.startswith("OSError: " + install.RECOVERY + ": ") and f"Journal: {pending}." in outcome, outcome


# --- controls for the new ValueError catch (lines 569-584) ----------------------------------------------------------

def _journal(tmp_path, destination: str, *, key: str | None = None, **extra) -> Path:
    root = _root(tmp_path)
    root.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(b"x").hexdigest()
    after = {"version": 1, "destination": destination, "skill_id": "skill/mine", "tree": {"SKILL.md": digest}}
    key = key or hashlib.sha256(destination.encode("utf-8", "surrogatepass")).hexdigest()
    pending = root / f"{key}.pending"
    install._save(pending, {"before": None, "after": after, "staging": ".g6-install-x", "phase": "published",
                            "work": {}, **extra})
    return pending


@pytest.mark.parametrize("damage", ["nul", "surrogate-in-scope", "surrogate-skill-id", "too-long"])
def test_control_an_unresolvable_or_unencodable_journal_is_refused_by_name_and_kept(tmp_path, damage):
    skills = tmp_path / "skills"
    skills.mkdir()
    target = skills / "mine"
    if damage == "nul":
        pending = _journal(tmp_path, os.path.normcase(str(tmp_path / "other" / "a\x00b")))
        outcome = _outcome(install.install_files, {"SKILL.md": _guide(tmp_path)}, target)
    elif damage == "surrogate-in-scope":
        pending = _journal(tmp_path, os.path.normcase(str(skills.resolve() / "a\ud800b")), key="0" * 64)
        outcome = _outcome(install.recover_installs, skills, children=True)
    elif damage == "surrogate-skill-id":
        destination = os.path.normcase(str(target.resolve()))
        pending = _journal(tmp_path, destination)
        journal = install._load(pending)
        journal["after"]["skill_id"] = "skill/\ud800"
        install._save(pending, journal)  # json.dumps escapes the surrogate as ASCII
        outcome = _outcome(install.recover_installs, target)
    else:
        pending = _journal(tmp_path, os.path.normcase(str(tmp_path / "other" / ("a" * 33000))))
        outcome = _outcome(install.recover_installs, target)
    assert outcome.startswith("OSError: " + install.RECOVERY + ": ") and f"Journal: {pending}." in outcome, outcome
    assert pending.exists() and not target.exists()


def test_control_a_well_formed_journal_for_another_folder_is_left_alone(tmp_path):
    other = tmp_path / "other" / "mine"
    other.parent.mkdir(parents=True)
    pending = _journal(tmp_path, os.path.normcase(str(other.resolve())))
    target = tmp_path / "skills" / "mine"
    assert _quiet(install.install_files, {"SKILL.md": _guide(tmp_path)}, target) == install.INSTALLED
    assert pending.exists()


def test_control_the_value_error_refusal_keeps_its_cause(tmp_path):
    _journal(tmp_path, os.path.normcase(str(tmp_path / "other" / "a\x00b")))
    with pytest.raises(OSError) as caught:
        _quiet(install.recover_installs, tmp_path / "skills" / "mine")
    assert isinstance(caught.value.__cause__, ValueError)
