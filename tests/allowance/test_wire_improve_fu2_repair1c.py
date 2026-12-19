# SPDX-License-Identifier: Apache-2.0
"""Crash staging is evidence until successful recovery or removal retires it."""
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
import subprocess
import sys

import pytest

from g6 import cli
from g6.cli import doctor, setup


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch, isolated_claude_config_dir, isolated_codex_home, no_real_host_program):
    for name, child in (("HOME", "user"), ("USERPROFILE", "user"), ("G6_HOME", "state"),
                        ("CLAUDE_CONFIG_DIR", "config"), ("CODEX_HOME", "client")):
        folder = tmp_path / child
        folder.mkdir(exist_ok=True)
        monkeypatch.setenv(name, str(folder))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "user")
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, "C:" + r"\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setenv("FASTMCP_CHECK_FOR_UPDATES", "off")
    monkeypatch.setenv("FASTMCP_ENV_FILE", os.devnull)
    monkeypatch.setattr(setup, "STEPS", ())
    monkeypatch.setattr(doctor, "_isolation", lambda: doctor.Check("isolation", "ok", "fixture"))
    monkeypatch.setattr(doctor, "_confined_git", lambda: None)


# LEAD NOTE 2026-12-11 (wimpfu2 outcome map): the home as it was just before the real crash.
_PRE_CRASH = {}

CHILD = r'''
import os
from pathlib import Path
from g6 import cli
from g6.cli import setup
setup.STEPS = ()
target = setup._claude_settings()
replace = os.replace
def crash(source, destination):
    if Path(destination) == target:
        os._exit(77)
    return replace(source, destination)
os.replace = crash
cli.main(['setup', os.environ['CRASH_OPERATION']])
'''


def command(*args):
    output = io.StringIO()
    with redirect_stdout(output):
        result = cli.main(list(args))
    return result, output.getvalue()


def tree(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


def crash_staging(operation):
    target = setup._claude_settings()
    original = b'{"statusLine":{"type":"command","command":"echo original"},"theme":"dark"}'
    target.write_bytes(original)
    home = Path(os.environ["G6_HOME"])
    (home / "keep.bin").write_bytes(b"unrelated state\x00\xff")
    stage = home / "tmp" / "statusline"
    stage.mkdir(parents=True)
    (stage / "keep.bin").write_bytes(b"unrelated temporary state")
    if operation == "remove":
        result, output = command("setup", "--statusline")
        assert result == 0 and "now wraps" in output
    _PRE_CRASH["home"] = tree(home)
    child = subprocess.run([sys.executable, "-X", "utf8", "-c", CHILD],
                           env={**os.environ, "CRASH_OPERATION": "--remove-statusline" if operation == "remove"
                                else "--statusline"}, capture_output=True, text=True, timeout=40)
    assert child.returncode == 77, child.stdout + child.stderr
    assert list(stage.glob(".g6-settings-*")), "real crash must leave staging"
    assert not list(target.parent.glob(".g6-settings-*"))
    return target, original, home


# LEAD NOTE 2026-12-10 (wimp A fu2 repair 1, correction 2): the [False-install] and
# [False-remove] cases are RETIRED. They asserted that plain doctor never writes after a
# crash. The lead corrected its ruling from the code: plain doctor runs G6's own locked
# status-line recovery and may write when that recovery SUCCEEDS; any refusing recovery
# or command changes nothing. Outcome mapping (retired case -> node now carrying it):
#
# | retired case                 | outcome it protected               | carried by                                                       |
# |------------------------------|------------------------------------|------------------------------------------------------------------|
# | [False-install]              | doctor after a crash changes no    | test_wire_improve_fu2_repair1c2.py::                             |
# | [False-remove]               | byte it does not own               | test_doctor_completes_crash_and_only_retires_own_transaction[*]  |
# |                              |                                    | (only the interrupted transaction is retired; settings and every |
# |                              |                                    | unrelated G6_HOME byte stay)                                     |
# | (kept) [True-install|remove] | a REFUSING doctor deletes nothing, | this node, plus test_refusing_command_preserves_every_byte_      |
# |                              | crash staging included             | after_crash[*-doctor] in test_wire_improve_fu2_repair1c2.py      |
#
# Revert proof (ops outside, real revisions): at 1595fcdb (doctor read-only) the two
# carrying [install|remove] nodes fail (2 failed, 10 passed); at f5df40b7 (a refusal
# deleted crash staging) the kept [True-*] cases fail.
@pytest.mark.parametrize("operation", ["install", "remove"])
@pytest.mark.parametrize("edited", [True])
def test_doctor_after_crash_preserves_every_home_byte(operation, edited):
    target, _, home = crash_staging(operation)
    if edited:
        target.write_bytes(b'{"statusLine":{"type":"command","command":"echo saved"},"theme":"saved"}')
    before = tree(home), tree(target.parent)
    _, output = command("doctor", "--json")
    check = next(check for check in json.loads(output)["checks"] if check["name"] == "status line")
    assert check["status"] == ("warn" if edited else "ok")
    if edited:
        assert "G6_E_STATUSLINE_CHANGED" in check["detail"]
    assert (tree(home), tree(target.parent)) == before


@pytest.mark.parametrize("operation", ["install", "remove"])
@pytest.mark.parametrize("action", ["setup", "remove", "save", "recover"])
def test_refusal_after_crash_deletes_nothing(operation, action):
    target, _, home = crash_staging(operation)
    target.write_bytes(b'{"statusLine":{"type":"command","command":"echo saved"},"theme":"saved"}')
    before = tree(home), tree(target.parent)
    if action == "recover":
        messages = []
        assert not setup.recover_statusline(messages.append)
        output = " ".join(messages)
    else:
        args = {"setup": ("--statusline",), "remove": ("--remove-statusline",), "save": ()}[action]
        result, output = command("setup", *args)
        assert result == 2
    assert "G6_E_STATUSLINE_CHANGED" in output
    assert (tree(home), tree(target.parent)) == before


@pytest.mark.parametrize("operation", ["install", "remove"])
@pytest.mark.parametrize("action", ["recover", "remove"])
def test_success_after_crash_only_retires_own_transaction(operation, action):
    target, original, home = crash_staging(operation)
    record, _ = setup._statusline_record(target)
    backup, journal = setup._statusline_files(target)
    before = tree(home)
    retired = {path.relative_to(home).as_posix() for path in (record, backup, journal)}
    retired.update(path.relative_to(home).as_posix()
                   for path in (home / "tmp" / "statusline").glob(".g6-settings-*"))
    messages = []
    if action == "recover":
        assert setup.recover_statusline(messages.append), messages
    else:
        assert setup.remove_statusline(messages.append) == 0, messages
    # LEAD NOTE 2026-12-11 (wimpfu2 outcome map): a dead install whose settings were never replaced
    # ends, after any recovery, at the byte-exact pre-install home (never a mix that keeps its
    # allowance or generation writes). Only this end-state check is restated; every other assert stays.
    if operation == "install":
        assert tree(home) == _PRE_CRASH["home"], "recovery after a dead install must restore the pre-install home"
    else:
        assert tree(home) == {name: data for name, data in before.items() if name not in retired}
    assert json.loads(target.read_bytes()) == json.loads(original)
    assert list(tree(target.parent)) == ["settings.json"]
    if operation == "install":
        assert target.read_bytes() == original
    assert not list((home / "tmp" / "statusline").glob(".g6-settings-*"))


# LEAD NOTE 2026-12-11 (wimpfu2 outcome map): the roll-forward branch. When a dead install had already
# replaced settings.json, recovery completes it: one whole, consistent installed state, never a mix.
CHILD_AFTER_SETTINGS = r'''
import os
from pathlib import Path
from g6 import cli
from g6.cli import setup
setup.STEPS = ()
target = setup._claude_settings()
replace = os.replace
def crash(source, destination):
    result = replace(source, destination)
    if Path(destination) == target:
        os._exit(77)
    return result
os.replace = crash
cli.main(['setup', '--statusline'])
'''


@pytest.mark.parametrize("action", ["recover", "doctor"])
def test_crash_after_settings_replace_rolls_forward_to_a_complete_install(action):
    target = setup._claude_settings()
    original = b'{"statusLine":{"type":"command","command":"echo original"},"theme":"dark"}'
    target.write_bytes(original)
    home = Path(os.environ["G6_HOME"])
    (home / "keep.bin").write_bytes(b"unrelated state\x00\xff")
    child = subprocess.run([sys.executable, "-X", "utf8", "-c", CHILD_AFTER_SETTINGS],
                           env=dict(os.environ), capture_output=True, text=True, timeout=40)
    assert child.returncode == 77, child.stdout + child.stderr
    installed = target.read_bytes()
    assert json.loads(installed)["statusLine"] != json.loads(original)["statusLine"], "settings were replaced"
    record, _ = setup._statusline_record(target)
    _, journal = setup._statusline_files(target)
    assert journal.exists(), "real process death must leave the install journal"
    if action == "recover":
        messages = []
        assert setup.recover_statusline(messages.append), messages
    else:
        _, output = command("doctor", "--json")
        check = next(check for check in json.loads(output)["checks"] if check["name"] == "status line")
        assert check["status"] == "ok", check
    # One whole completed install, the same as an uninterrupted one: the installed settings stay, the
    # receipt records them, the install's allowance and generation writes are kept, no staging remains.
    assert target.read_bytes() == installed
    assert record.exists()
    assert json.loads(record.read_bytes())["installed"] == json.loads(installed)["statusLine"]
    assert (home / "allowances" / "settings.json").is_file()
    assert record.with_suffix(".generation").is_file()
    assert (home / "keep.bin").read_bytes() == b"unrelated state\x00\xff"
    assert not list((home / "tmp" / "statusline").glob(".g6-settings-*"))
    state = json.loads(journal.read_bytes())["state"] if journal.exists() else None
    rolled = tree(home)
    result, output = command("setup", "--statusline")
    assert result == 0 and "already installed" in output, output
    assert tree(home) == rolled and target.read_bytes() == installed, "a completed install stays as it is"
    assert setup.remove_statusline([].append) == 0
    assert json.loads(target.read_bytes()) == json.loads(original)
    result, output = command("setup", "--statusline")
    assert result == 0 and "now wraps" in output, output
    assert set(tree(home)) == set(rolled), "the completed install has exactly an uninterrupted install's files"
    assert (json.loads(journal.read_bytes())["state"] if journal.exists() else None) == state
    assert json.loads(target.read_bytes()) == json.loads(installed)
