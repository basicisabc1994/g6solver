# SPDX-License-Identifier: Apache-2.0
"""Repair 1: receipts belong to one settings file and arm only after installation."""
import argparse
import json
from pathlib import Path

import pytest

from g6.cli import setup


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-a"))
    monkeypatch.setenv("G6_CLAUDE", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_CODEX", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")


def settings(folder, command):
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "settings.json"
    original = {"statusLine": {"type": "command", "command": command, "padding": 0}, "theme": "dark"}
    target.write_text(json.dumps(original), encoding="utf-8")
    return target, original


def install():
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    said = []
    setup.statusline(parser.parse_args(["--statusline"]), lambda _: pytest.fail("unexpected prompt"), said.append)
    return said


@pytest.mark.parametrize("order", [("a", "b"), ("b", "a")])
def test_two_config_directories_restore_their_own_originals(tmp_path, monkeypatch, order):
    targets = {}
    for name in ("a", "b"):
        target, original = settings(tmp_path / f"claude-{name}", f"echo {name}")
        targets[name] = target, original
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(target.parent))
        install()
        assert "g6._allowance.statusline" in json.loads(target.read_text(encoding="utf-8"))["statusLine"]["command"]
    for name in order:
        target, original = targets[name]
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(target.parent))
        assert setup.remove_statusline(lambda _: None) == 0
        assert json.loads(target.read_text(encoding="utf-8")) == original


def test_removing_an_uninstalled_directory_leaves_both_directories_alone(tmp_path, monkeypatch):
    target_a, original_a = settings(tmp_path / "claude-a", "echo a")
    install()
    installed_a = target_a.read_bytes()
    target_b, original_b = settings(tmp_path / "claude-b", "echo b")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(target_b.parent))
    # A refusal or a no-op is acceptable; B must never consume A's receipt.
    setup.remove_statusline(lambda _: None)
    assert json.loads(target_b.read_text(encoding="utf-8")) == original_b
    assert target_a.read_bytes() == installed_a
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(target_a.parent))
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(target_a.read_text(encoding="utf-8")) == original_a


def test_failed_settings_replace_leaves_no_receipt_that_can_overwrite_a_later_edit(tmp_path, monkeypatch):
    target, original = settings(tmp_path / "claude-a", "echo original")
    ordinary = setup.os.replace

    def fail_settings(source, destination):
        if Path(destination) == target:
            raise OSError("injected settings replace failure")
        return ordinary(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(setup.os, "replace", fail_settings)
        assert any("nothing was installed" in line for line in install())
    assert json.loads(target.read_text(encoding="utf-8")) == original
    later = {**original, "statusLine": {"type": "command", "command": "echo later"}}
    target.write_text(json.dumps(later), encoding="utf-8")
    setup.remove_statusline(lambda _: None)
    assert json.loads(target.read_text(encoding="utf-8")) == later


def test_receipt_arming_failure_restores_settings_and_cannot_undo_a_later_edit(tmp_path, monkeypatch):
    target, original = settings(tmp_path / "claude-a", "echo original")
    ordinary = setup.os.replace
    settings_were_written = []
    # LEAD NOTE 2026-12-09 (wire-improve repair 3 correction): backup and journal now live under G6_HOME/setup too,
    # so the fault targets the receipt record path exactly (receipt arming), not the first replace under that folder.
    receipt = Path(setup._statusline_record(target)[0])

    def fail_receipt(source, destination):
        destination = Path(destination)
        if destination == receipt:
            settings_were_written.append("g6._allowance.statusline" in target.read_text(encoding="utf-8"))
            raise OSError("injected receipt replace failure")
        return ordinary(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(setup.os, "replace", fail_receipt)
        assert any("nothing was installed" in line for line in install())
    assert settings_were_written == [True]
    assert json.loads(target.read_text(encoding="utf-8")) == original
    later = {**original, "theme": "light", "statusLine": {"type": "command", "command": "echo later"}}
    target.write_text(json.dumps(later), encoding="utf-8")
    setup.remove_statusline(lambda _: None)
    assert json.loads(target.read_text(encoding="utf-8")) == later
