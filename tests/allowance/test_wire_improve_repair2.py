# SPDX-License-Identifier: Apache-2.0
"""Suite-wide host settings isolation, including setup's status-line opt-in."""
import argparse
import json
import os
from pathlib import Path

from g6.cli import setup


def test_autouse_host_config_directories_are_empty_and_inside_pytest_temp(tmp_path_factory):
    temp_root = tmp_path_factory.getbasetemp()
    home = Path.home()
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        folder = Path(os.environ[name])
        # Check containment before touching an inherited path on disk.
        assert folder.is_absolute()
        assert folder.is_relative_to(temp_root), name
        # LEAD NOTE 2026-12-09 (builder test fix): pytest's temp root may itself sit under ~/.claude; what must
        # never happen is the folder being the real ~/.claude or ~/.codex, or any parent of them.
        for real in (home / ".claude", home / ".codex"):
            assert not real.is_relative_to(folder), (name, real)
        assert folder.is_dir()
        assert list(folder.iterdir()) == []


def test_statusline_yes_writes_settings_only_in_autouse_claude_config(
    tmp_path, tmp_path_factory, monkeypatch,
):
    # LEAD NOTE 2026-12-09 (builder test fix): the real ~/.claude/settings.json is untouched (mtime and bytes).
    real_settings = Path.home() / ".claude" / "settings.json"

    def snapshot():
        return (real_settings.stat().st_mtime_ns, real_settings.read_bytes()) if real_settings.exists() else None

    real_before = snapshot()
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: fake_home)
    config_dir = Path(os.environ["CLAUDE_CONFIG_DIR"])
    # Do not seed settings or run setup unless the autouse fixture isolated it.
    assert config_dir.is_absolute()
    assert config_dir.is_relative_to(tmp_path_factory.getbasetemp())
    assert not config_dir.is_relative_to(fake_home)
    g6_home = tmp_path / "g6-home"
    monkeypatch.setenv("G6_HOME", str(g6_home))
    target = config_dir / "settings.json"
    original = {"statusLine": {"type": "command", "command": "echo original"}, "theme": "dark"}
    target.write_text(json.dumps(original), encoding="utf-8")

    written = []
    write_json = setup._write_json

    def guarded_write(path, value):
        path = Path(path)
        assert path.is_relative_to(config_dir) or path.is_relative_to(g6_home)
        write_json(path, value)
        written.append(path)

    monkeypatch.setattr(setup, "_write_json", guarded_write)
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    setup.statusline(parser.parse_args([]), ask=lambda _: "y", say=lambda _: None)

    settings_written = [path for path in written if path.is_relative_to(config_dir)]
    assert settings_written == [target]
    assert settings_written[0].is_relative_to(config_dir)
    installed = json.loads(settings_written[0].read_text(encoding="utf-8"))
    assert "g6._allowance.statusline" in installed["statusLine"]["command"]
    assert installed["theme"] == "dark"
    assert list(fake_home.iterdir()) == []
    assert snapshot() == real_before
