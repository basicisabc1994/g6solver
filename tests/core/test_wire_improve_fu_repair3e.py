# SPDX-License-Identifier: Apache-2.0
"""Refusals distinguish preserved state from partial work and name private files safely."""
import argparse
import json
import os
from pathlib import Path
import re

import pytest

from g6.cli import setup
from g6.cli import _statusline_lock as locks


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch, isolated_claude_config_dir, isolated_codex_home, no_real_host_program):
    for name, child in (("HOME", "fixture-person"), ("USERPROFILE", "fixture-person"),
                        ("G6_HOME", "state"), ("CLAUDE_CONFIG_DIR", "claude"), ("CODEX_HOME", "codex")):
        folder = tmp_path / child
        folder.mkdir(exist_ok=True)
        monkeypatch.setenv(name, str(folder))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "fixture-person")
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, "C:" + r"\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")


def install(say):
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    setup.statusline(parser.parse_args(["--statusline"]), lambda _: "no", say)


def seed():
    target = setup._claude_settings()
    target.parent.mkdir(parents=True, exist_ok=True)
    original = b'{"statusLine":{"type":"command","command":"echo original"},"theme":"dark"}'
    target.write_bytes(original)
    return target, original


def private_free(messages):
    text = " ".join(messages)
    assert text
    # LEAD NOTE 2026-12-10 (wimp fu r3 step 4): a drive is a letter plus ":" followed by a separator, the end,
    # whitespace or a quote; an ordinary "word:" (e.g. "line:", "CHANGED:") is not a drive.
    assert not re.search(r"(?<![A-Za-z0-9_])[A-Za-z]:(?:[\\/]|$|(?=[\s\"']))|\\\\|(?<![\w$~/])/(?!/)", text), text
    assert "fixture-person" not in text
    assert "MASKED" not in text
    for name in ("HOME", "USERPROFILE", "CLAUDE_CONFIG_DIR", "G6_HOME", "CODEX_HOME"):
        if os.environ.get(name):
            assert os.environ[name] not in text


# LEAD NOTE 2026-12-10 (wimp fu r3 step 4): the checker itself still catches drives and UNC paths.
@pytest.mark.parametrize("text", ["\\".join(("C:", "Users", "x")), "d:/tmp", "E:", "edit E: now",
                                  'file "F:"', r"\\server\share"])
def test_private_checker_catches_drive_and_unc_paths(text):
    with pytest.raises(AssertionError):
        private_free([text])


@pytest.mark.parametrize("text", ["line: 3", "CHANGED: x", "G6_E_STATUSLINE_CHANGED: kept ~/.claude/settings.json"])
def test_private_checker_allows_ordinary_labels(text):
    private_free([text])


@pytest.mark.parametrize("root", ["home", "config"])
@pytest.mark.parametrize("refusal", ["changed", "unmanaged", "identity"])
@pytest.mark.parametrize("operation", ["remove", "recover"])
def test_prewrite_refusal_preserves_state_and_names_file(monkeypatch, root, refusal, operation):
    """A blanket unknown-state message or bare placeholder breaks preflight recovery guidance."""
    if root == "home":
        monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    target, _ = seed()
    install(lambda _: None)
    if refusal == "changed":
        changed = json.loads(target.read_bytes())
        changed["statusLine"]["command"] = "echo edited"
        target.write_bytes(json.dumps(changed).encode())
    elif refusal == "unmanaged":
        setup._statusline_record(target)[0].unlink()
        setup._statusline_files(target)[1].unlink()
    else:
        monkeypatch.setattr(locks, "_directory_identity", lambda _: (_ for _ in ()).throw(ValueError("no identity")))
    before = target.read_bytes()
    state = Path(os.environ["G6_HOME"])
    evidence = {p.relative_to(state): p.read_bytes() for p in state.rglob("*") if p.is_file()}
    messages = []
    if operation == "remove":
        assert setup.remove_statusline(messages.append) == 2
    else:
        assert not setup.recover_statusline(messages.append)
    text = " ".join(messages)
    assert "nothing was changed" in text
    assert "state is unknown" not in text
    assert "G6_E_STATUSLINE_" + refusal.upper() in text
    named = "~/.claude/settings.json" if root == "home" else "$CLAUDE_CONFIG_DIR/settings.json"
    assert (named if refusal != "identity" else named.rsplit("/", 1)[0]) in text
    assert target.read_bytes() == before
    assert {p.relative_to(state): p.read_bytes() for p in state.rglob("*") if p.is_file()} == evidence
    private_free(messages)


def test_os_error_after_settings_restore_is_unknown(monkeypatch):
    """A cleanup OS refusal must not falsely promise that settings were untouched."""
    target, original = seed()
    install(lambda _: None)
    record = setup._statusline_record(target)[0]
    ordinary = setup._statusline_unlink

    def unlink(path):
        if path == record:
            raise OSError("synthetic failure " + str(target))
        return ordinary(path)

    monkeypatch.setattr(setup, "_statusline_unlink", unlink)
    messages = []
    assert setup.remove_statusline(messages.append) == 2
    text = " ".join(messages)
    assert "G6_E_STATUSLINE_IO" in text and "state is unknown" in text
    assert "nothing was changed" not in text
    assert json.loads(target.read_bytes()) == json.loads(original)
    assert record.exists()
    private_free(messages)


def test_identity_refusal_after_noop_preparation_is_still_prewrite(monkeypatch):
    """Missing staging cleanup and an existing parent must not count as partial removal."""
    target, _ = seed()
    install(lambda _: None)
    before = target.read_bytes()
    state = Path(os.environ["G6_HOME"])
    evidence = {p.relative_to(state): p.read_bytes() for p in state.rglob("*") if p.is_file()}
    ordinary = setup._statusline_mutate

    def mutate(action, *args, **kwargs):
        if action.__name__ == "mkstemp":
            raise locks.identity_refusal(target)
        return ordinary(action, *args, **kwargs)

    monkeypatch.setattr(setup, "_statusline_mutate", mutate)
    messages = []
    assert setup.remove_statusline(messages.append) == 2
    text = " ".join(messages)
    assert "G6_E_STATUSLINE_IDENTITY" in text and "nothing was changed" in text
    assert "state is unknown" not in text
    assert target.read_bytes() == before
    assert {p.relative_to(state): p.read_bytes() for p in state.rglob("*") if p.is_file()} == evidence
    private_free(messages)


@pytest.mark.parametrize("operation", ["remove", "recover"])
def test_non_os_refusal_after_retirement_begins_is_unknown(monkeypatch, operation):
    """Only checking exception type loses partial evidence retirement on a later refusal."""
    target, original = seed()
    install(lambda _: None)
    target.write_bytes(original)
    backup, _ = setup._statusline_files(target)
    ordinary = setup._statusline_unlink

    def unlink(path):
        if path == backup:
            raise setup._statusline_changed(target)
        return ordinary(path)

    monkeypatch.setattr(setup, "_statusline_unlink", unlink)
    messages = []
    if operation == "remove":
        assert setup.remove_statusline(messages.append) == 2
    else:
        assert not setup.recover_statusline(messages.append)
    text = " ".join(messages)
    assert "state is unknown" in text and "nothing was changed" not in text
    assert target.read_bytes() == original
    assert backup.exists()
    private_free(messages)


@pytest.mark.parametrize("state_root", ["g6", "home"])
def test_failed_rollback_names_root_relative_backup(monkeypatch, state_root):
    """An unusable masked backup or an absolute backup path breaks manual recovery."""
    if state_root == "home":
        monkeypatch.delenv("G6_HOME")
    target, original = seed()
    record = setup._statusline_record(target)[0]
    ordinary = setup.os.replace
    replaced = []

    def replace(source, destination):
        if destination == record or (destination == target and replaced):
            raise OSError("synthetic failure " + str(target))
        if destination == target:
            replaced.append(True)
        return ordinary(source, destination)

    monkeypatch.setattr(setup.os, "replace", replace)
    messages = []
    install(messages.append)
    backup = record.with_suffix(".backup.json")
    text = " ".join(messages)
    assert "rollback failed" in text and "state is unknown" in text
    named = "$G6_HOME" if state_root == "g6" else "~/.g6"
    assert f"Backup: {named}/setup/statusline/{backup.name}." in text
    assert backup.read_bytes() == original
    assert "g6._allowance.statusline" in json.loads(target.read_bytes())["statusLine"]["command"]
    private_free(messages)


@pytest.mark.parametrize("root", ["home", "config"])
def test_success_and_identity_guidance_name_root(monkeypatch, root):
    """Success and directory guidance must use the same safe, useful names as refusals."""
    if root == "home":
        monkeypatch.delenv("CLAUDE_CONFIG_DIR")
        # Overlapping roots must still name default settings relative to home.
        monkeypatch.setenv("G6_HOME", str(Path.home()))
    target, _ = seed()
    named = "~/.claude/settings.json" if root == "home" else "$CLAUDE_CONFIG_DIR/settings.json"
    messages = []
    install(messages.append)
    assert named in " ".join(messages)
    assert setup.remove_statusline(messages.append) == 0
    assert named in messages[-1]
    messages.append(locks.identity_operator_step(target))
    assert named.rsplit("/", 1)[0] in messages[-1]
    private_free(messages)


@pytest.mark.parametrize("spelling", ["/fixture-person/private/settings.json",
                                     "Q:/fixture-person/private/settings.json",
                                     r"\\fixture-server\share\fixture-person\settings.json"])
def test_unrooted_operator_step_keeps_only_tail(spelling):
    """A filename outside named roots must never expose its drive, share or parent names."""
    messages = [setup._statusline_operator_step(spelling)]
    assert messages == ["Edit statusLine in settings.json by hand."]
    private_free(messages)
