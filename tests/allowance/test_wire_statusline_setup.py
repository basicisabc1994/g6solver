# SPDX-License-Identifier: Apache-2.0
"""0.5.0 wiring (owner direction 2026-12-09, a CLI-freeze exception for this one item): ``g6 setup`` installs G6's
status-line observer around the person's existing Claude Code status line, only when they opt in (``--statusline``, or
yes at setup's question), keeps the original for ``--remove-statusline``, and says how in its closing lines. Every test
uses a temporary home and G6 state folder; no client program is started."""
import json
from pathlib import Path

import pytest

from g6.cli import main, setup

ORIGINAL = {"statusLine": {"type": "command", "command": "echo hi", "padding": 0}, "theme": "dark"}


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(setup, "STEPS", ())      # the isolation question is not under test here
    return tmp_path


def _settings(home, config=ORIGINAL):
    path = home / ".claude" / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return path


def _run(*argv, answer=None):
    import argparse
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    said, asked = [], []

    def ask(question):
        asked.append(question)
        return answer
    code = setup.main(parser.parse_args(list(argv)), ask=ask if answer is not None else input, say=said.append)
    return code, "\n".join(said), asked


def test_the_opt_in_flag_installs_the_observer_and_remove_restores_the_original(home):
    path = _settings(home)
    code, said, _ = _run("--statusline")
    assert code == 0
    installed = json.loads(path.read_text(encoding="utf-8"))
    assert "g6._allowance.statusline" in installed["statusLine"]["command"]
    assert installed["statusLine"]["padding"] == 0 and installed["theme"] == "dark"
    assert "--remove-statusline" in said
    allowances = json.loads((home / "state" / "allowances" / "settings.json").read_text(encoding="utf-8"))
    assert allowances["profiles"]["claude"] == "claude"
    code, said, _ = _run("--remove-statusline")
    assert code == 0 and json.loads(path.read_text(encoding="utf-8")) == ORIGINAL


def test_without_the_flag_nothing_is_installed_and_the_closing_lines_name_the_opt_in(home):
    path = _settings(home)
    before = path.read_bytes()
    assert main(["setup"]) == 0                      # no terminal: setup's own question is not asked
    assert path.read_bytes() == before
    assert "--statusline" in setup.STATUSLINE_CLOSING


def test_setup_asks_in_its_prompt_style_and_only_a_yes_installs(home):
    path = _settings(home)
    code, said, asked = _run(answer="n")
    assert code == 0 and json.loads(path.read_text(encoding="utf-8")) == ORIGINAL
    assert asked == [setup.STATUSLINE_PROMPT] and setup.STATUSLINE_PROMPT.endswith("[y/N] ")
    code, said, asked = _run(answer="yes")
    assert code == 0 and "g6._allowance.statusline" in json.loads(path.read_text(encoding="utf-8"))["statusLine"]["command"]
    code, said, asked = _run(answer="yes")           # already installed: nothing asked, nothing wrapped twice
    assert asked == [] and "already" in said


def test_with_no_status_line_to_wrap_the_opt_in_changes_nothing_and_says_why(home):
    code, said, asked = _run("--statusline")
    assert code == 0 and asked == [] and "statusLine" in said
    assert not (home / ".claude" / "settings.json").exists()
