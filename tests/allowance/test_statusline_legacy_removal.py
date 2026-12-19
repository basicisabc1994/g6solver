"""A legacy receipt without installed bytes cannot authorize a destructive rollback."""
import json
import os
import sys
from pathlib import Path

import pytest

from g6._allowance.statusline import preview
from g6.cli import setup


@pytest.mark.parametrize("edited", [False, True])
def test_legacy_receipt_without_installed_snapshot_keeps_wrapper(tmp_path, monkeypatch, edited):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "config"))
    target = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "settings.json"
    target.parent.mkdir()
    original = {"statusLine": {"type": "command", "command": "echo original", "padding": 0}}
    wrapped = json.loads(preview(original, python=sys.executable, profile="claude",
                                 shell="sh", invocation_shell="sh")["settings_line"])
    if edited:
        wrapped["statusLine"]["padding"] = 7
        wrapped["statusLine"]["command"] = wrapped["statusLine"]["command"].replace(
            "--profile=claude", "--profile=personal")
    target.write_text(json.dumps(wrapped), encoding="utf-8")
    before = target.read_bytes()
    legacy = tmp_path / "home/setup/statusline.json"
    legacy.parent.mkdir(parents=True)
    legacy.write_text(json.dumps({"settings": str(target), "original": original["statusLine"]}), encoding="utf-8")
    said = []
    assert setup.remove_statusline(said.append) == 2
    assert target.read_bytes() == before
    assert any("installed snapshot" in line for line in said)
