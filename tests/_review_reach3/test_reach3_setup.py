# Review 3 of "Codex reach, parts A and B" (973346f5): setup when a client's program is missing, mixed with others.
# Every test uses a temporary home, a temporary CODEX_HOME and a temporary G6_HOME. No program is started: subprocess.run
# is replaced, and find_program answers from a table.
import argparse
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.cli import setup


@pytest.fixture(autouse=True)
def homes(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".codex").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    monkeypatch.setattr("g6.core.confine.backend", lambda *a, **k: ("fixture", ""))
    return home


def register(monkeypatch, clients, present, *, add=0):
    """`present`: the clients whose program is found. `add`: the exit code of every `mcp add`."""
    import g6.cli
    offers, said, commands = [], [], []
    monkeypatch.setattr("g6.core.outside.find_program", lambda name: f"fixture-{name}" if name in present else None)

    def run(command, **kw):
        commands.append(command)
        return SimpleNamespace(returncode=add if command[1:3] == ["mcp", "add"] else 1, stdout="", stderr="")
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(g6.cli, "main", lambda *a: 0)
    monkeypatch.setattr(setup, "codex_agents", lambda *a: offers.append("agents"))
    monkeypatch.setattr(setup, "codex_hooks", lambda *a, **k: offers.append("hooks"))
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    args = parser.parse_args([part for client in clients for part in ("--client", client)])
    code = setup.register_clients(args, list(clients), said.append, lambda _: "no")
    return code, offers, "\n".join(said), commands


def _record(tmp_path):
    return (tmp_path / "g6" / "setup" / "codex.json").exists()


def test_control_both_present_register_and_exit_zero(monkeypatch, tmp_path):
    code, offers, text, _ = register(monkeypatch, ["claude", "codex"], {"claude", "codex"})
    assert code == 0 and offers == ["agents", "hooks"] and setup.REVIEW_ALLOWED in text and _record(tmp_path)


def test_control_claude_missing_codex_registers(monkeypatch, tmp_path):
    code, offers, text, commands = register(monkeypatch, ["claude", "codex"], {"codex"})
    assert code == 2, text
    assert "claude is not on PATH; install its CLI, then run g6 setup --client claude." in text
    assert "Registered G6 for codex" in text and "Registered G6 for claude" not in text
    assert setup.REVIEW_ALLOWED in text and setup.FIRST_REVIEW in text
    assert offers == ["agents", "hooks"] and _record(tmp_path)
    assert [c[0] for c in commands] == ["fixture-codex"]


def test_control_claude_registers_codex_missing_still_offers_codex(monkeypatch, tmp_path):
    code, offers, text, commands = register(monkeypatch, ["claude", "codex"], {"claude"})
    assert code == 2, text
    assert "codex is not on PATH; install its CLI, then run g6 setup --client codex." in text
    assert "Registered G6 for claude" in text and "Registered G6 for codex" not in text
    assert setup.REVIEW_ALLOWED in text
    assert offers == ["agents", "hooks"] and not _record(tmp_path)


def test_control_both_missing_offers_codex_says_no_allowance_and_exits_two(monkeypatch, tmp_path):
    code, offers, text, commands = register(monkeypatch, ["claude", "codex"], set())
    assert code == 2 and commands == []
    assert setup.REVIEW_ALLOWED not in text and "Registered G6" not in text
    assert offers == ["agents", "hooks"] and not _record(tmp_path)


def test_control_claude_alone_missing_exits_two_without_codex_offers(monkeypatch, tmp_path):
    code, offers, text, commands = register(monkeypatch, ["claude"], set())
    assert code == 2 and offers == [] and commands == [] and setup.REVIEW_ALLOWED not in text


def test_control_codex_alone_missing_offers_and_exits_two(monkeypatch, tmp_path):
    code, offers, text, commands = register(monkeypatch, ["codex"], set())
    assert code == 2 and offers == ["agents", "hooks"] and commands == [] and not _record(tmp_path)


def test_control_a_refused_claude_makes_no_codex_offer_for_claude_alone(monkeypatch):
    code, offers, text, _ = register(monkeypatch, ["claude"], {"claude"}, add=1)
    assert code == 2 and offers == [] and "claude refused registration" in text


def test_control_missing_codex_then_present_claude_order(monkeypatch, tmp_path):
    code, offers, text, _ = register(monkeypatch, ["codex", "claude"], {"claude"})
    assert code == 2 and offers == ["agents", "hooks"] and "Registered G6 for claude" in text
    assert text.index("codex is not on PATH") < text.index("Registered G6 for claude")
