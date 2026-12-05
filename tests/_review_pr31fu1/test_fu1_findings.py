"""Review 1 of the skill installer follow-up (1aa4cdc0): the malformed-journal catch, the _cleanup re-raise rule, the
two Limit sentences.

Everything is under tmp_path; G6_HOME and Path.home point at temporary folders. Some tests set the per-directory
case-sensitive attribute (fsutil, not an ACL) on a folder the test itself creates under tmp_path.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import warnings
from pathlib import Path

import pytest

from g6.skills import install

WINDOWS = pytest.mark.skipif(os.name != "nt", reason="per-directory case sensitivity is a Windows attribute")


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


def _outcome(call, *args, **kwargs):
    try:
        return "returned " + repr(_quiet(call, *args, **kwargs))
    except OSError as exc:
        return "OSError: " + str(exc)
    except Exception as exc:  # noqa: BLE001 - the observed type is the finding
        return "ESCAPED " + type(exc).__name__ + ": " + str(exc)


def _journal(tmp_path, destination: str, *, key: str | None = None, **extra) -> Path:
    """A parseable journal as a hand edit or a damaged disk could leave it; `key` defaults to the destination's."""
    root = _root(tmp_path)
    root.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(b"x").hexdigest()
    after = {"version": 1, "destination": destination, "skill_id": "skill/mine", "tree": {"SKILL.md": digest}}
    key = key or hashlib.sha256(destination.encode("utf-8", "surrogatepass")).hexdigest()
    pending = root / f"{key}.pending"
    install._save(pending, {"before": None, "after": after, "staging": ".g6-install-x", "phase": "published",
                            "work": {}, **extra})
    return pending


# --- F1: a destination holding a NUL escapes as ValueError from every recovery, before the new catch ------------

@pytest.mark.parametrize("bad", ["a\x00b", "plain"])
def test_a_journal_whose_destination_cannot_be_resolved_is_refused_by_name(tmp_path, bad):
    elsewhere = tmp_path / "other" / "skills" / bad
    if bad == "plain":
        # Control: a well-formed journal for another destination is out of scope and left alone.
        pending = _journal(tmp_path, os.path.normcase(str(elsewhere.resolve())))
    else:
        pending = _journal(tmp_path, os.path.normcase(str(elsewhere)))
    target = tmp_path / "skills" / "mine"
    target.parent.mkdir(parents=True)
    outcome = _outcome(install.recover_installs, target)
    if bad == "plain":
        assert outcome == "returned []", outcome
    else:
        # The journal is for another folder, yet it stops this install; the person must be told which file it is.
        assert outcome.startswith("OSError: " + install.RECOVERY + ": ") and f"Journal: {pending}." in outcome, outcome
    assert pending.exists()


# --- F2: a destination G6 cannot encode escapes the children scan as UnicodeEncodeError ----------------------------

@pytest.mark.parametrize("name", ["a\ud800b", "plain"])
def test_a_journal_in_the_children_scan_is_refused_by_name(tmp_path, name):
    skills = tmp_path / "skills"
    skills.mkdir()
    destination = os.path.normcase(str((skills / name).resolve()))
    # A wrong key: the plain control reaches the key check (line 566) and is refused by name there.
    pending = _journal(tmp_path, destination, key="0" * 64)
    outcome = _outcome(install.recover_installs, skills, children=True)
    assert outcome.startswith("OSError: " + install.RECOVERY + ": ") and f"Journal: {pending}." in outcome, outcome
    assert pending.exists()


# --- F3: install_files' own _recover (line 607) refuses a misplaced journal without naming it -----------------------

@pytest.mark.parametrize("call", ["install_files", "recover_installs(other)"])
def test_a_journal_at_this_destinations_key_for_another_folder_is_refused_by_name(tmp_path, call):
    target = tmp_path / "skills" / "mine"
    target.parent.mkdir(parents=True)
    other = tmp_path / "other" / "mine"
    other.parent.mkdir(parents=True)
    key = hashlib.sha256(os.path.normcase(str(target.resolve())).encode()).hexdigest()
    pending = _journal(tmp_path, os.path.normcase(str(other.resolve())), key=key)
    if call == "install_files":
        outcome = _outcome(install.install_files, {"SKILL.md": _guide(tmp_path)}, target)
    else:
        # Control: the scan names the same journal when it is in scope.
        outcome = _outcome(install.recover_installs, other)
    assert outcome.startswith("OSError: " + install.RECOVERY + ": ") and f"Journal: {pending}." in outcome, outcome
    assert pending.exists() and not target.exists()


# --- F4: Limit line 10 for a twin that exists beside the held one -------------------------------------------------

@WINDOWS
@pytest.mark.parametrize("twin", ["absent", "personal"])
def test_a_twin_in_the_same_folder_replies_as_the_limit_states(tmp_path, monkeypatch, twin):
    root = tmp_path / "wsl-made"
    _case_sensitive(root)
    (root / "skills").mkdir()
    first, second = root / "skills" / "Mine", root / "skills" / "mine"
    guide = _guide(tmp_path)
    assert _quiet(install.install_files, {"SKILL.md": guide}, first) == install.INSTALLED
    if twin == "personal":
        second.mkdir()
        (second / "SKILL.md").write_bytes(b"my own skill\n")
    original = install._remove_tree

    def remove(path):
        if path.name == "SKILL.md":
            raise OSError("fixture file held open")
        return original(path)

    monkeypatch.setattr(install, "_remove_tree", remove)
    guide.write_bytes(b"version two\n")
    assert _quiet(install.install_files, {"SKILL.md": guide}, first).startswith(install.UPDATED + ": ")
    reply = _outcome(install.install_files, {"SKILL.md": guide}, second)
    assert (first / "SKILL.md").read_bytes() == b"version two\n"
    if twin == "personal":
        assert (second / "SKILL.md").read_bytes() == b"my own skill\n"
    else:
        assert not second.exists()
    # LEAD NOTE 2026-12-01 (ruling F4, stated limit): when the twin already holds a folder G6 did not install, the
    # install keeps it and replies G6_SKILL_KEPT_PERSONAL; the Limit says so.
    assert ("an install to the other replies G6_SKILL_NOT_INSTALLED when the two share a parent folder "
            "(G6_SKILL_KEPT_PERSONAL when the other already holds a folder G6 did not install)" in install.__doc__)
    if twin == "personal":
        assert reply.startswith("returned 'G6_SKILL_KEPT_PERSONAL"), reply
    else:
        assert reply.startswith("returned 'G6_SKILL_NOT_INSTALLED: "), reply


# --- F5: the new catch also renames a G6 fault on a well-formed journal "malformed transaction" ------------------

def _published_with_garbage(tmp_path):
    """A real install whose cleanup is left pending, so its well-formed G6 journal remains."""
    target = tmp_path / "skills" / "mine"
    guide = _guide(tmp_path)
    assert _quiet(install.install_files, {"SKILL.md": guide}, target) == install.INSTALLED
    guide.write_bytes(b"version two\n")
    original = install._remove_tree

    def held(path):
        raise OSError("fixture file held open")

    install._remove_tree = held
    try:
        reply = _quiet(install.install_files, {"SKILL.md": guide}, target)
    finally:
        install._remove_tree = original
    assert reply.startswith(install.UPDATED + ": " + install.CLEANUP + ": "), reply
    (pending,) = _root(tmp_path).glob("*.pending")
    return target, pending


@pytest.mark.parametrize("fault", [TypeError, OSError])
def test_a_g6_fault_on_a_well_formed_journal_is_reported_as_the_limit_states(tmp_path, monkeypatch, fault):
    target, pending = _published_with_garbage(tmp_path)

    def broken(*args, **kwargs):
        raise fault("a fault inside G6, not in the journal")

    monkeypatch.setattr(install, "_staging_inventory", broken)
    monkeypatch.setattr(install, "_tree", broken)
    outcome = _outcome(install.recover_installs, target)
    assert pending.exists()
    if fault is OSError:
        # Control (OSError): the fault is reported as itself.
        assert "malformed transaction" not in outcome, outcome
    else:
        # LEAD NOTE 2026-12-01 (ruling F5, stated limit): an unexpected ValueError, TypeError or KeyError during
        # recovery is reported as a malformed transaction naming its journal; the journal is kept (asserted above).
        assert "malformed transaction" in outcome and "Journal:" in outcome, outcome
        assert ("Limit: an unexpected ValueError, TypeError or KeyError during recovery is reported as a malformed "
                "transaction naming its journal; the journal is kept.") in install.__doc__


# --- controls for the new catch: each shape is refused by name and nothing is left half-replaced -------------------

def _prepared_mid_swap(tmp_path, **damage):
    """A G6 journal killed between its two renames: target holds the new copy, old holds the earlier copy."""
    target = tmp_path / "skills" / "mine"
    guide = _guide(tmp_path)
    assert _quiet(install.install_files, {"SKILL.md": guide}, target) == install.INSTALLED
    guide.write_bytes(b"version two\n")
    rename = Path.rename
    stop = []

    def die_after_publish(self, other):
        result = rename(self, other)
        if Path(other) == target:
            stop.append(1)
            raise KeyboardInterrupt  # stands for process death after the publish rename
        return result

    Path.rename = die_after_publish
    recover = install._recover
    install._recover = lambda *args: []
    try:
        with pytest.raises(KeyboardInterrupt):
            install.install_files({"SKILL.md": guide}, target)
    finally:
        Path.rename = rename
        install._recover = recover
    assert stop
    (pending,) = _root(tmp_path).glob("*.pending")
    journal = install._load(pending)
    assert journal["phase"] == "prepared" and (target / "SKILL.md").read_bytes() == b"version two\n"
    journal.update(damage)
    install._save(pending, journal)
    return target, pending


@pytest.mark.parametrize("damage", [{"work": "x"}, {"work": [1]}, {"intent": {"data": "00"}},
                                    {"intent": ["new/SKILL.md"]}, {"intent": {"name": "new/SKILL.md", "data": "zz"}},
                                    {"personal_return": ["x"]}, {"personal_return": {"no": "tree"}},
                                    {"removing": [1], "garbage": {"x": None}}])
def test_control_a_malformed_shape_is_refused_by_name_and_the_destination_is_whole(tmp_path, damage):
    target, pending = _prepared_mid_swap(tmp_path, **damage)
    outcome = _outcome(install.recover_installs, target)
    assert outcome.startswith("OSError: " + install.RECOVERY + ": malformed transaction Journal: " + str(pending)), \
        outcome
    assert isinstance(outcome, str) and pending.exists()
    # Whatever moved before the shape error, the destination holds one whole copy, never a mix or nothing.
    assert (target / "SKILL.md").read_bytes() in (b"version one\n", b"version two\n")
    assert set(p.name for p in target.iterdir()) == {"SKILL.md", install.MARKER}


def test_control_the_refusal_keeps_its_cause(tmp_path):
    target, pending = _prepared_mid_swap(tmp_path, work="x")
    with pytest.raises(OSError) as caught:
        _quiet(install.recover_installs, target)
    assert isinstance(caught.value.__cause__, ValueError)


def test_control_a_fault_between_the_two_restoring_renames_keeps_the_journal_and_the_next_run_restores(
        tmp_path, monkeypatch):
    target, pending = _prepared_mid_swap(tmp_path)
    matches, calls = install._matches, []

    def flaky(folder, record):
        calls.append(folder.name)
        if folder.name == "old" and calls.count("old") == 2:  # line 496: target already moved to new
            raise TypeError("a fault inside G6")
        return matches(folder, record)

    monkeypatch.setattr(install, "_matches", flaky)
    outcome = _outcome(install.recover_installs, target)
    assert "malformed transaction" in outcome and pending.exists() and not target.exists(), outcome
    monkeypatch.setattr(install, "_matches", matches)
    assert _quiet(install.recover_installs, target) == [] and not pending.exists()
    assert (target / "SKILL.md").read_bytes() == b"version one\n"


@pytest.mark.parametrize("held_in", ["G6_SKILL_RECOVERY_REQUIRED", "plain"])
def test_control_a_save_error_in_cleanup_becomes_a_notice_whatever_the_folder_is_named(tmp_path, monkeypatch,
                                                                                       held_in):
    target = tmp_path / held_in / "skills" / "mine"
    guide = _guide(tmp_path)
    assert _quiet(install.install_files, {"SKILL.md": guide}, target) == install.INSTALLED
    guide.write_bytes(b"version two\n")
    save = install._save

    def failing(path, value):
        if value is None and path.suffix == ".pending":
            raise PermissionError(13, "fixture: journal held", str(path))
        return save(path, value)

    monkeypatch.setattr(install, "_save", failing)
    reply = _quiet(install.install_files, {"SKILL.md": guide}, target)
    assert reply.startswith(install.UPDATED + ": " + install.CLEANUP + ": "), reply
    monkeypatch.setattr(install, "_save", save)
    assert _quiet(install.recover_installs, target) == [] and not list(_root(tmp_path).glob("*.pending"))


@pytest.mark.parametrize("prefix", ["", "cannot check: "])
def test_control_a_cleanup_refusal_is_raised_only_with_the_code_in_front(tmp_path, monkeypatch, prefix):
    target, pending = _published_with_garbage(tmp_path)

    def refuse(path):
        raise OSError(prefix + install.RECOVERY + ": fixture refusal")

    monkeypatch.setattr(install, "_remove_tree", refuse)
    outcome = _outcome(install.recover_installs, target)
    if prefix:
        assert outcome.startswith("returned ['" + install.CLEANUP + ": cannot check: "), outcome
    else:
        assert outcome.startswith("OSError: " + install.RECOVERY + ": fixture refusal Journal: "), outcome
    assert pending.exists()
