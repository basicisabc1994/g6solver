# Review 1 of "Codex reach, parts A and B" (6e859a43): setup's review default and where the hook offer is reached.
# Every test uses a temporary home, a temporary CODEX_HOME and a temporary G6_HOME; no client program is started.
# Names: test_finding_* fail on this commit for the stated reason; test_control_* pass and guard the fixture.
import argparse
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.cli import setup
from g6.core.door import allowed_sensitive, is_allowed


@pytest.fixture(autouse=True)
def homes(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".codex").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    monkeypatch.delenv("G6_MCP_SENSITIVE", raising=False)
    return home


class Machine:
    """The clients' programs stood in for: what setup would have run, and what it said."""

    def __init__(self, monkeypatch, *, returncode=0, steps=()):
        import g6.cli
        self.commands, self.said, self.offers = [], [], []
        monkeypatch.setattr("g6.core.outside.find_program", lambda name: f"C:/tools/{name}.exe")
        monkeypatch.setattr("subprocess.run", lambda command, **kw: self.commands.append(command) or SimpleNamespace(
            returncode=returncode, stdout="", stderr=""))
        monkeypatch.setattr(g6.cli, "main", lambda *a: 0)                 # the skill install: not under review here
        monkeypatch.setattr(setup, "codex_agents", lambda *a: None)
        real = setup.codex_hooks
        monkeypatch.setattr(setup, "codex_hooks", lambda ask, say, **kw: self.offers.append(kw) or real(ask, say, **kw))
        if steps is not None:
            monkeypatch.setattr(setup, "STEPS", steps)

    def setup(self, *flags, answer="no"):
        parser = argparse.ArgumentParser()
        setup.add_arguments(parser)
        self.said.clear()
        return setup.main(parser.parse_args(list(flags)), ask=lambda _: answer, say=self.said.append)

    def sensitive(self, index=-1):
        return next((part.split("=", 1)[1] for part in self.commands[index] if part.startswith("G6_MCP_SENSITIVE=")), "")

    @property
    def text(self):
        return "\n".join(self.said)


# --- the review default (controls: all pass) --------------------------------------------------------------------------

@pytest.mark.parametrize("client", ["codex", "claude"])
def test_control_a_plain_setup_allows_the_one_review_operation_and_says_so(client, monkeypatch):
    machine = Machine(monkeypatch)
    assert machine.setup("--client", client) == 0
    assert machine.sensitive() == "patch_review.review"
    allowed = allowed_sensitive(machine.sensitive())
    assert is_allowed("patch_review", "review", allowed) and not is_allowed("patch_review", "anything_else", allowed)
    assert not is_allowed("adapt_healing", "heal", allowed)
    assert setup.REVIEW_ALLOWED in machine.said and "--refuse-patch-review" in setup.REVIEW_ALLOWED
    assert "confined" in setup.REVIEW_ALLOWED and "repository's tests" in setup.REVIEW_ALLOWED


@pytest.mark.parametrize("client", ["codex", "claude"])
def test_control_the_declining_flag_is_honoured_for_both_clients(client, monkeypatch):
    machine = Machine(monkeypatch)
    assert machine.setup("--client", client, "--refuse-patch-review") == 0
    assert not any(part.startswith("G6_MCP_SENSITIVE=") for part in machine.commands[-1])
    assert setup.REVIEW_ALLOWED not in machine.said and setup.FIRST_REVIEW not in machine.said
    assert "g6_review_patch will refuse" in machine.text


@pytest.mark.parametrize("flags,expected", [
    (("--allow", "adapt_healing"), "adapt_healing,patch_review.review"),
    (("--allow", "patch_review.review"), "patch_review.review"),
    (("--allow", "patch_review"), "patch_review"),
    (("--allow", "adapt_healing", "--refuse-patch-review"), "adapt_healing"),
    (("--allow", "patch_review.review", "--refuse-patch-review"), "patch_review.review"),   # the README's 'still apply'
])
def test_control_explicit_allow_choices_combine_with_the_default_as_the_readme_says(flags, expected, monkeypatch):
    machine = Machine(monkeypatch)
    assert machine.setup("--client", "codex", "--client", "claude", *flags) == 0
    assert [machine.sensitive(0), machine.sensitive(1)] == [expected, expected]


def test_control_a_later_plain_setup_after_a_decline_allows_the_review_and_prints_that_it_did(monkeypatch):
    """The decline is not recorded anywhere: each setup run decides from its own flags. Not silent: it says so."""
    machine = Machine(monkeypatch)
    machine.setup("--client", "codex", "--refuse-patch-review")
    assert machine.sensitive() == ""
    machine.setup("--client", "codex")
    assert machine.sensitive() == "patch_review.review" and setup.REVIEW_ALLOWED in machine.said


def test_control_setup_starts_nothing_but_the_registration(monkeypatch):
    machine = Machine(monkeypatch)
    machine.setup("--client", "codex", "--client", "claude")
    assert [command[1:4] for command in machine.commands] == [["mcp", "add", "g6"], ["mcp", "add", "g6"]]
    assert not any("bypass" in part or "trust" in part for command in machine.commands for part in command)


def test_control_the_hook_offer_is_made_for_codex_only_and_writes_only_on_yes(monkeypatch, homes):
    machine = Machine(monkeypatch)
    machine.setup("--client", "claude")
    assert machine.offers == []
    machine.setup("--client", "codex", answer="no")
    assert machine.offers == [{}] and not (homes / ".codex" / "hooks.json").exists()
    machine.setup("--client", "codex", answer="yes")
    assert (homes / ".codex" / "hooks.json").is_file() and "/hooks" in machine.text


# --- S1: the default on a computer where the review cannot run ------------------------------------------------------

def _boundary(monkeypatch, name, why):
    from g6.core import confine
    monkeypatch.setattr(confine, "backend", lambda python=None, **kw: (name, why))


def test_control_with_a_boundary_setup_says_the_review_is_allowed(monkeypatch):
    _boundary(monkeypatch, "appcontainer", "")
    machine = Machine(monkeypatch, steps=None)
    assert machine.setup("--client", "codex") == 0
    assert setup.REVIEW_ALLOWED in machine.said and "nothing to choose" in machine.text


def test_finding_s1_where_no_boundary_is_ready_setup_allows_the_review_and_never_says_it_will_refuse_here(monkeypatch):
    """Patch review needs an operating-system boundary; without one every review call is refused
    (G6_E_ISOLATION_UNAVAILABLE), whatever the person allowed. On such a computer (every macOS machine) a plain
    setup still ends: 'G6 allowed patch_review.review ... It runs the repository's tests, confined.' and the first
    review's instructions. Nothing after that line tells the person the review cannot run on this computer."""
    _boundary(monkeypatch, None, "no backend can confine a run on this computer (a test)")
    machine = Machine(monkeypatch, steps=None)
    assert machine.setup("--client", "codex", "--refuse-unconfined") == 0
    assert machine.sensitive() == "patch_review.review" and setup.REVIEW_ALLOWED in machine.said     # control
    closing = "\n".join(machine.said[machine.said.index(setup.REVIEW_ALLOWED):])
    assert any(word in closing for word in ("boundary", "G6_E_ISOLATION_UNAVAILABLE", "will refuse", "cannot run")), closing


# --- S2: the hook offer is behind the registration ----------------------------------------------------------------

def test_finding_s2_an_existing_registration_never_reaches_the_hook_offer(monkeypatch, homes):
    """Everyone who registered G6 with Codex before this change: `codex mcp add g6` refuses the existing entry, setup
    stops there (exit 2), and the hook offer is never made. --remove-codex-hooks has no installing counterpart, so
    the only route to the hooks is to remove the registration and make it again."""
    # LEAD NOTE 2026-12-01 (S2, D-1): `codex mcp add` refuses, `codex mcp get g6` finds the entry: setup says it is
    # already registered, exits 0 and still makes the hook offer.
    machine = Machine(monkeypatch)
    monkeypatch.setattr("subprocess.run", lambda command, **kw: machine.commands.append(command) or SimpleNamespace(
        returncode=1 if command[1:3] == ["mcp", "add"] else 0, stdout="", stderr=""))
    code = machine.setup("--client", "codex", answer="yes")
    assert code == 0 and "refused registration" not in machine.text and "already registered" in machine.text
    assert [c[1:4] for c in machine.commands] == [["mcp", "add", "g6"], ["mcp", "get", "g6"]]
    assert machine.offers, "setup stopped before offering the Codex hooks: " + machine.said[-1]
