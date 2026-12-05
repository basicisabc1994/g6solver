# Review 2 of "Codex reach, parts A and B" (4d0fb9b4): setup's registration fallback and its Codex setup record.
# Every test uses a temporary home, a temporary CODEX_HOME and a temporary G6_HOME. No client program is started:
# the one test that starts a program starts a stand-in script written here (Python, never codex or claude).
import argparse
import json
import os
import subprocess
import sys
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
    return home


def args(*flags):
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    return parser.parse_args(list(flags))


def register(monkeypatch, clients=("codex",), *, run=None, program=None):
    import g6.cli
    offers, said = [], []
    monkeypatch.setattr("g6.core.outside.find_program", lambda name: program or f"fixture-{name}")
    if run is not None:
        monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(g6.cli, "main", lambda *a: 0)
    monkeypatch.setattr(setup, "codex_agents", lambda *a: offers.append("agents"))
    monkeypatch.setattr(setup, "codex_hooks", lambda *a, **k: offers.append("hooks"))
    flags = [part for client in clients for part in ("--client", client)]
    code = setup.register_clients(args(*flags), list(clients), said.append, lambda _: "no")
    return code, offers, "\n".join(said)


def ok_run(command, **kw):
    return SimpleNamespace(returncode=0, stdout="", stderr="")


# --- R2-6: the setup record's path refusal is a ValueError, and setup lets it escape ------------------------------

def test_control_the_setup_record_is_written(monkeypatch, tmp_path):
    code, offers, text = register(monkeypatch, run=ok_run)
    assert code == 0 and offers == ["agents", "hooks"]
    assert json.loads((tmp_path / "g6" / "setup" / "codex.json").read_text(encoding="utf-8"))["client"] == "codex"


@pytest.mark.skipif(os.name != "nt", reason="junction (this Windows account cannot create symbolic links)")
def test_finding_r2_6_a_setup_folder_linked_out_of_g6_home_crashes_codex_setup(monkeypatch, tmp_path):
    """state_path() turns every refusal (and every OSError while it resolves) into PathRefused, a ValueError
    (storage.py 116, 54-56). _record_codex_setup catches only OSError (setup.py), so `g6 setup --client codex` ends
    in a traceback before the AGENTS and hook offers, instead of R-DOC 5's one line and going on. Doctor catches
    ValueError for the same path. The repair's own test raises OSError from a patched state_path, which the real one
    never raises."""
    import _winapi
    outside, g6 = tmp_path / "outside", tmp_path / "g6"
    outside.mkdir()
    g6.mkdir()
    _winapi.CreateJunction(str(outside), str(g6 / "setup"))
    try:
        try:
            code, offers, text = register(monkeypatch, run=ok_run)
        except ValueError as exc:
            pytest.fail(f"setup raised {type(exc).__name__}: {exc}")
        assert code == 0 and offers == ["agents", "hooks"] and "could not record this Codex setup" in text
    finally:
        os.rmdir(g6 / "setup")


# --- R2-7: `codex mcp get g6` output that is not in the locale's code page crashes setup ---------------------------

def _stand_in(tmp_path, output: bytes) -> str:
    """A stand-in client program: `mcp add` exits 1, `mcp get` writes `output` and exits 0."""
    folder = tmp_path / "stand-in"
    folder.mkdir()
    script = folder / "client.py"
    script.write_text("import sys\n"
                      "a = sys.argv[1:3]\n"
                      "if a == ['mcp', 'add']:\n    sys.stderr.write('exists\\n'); sys.exit(1)\n"
                      f"if a == ['mcp', 'get']:\n    sys.stdout.buffer.write({output!r}); sys.exit(0)\n"
                      "sys.exit(3)\n", encoding="utf-8")
    program = folder / "codex.cmd"
    program.write_text(f'@echo off\r\n"{sys.executable}" -I "{script}" %*\r\nexit /b %ERRORLEVEL%\r\n', encoding="ascii")
    return str(program)


@pytest.mark.skipif(os.name != "nt", reason="a cp1252 locale code page")
def test_control_an_existing_entry_with_ascii_output_goes_on(monkeypatch, tmp_path):
    program = _stand_in(tmp_path, b"g6\n  command: C:\\Python\\python.exe\n")
    code, offers, text = register(monkeypatch, program=program)
    assert code == 0 and "already registered" in text and offers == ["agents", "hooks"], text


@pytest.mark.skipif(os.name != "nt", reason="a cp1252 locale code page")
def test_finding_r2_7_an_existing_entry_whose_command_path_has_a_letter_outside_cp1252_prints_a_traceback(
        monkeypatch, tmp_path):
    """`codex mcp get g6` prints the entry, whose command is this computer's Python under the person's profile. The new
    call decodes it with text=True, the locale code page (cp1252 here); a profile name holding 'Ł' (UTF-8 C5 81)
    cannot be decoded. On Windows the decode runs in subprocess's reader thread: setup goes on, but a Python
    traceback ('Exception in thread ... UnicodeDecodeError') is printed to the person's terminal. On Linux/macOS the
    decode runs in communicate() itself and the UnicodeDecodeError (a ValueError, neither OSError nor TimeoutExpired)
    escapes setup (inference). Only the exit code is used, so the output need not be decoded at all."""
    import locale
    import threading
    assert locale.getpreferredencoding(False).lower() in ("cp1252", "mbcs") or pytest.skip("not cp1252")
    program = _stand_in(tmp_path, "g6\n  command: C:\\Users\\\u0141ukasz\\python.exe\n".encode("utf-8"))
    escaped = []
    monkeypatch.setattr(threading, "excepthook", lambda hook: escaped.append(hook.exc_type.__name__))
    code, offers, text = register(monkeypatch, program=program)
    assert code == 0 and offers == ["agents", "hooks"]
    assert escaped == [], f"unhandled exception in setup's subprocess reader thread: {escaped}"


# --- R2-9: the README's new Limit says a later plain setup allows review again and says so ------------------------

README = Path(__file__).parents[2] / "plugins" / "g6" / "README.md"


def _later_plain_setup(monkeypatch, add_code):
    """A plain `g6 setup --client codex` after an earlier `--refuse-patch-review` registration. `add_code` is what
    `codex mcp add` answers: 0 (it replaced the entry) or 1 (the entry exists; R-S2's premise), `mcp get` finds it."""
    commands = []

    def run(command, **kw):
        commands.append(command)
        return SimpleNamespace(returncode=add_code if command[1:3] == ["mcp", "add"] else 0, stdout="", stderr="")
    monkeypatch.setattr("g6.core.confine.backend", lambda *a, **k: ("fixture", ""))
    code, offers, text = register(monkeypatch, run=run)
    return code, text


def test_control_a_later_plain_setup_that_registers_says_review_is_allowed(monkeypatch):
    code, text = _later_plain_setup(monkeypatch, 0)
    assert code == 0 and setup.REVIEW_ALLOWED in text


def test_finding_r2_9_the_readme_limit_is_true_when_the_entry_already_exists(monkeypatch):
    """README (repair 1, R-LIM): '`--refuse-patch-review` is not remembered: a later plain setup allows the review
    again and says so.' (and line 32-33: 'An earlier registration keeps its allowances until you run setup again.')
    Under R-S2, when Codex refuses `mcp add` because g6 is registered, setup leaves the entry 'with the allowances it
    was registered with' (EXISTING) and says no allowance line: the earlier refusal stays and nothing says so."""
    # LEAD NOTE 2026-12-01 (ruling R2-9): the behaviour stays and the README now says so: an entry Codex already holds
    # keeps its allowances until it is removed, and setup says no allowance line for it.
    readme = " ".join(README.read_text(encoding="utf-8").split())
    claim = ("a later plain setup allows the review again and says so when setup registers G6 anew; an entry Codex "
             "already holds keeps its allowances until you remove it.")
    assert claim in readme
    code, text = _later_plain_setup(monkeypatch, 1)
    assert code == 0 and "already registered" in text
    assert setup.REVIEW_ALLOWED not in text, "README: '" + claim + "'; setup said:\n" + text


# --- R2-8: the hook offer still depends on the registration in two paths ------------------------------------------

def test_control_a_refused_add_and_failed_get_still_offers_the_hooks(monkeypatch):
    def run(command, **kw):
        return SimpleNamespace(returncode=1, stdout="", stderr="")
    code, offers, text = register(monkeypatch, run=run)
    assert code == 2 and offers == ["agents", "hooks"]


def test_finding_r2_8a_an_add_that_times_out_skips_the_hook_offer(monkeypatch):
    """The lead's D-1 adoption: 'The hook offer never depends on the registration.' A `codex mcp add` that times out
    (or cannot start) returns 2 at setup.py 459-461 before any offer."""
    def run(command, **kw):
        raise subprocess.TimeoutExpired(command, 30)
    code, offers, text = register(monkeypatch, run=run)
    assert code == 2 and offers == ["agents", "hooks"], text


def test_finding_r2_8b_a_refused_claude_registration_skips_codexs_hook_offer(monkeypatch):
    """`g6 setup --client claude --client codex`: a refused Claude registration returns 2 (setup.py 475-476) before
    Codex is reached, so no Codex hook offer is made."""
    def run(command, **kw):
        return SimpleNamespace(returncode=1 if "--scope" in command else 0, stdout="", stderr="")
    code, offers, text = register(monkeypatch, ("claude", "codex"), run=run)
    assert code == 2 and "hooks" in offers, text
