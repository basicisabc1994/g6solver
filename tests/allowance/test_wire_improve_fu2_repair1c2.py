# SPDX-License-Identifier: Apache-2.0
"""Doctor completes recoverable crashes; every refusal preserves crash evidence."""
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
    (target.parent / "keep.bin").write_bytes(b"unrelated config\x00\xff")
    home = Path(os.environ["G6_HOME"])
    (home / "keep.bin").write_bytes(b"unrelated state\x00\xff")
    stage = home / "tmp" / "statusline"
    stage.mkdir(parents=True)
    # A valid-looking foreign stage must survive successful recovery too.
    (stage / (".g6-settings-" + "f" * 32)).write_bytes(b"another transaction")
    if operation == "remove":
        result, output = command("setup", "--statusline")
        assert result == 0 and "now wraps" in output
    _PRE_CRASH["home"] = tree(home)
    child = subprocess.run([sys.executable, "-X", "utf8", "-c", CHILD],
                           env={**os.environ, "CRASH_OPERATION": "--remove-statusline" if operation == "remove"
                                else "--statusline"}, capture_output=True, text=True, timeout=40)
    assert child.returncode == 77, child.stdout + child.stderr
    record, _ = setup._statusline_record(target)
    backup, journal = setup._statusline_files(target)
    entry = json.loads(journal.read_bytes())
    staging = stage / entry["staging"]
    assert staging.is_file(), "real process death must leave the journal's staging"
    assert not list(target.parent.glob(".g6-settings-*"))
    return target, home, record, backup, journal, staging


@pytest.mark.parametrize("operation", ["install", "remove"])
def test_doctor_completes_crash_and_only_retires_own_transaction(operation):
    target, home, record, backup, journal, staging = crash_staging(operation)
    entry = json.loads(journal.read_bytes())
    import base64
    restored = base64.b64decode(entry["before_data"], validate=True)
    before_home, before_config = tree(home), tree(target.parent)
    retired = {path.relative_to(home).as_posix() for path in (record, backup, journal, staging)}
    _, output = command("doctor", "--json")
    check = next(check for check in json.loads(output)["checks"] if check["name"] == "status line")
    assert check["status"] == "ok", check
    assert not journal.exists(), "successful doctor recovery must retire the interrupted transaction"
    assert not record.exists() and not backup.exists() and not staging.exists()
    # LEAD NOTE 2026-12-11 (wimpfu2 outcome map): a dead install whose settings were never replaced
    # ends, after any recovery, at the byte-exact pre-install home (never a mix that keeps its
    # allowance or generation writes). Only this end-state check is restated; every other assert stays.
    if operation == "install":
        assert tree(home) == _PRE_CRASH["home"], "doctor recovery after a dead install must restore the pre-install home"
    else:
        assert tree(home) == {name: data for name, data in before_home.items() if name not in retired}
    assert tree(target.parent) == {**before_config, "settings.json": restored}
    if operation == "install":
        assert tree(target.parent) == before_config
    after = tree(home), tree(target.parent)
    command("doctor", "--json")
    assert (tree(home), tree(target.parent)) == after, "completed recovery must be idempotent"


@pytest.mark.parametrize("operation", ["install", "remove"])
@pytest.mark.parametrize("action", ["doctor", "setup", "remove", "save", "recover"])
def test_refusing_command_preserves_every_byte_after_crash(operation, action):
    target, home, _, _, journal, staging = crash_staging(operation)
    target.write_bytes(b'{"statusLine":{"type":"command","command":"echo saved"},"theme":"saved"}')
    before = tree(home), tree(target.parent)
    if action == "doctor":
        _, output = command("doctor", "--json")
        check = next(check for check in json.loads(output)["checks"] if check["name"] == "status line")
        assert check["status"] == "warn", check
        output = check["detail"]
    elif action == "recover":
        messages = []
        assert not setup.recover_statusline(messages.append)
        output = " ".join(messages)
    else:
        args = {"setup": ("--statusline",), "remove": ("--remove-statusline",), "save": ()}[action]
        result, output = command("setup", *args)
        assert result == 2
    assert "G6_E_STATUSLINE_CHANGED" in output
    assert (tree(home), tree(target.parent)) == before
    assert journal.exists() and staging.exists()
