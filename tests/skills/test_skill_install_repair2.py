# SPDX-License-Identifier: Apache-2.0
"""Review 2: portable aliases, named recovery refusals and destination spelling."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from g6.skills import install


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")


def draft(tmp_path, name="notes~1.md"):
    """The draft failed before staging completed; work still lists intended entries."""
    target = tmp_path / "skills" / "mine"
    target.parent.mkdir(parents=True)
    root = tmp_path / "state" / "skill-installs"
    root.mkdir(parents=True)
    destination = os.path.normcase(str(target.resolve()))
    digest = hashlib.sha256(b"retained bytes").hexdigest()
    after = {"version": 1, "destination": destination, "skill_id": "skill/mine",
             "tree": {"SKILL.md": digest, name: digest}}
    pending = root / (hashlib.sha256(destination.encode()).hexdigest() + ".pending")
    journal = {"before": None, "after": after, "staging": ".g6-install-draft", "phase": "prepared",
               "work": {"new": None, "new/SKILL.md": digest, "new/" + name: digest}}
    install._save(pending, journal)
    return target, pending, journal


@pytest.mark.parametrize("name", [f"nested/ref~{digit}.md" for digit in "0123456789"])
def test_short_name_shape_is_refused_before_journalling(tmp_path, name):
    source = tmp_path / "source.md"
    source.write_bytes(b"instructions\n")
    target = tmp_path / "skills" / "mine"
    with pytest.raises(OSError, match="G6_SKILL_SOURCE_INVALID"):
        install.install_files({"SKILL.md": source, name: source}, target)
    assert not list((tmp_path / "state").rglob("*.pending"))
    assert not target.exists()
    assert install.install_files({"SKILL.md": source}, target) == install.INSTALLED


@pytest.mark.parametrize("name", ["reference~.md", "nested/~x.md", "references-long-name.md"])
def test_other_tilde_and_long_names_still_install(tmp_path, name):
    source = tmp_path / "source.md"
    source.write_bytes(b"instructions\n")
    target = tmp_path / "skills" / "mine"
    assert install.install_files({"SKILL.md": source, name: source}, target) == install.INSTALLED
    assert (target / name).read_bytes() == b"instructions\n"


def test_removed_short_name_draft_retires_and_destination_is_usable(tmp_path):
    target, pending, _ = draft(tmp_path)
    source = tmp_path / "source.md"
    source.write_bytes(b"instructions\n")
    assert install.install_files({"SKILL.md": source}, target) == install.INSTALLED
    assert not pending.exists()
    assert (target / "SKILL.md").read_bytes() == b"instructions\n"


@pytest.mark.parametrize("failure", ["missing-staging", "invalid-phase", "invalid-record"])
def test_recovery_refusal_names_journal_without_changing_original_message(tmp_path, failure):
    target, pending, journal = draft(tmp_path, "notes.md")
    message = "recorded staging tree is missing"
    if failure == "invalid-phase":
        journal["phase"] = "invalid"
        message = "invalid transaction phase"
    elif failure == "invalid-record":
        journal["after"]["version"] = 2
        message = "transaction does not belong to this destination and skill"
    install._save(pending, journal)
    with pytest.raises(OSError, match=install.RECOVERY) as caught:
        install.recover_installs(target)
    original, advice = str(caught.value).split(" Journal: ", 1)
    assert original == "G6_SKILL_RECOVERY_REQUIRED: " + message
    assert advice == (f"{pending}. No install runs while it is there. "
                      "If no G6 install is running, move that file out of the folder "
                      "(do not delete it; a folder named .g6-install-<id> beside a skill may hold that skill's "
                      "earlier copy), then run the command again.")
    assert str(caught.value).count("Journal:") == 1
    assert pending.exists()


@pytest.mark.parametrize("message", ["plain filesystem error", "G6_SKILL_RECOVERY_REQUIRED: already named Journal: fixture"])
def test_other_oserrors_and_already_named_refusals_pass_through(tmp_path, monkeypatch, message):
    target, pending, _ = draft(tmp_path)
    error = OSError(message)

    def refuse(*args):
        raise error

    monkeypatch.setattr(install, "_recover", refuse)
    before = pending.read_bytes()
    with pytest.raises(OSError) as caught:
        install.recover_installs(target)
    assert caught.value is error
    assert pending.read_bytes() == before


def test_journal_keeps_real_path_but_records_keep_canonical_destination(tmp_path, monkeypatch):
    target = tmp_path / "MyProject" / "skills" / "Mine"
    source = tmp_path / "source.md"
    source.write_bytes(b"instructions\n")
    cleanup = install._cleanup

    def interrupt(*args):
        raise KeyboardInterrupt("fixture: stopped after publication")

    monkeypatch.setattr(install, "_cleanup", interrupt)
    with pytest.raises(KeyboardInterrupt):
        install.install_files({"SKILL.md": source}, target)
    root = tmp_path / "state" / "skill-installs"
    pending, = root.glob("*.pending")
    journal = json.loads(pending.read_bytes())
    assert journal.get("path") == str(target.resolve())
    assert journal["after"]["destination"] == os.path.normcase(str(target.resolve()))
    assert "path" not in journal["after"] and journal["before"] is None
    state, = root.glob("*.json")
    assert "path" not in json.loads(state.read_bytes())
    monkeypatch.setattr(install, "_cleanup", cleanup)
    assert install.recover_installs(target) == []
    assert not pending.exists() and not list(target.parent.glob(".g6-install-*"))
    assert (target / "SKILL.md").read_bytes() == b"instructions\n"


@pytest.mark.parametrize("path", ["different-destination", None, 7])
def test_mismatched_or_nonstring_journal_path_is_refused(tmp_path, path):
    target, pending, journal = draft(tmp_path, "notes.")
    journal["path"] = str(tmp_path / path) if isinstance(path, str) else path
    install._save(pending, journal)
    before = pending.read_bytes()
    with pytest.raises(OSError, match="invalid transaction destination") as caught:
        install.recover_installs(target)
    assert str(caught.value).startswith("G6_SKILL_RECOVERY_REQUIRED: invalid transaction destination Journal: ")
    assert str(pending) in str(caught.value)
    assert pending.read_bytes() == before


def test_draft_without_path_keeps_legacy_recovery(tmp_path):
    target, pending, _ = draft(tmp_path, "notes.")
    assert install.recover_installs(target) == []
    assert not pending.exists()
