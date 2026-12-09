# SPDX-License-Identifier: Apache-2.0
"""Installer recovery through setup/doctor, with real process-death cuts.

Breaks caught: unrecorded staging, unjournalled migration/removal, stale writers,
and removal that owns anything beyond its evidenced installed statusLine.
"""
import argparse
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from g6 import cli
from g6.cli import doctor, setup


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch, isolated_claude_config_dir, isolated_codex_home, no_real_host_program):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setenv("FASTMCP_CHECK_FOR_UPDATES", "off")
    monkeypatch.setenv("FASTMCP_ENV_FILE", os.devnull)
    monkeypatch.setattr(setup, "STEPS", ())
    monkeypatch.setattr(doctor, "_isolation", lambda: doctor.Check("isolation", "ok", "fixture"))
    monkeypatch.setattr(doctor, "_confined_git", lambda: None)


def settings():
    target = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "settings.json"
    original = {"statusLine": {"type": "command", "command": "echo original", "padding": 0}, "theme": "dark"}
    target.write_bytes(json.dumps(original).encode())
    return target, original


def install():
    output = io.StringIO()
    with redirect_stdout(output):
        cli.main(["setup", "--statusline"])
    return output.getvalue()


def setup_args():
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    return parser.parse_args([])


def remove():
    return cli.main(["setup", "--remove-statusline"])


def legacy(target, original, *, known=True):
    from g6._allowance.statusline import preview
    wrapped = preview(original, python=sys.executable, profile="claude", shell="sh", invocation_shell="sh")
    target.write_bytes(wrapped["settings_line"].encode())
    saved = {"settings": str(target), "original": original["statusLine"]}
    if known:
        saved["installed"] = json.loads(wrapped["settings_line"])["statusLine"]
    path = Path(os.environ["G6_HOME"]) / "setup" / "statusline.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(saved).encode())
    return path


CHILD = r'''
import json, os
from pathlib import Path
from g6 import cli
from g6.cli import setup
setup.STEPS = ()
target = Path(os.environ['CLAUDE_CONFIG_DIR']) / 'settings.json'
cut, edge, operation = os.environ['G6_TEST_CUT'].split(':')
record, _ = setup._statusline_record(target)
backup, journal = setup._statusline_files(target)
ordinary_replace, ordinary_unlink, ordinary_open = os.replace, Path.unlink, os.open
def die(selected, when):
    if selected and edge == when:
        os._exit(77)
def replace(source, destination):
    path = Path(destination)
    selected = (path == target and cut == 'settings') or (path == record and cut == 'record')
    selected |= path == backup and cut == 'backup'
    selected |= path == record.with_suffix('.generation') and cut == 'generation'
    selected |= path == Path(os.environ['G6_HOME']) / 'allowances/settings.json' and cut == 'allowance_file'
    if path == journal:
        selected |= json.loads(Path(source).read_bytes()).get('state') == cut
    if operation == 'rollback' and path == record:
        raise OSError('receipt failure requires rollback')
    die(selected, 'before')
    result = ordinary_replace(source, destination)
    die(selected, 'after')
    return result
def unlink(path, *args, **kwargs):
    selected = (cut == 'legacy_delete' and path.name == 'statusline.json')
    selected |= cut == 'journal_delete' and path == journal
    selected |= cut == 'record_delete' and path == record
    selected |= cut == 'backup_delete' and path == backup
    die(selected, 'before')
    result = ordinary_unlink(path, *args, **kwargs)
    die(selected, 'after')
    return result
def opened(path, flags, *args, **kwargs):
    selected = cut == 'staging' and Path(path).parent == target.parent and Path(path).name.startswith('.g6-settings-')
    die(selected, 'before')
    result = ordinary_open(path, flags, *args, **kwargs)
    die(selected, 'after')
    return result
os.replace, Path.unlink, os.open = replace, unlink, opened
if operation == 'remove':
    cli.main(['setup', '--remove-statusline'])
else:
    cli.main(['setup', '--statusline'])
'''


INSTALL_CUTS = ["prepared", "generation", "backup", "allowances", "allowance_file", "stage", "staging", "ready",
                "settings", "receipt", "record", "installed"]
MIGRATION_CUTS = ["migrate_receipt", "generation", "record", "migrate_legacy", "legacy_delete", "installed"]
REMOVE_CUTS = ["remove_settings", "generation", "settings", "remove_receipt", "record_delete", "remove_backup",
               "backup_delete", "remove_journal", "journal_delete"]


@pytest.mark.parametrize("recovery", ["doctor", "setup"])
@pytest.mark.parametrize("other_save", [False, True])
@pytest.mark.parametrize("edge", ["before", "after"])
@pytest.mark.parametrize("operation,cut", [
    *[("install", cut) for cut in INSTALL_CUTS],
    *[("migration", cut) for cut in MIGRATION_CUTS],
    *[("remove", cut) for cut in REMOVE_CUTS],
    *[("rollback", cut) for cut in ["rollback_settings", "remove_receipt", "remove_backup", "remove_journal"]],
])
def test_crash_every_step_then_doctor_and_remove(operation, cut, edge, other_save, recovery, capsys):
    target, original = settings()
    if operation == "migration":
        legacy(target, original)
    elif operation == "remove":
        install()
    env = {**os.environ, "G6_TEST_CUT": f"{cut}:{edge}:{operation}"}
    child = subprocess.run([sys.executable, "-X", "utf8", "-c", CHILD], env=env,
                           capture_output=True, text=True, timeout=40)
    assert child.returncode == 77, child.stdout + child.stderr
    if other_save:
        current = json.loads(target.read_bytes())
        current.update(theme="saved after crash", permissions={"allow": ["Read"]}, extra=True)
        target.write_bytes(json.dumps(current).encode())
    capsys.readouterr()
    if recovery == "doctor":
        cli.main(["doctor", "--json"])
        checks = json.loads(capsys.readouterr().out)["checks"]
        assert next(c for c in checks if c["name"] == "status line")["status"] == "ok"
    else:
        assert setup.main(setup_args(), ask=lambda _: "no", say=lambda _: None) == 0
    assert not list(target.parent.glob(".g6-settings-*")), "doctor left a staging file"
    value = json.loads(target.read_bytes())
    assert value["statusLine"] == original["statusLine"] or "g6._allowance.statusline" in value["statusLine"]["command"]
    assert remove() == 0
    expected = {**original, "theme": "saved after crash", "permissions": {"allow": ["Read"]}, "extra": True} if other_save else original
    assert json.loads(target.read_bytes()) == expected
    record, _ = setup._statusline_record(target)
    backup, journal = setup._statusline_files(target)
    assert not any(p.exists() for p in [record, backup, journal,
                                        Path(os.environ["G6_HOME"]) / "setup" / "statusline.json"])
    assert [p.name for p in target.parent.iterdir()] == ["settings.json"]


def test_overlapping_alias_install_cannot_overwrite_newer_generation(monkeypatch):
    from g6._allowance import statusline as observer
    target, original = settings()
    newer = {**original, "theme": "newer", "statusLine": {"type": "command", "command": "echo newer"}}
    ordinary = observer.preview
    entered = []

    def overlap(*args, **kwargs):
        if not entered:
            entered.append(True)
            target.write_bytes(json.dumps(newer).encode())
            with monkeypatch.context() as patch:
                patch.setenv("CLAUDE_CONFIG_DIR", str(target.parent) + os.sep + ".")
                install()
                install()
        return ordinary(*args, **kwargs)

    monkeypatch.setattr(observer, "preview", overlap)
    install()
    assert "g6._allowance.statusline" in json.loads(target.read_bytes())["statusLine"]["command"]
    assert remove() == 0
    assert json.loads(target.read_bytes()) == newer


def state_bytes():
    root = Path(os.environ["G6_HOME"])
    # POSIX keeps the kernel lock's inode named to avoid an unlink/waiter race.
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and p.suffix != ".lock"}


def test_live_installer_lock_is_shared_by_directory_aliases(monkeypatch):
    target, original = settings()
    code = r'''
import argparse, json, os, sys
from pathlib import Path
from g6.cli import setup
target = Path(os.environ['CLAUDE_CONFIG_DIR']) / 'settings.json'
journal = setup._statusline_files(target)[1]
ordinary = os.replace
def pause(source, destination):
    ordinary(source, destination)
    if Path(destination) == journal and json.loads(journal.read_bytes())['state'] == 'prepared':
        print('READY', flush=True)
        sys.stdin.readline()
os.replace = pause
p = argparse.ArgumentParser()
setup.add_arguments(p)
setup.statusline(p.parse_args(['--statusline']), lambda _: 'no', print)
'''
    child = subprocess.Popen([sys.executable, "-X", "utf8", "-c", code],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "READY"
        before, state = target.read_bytes(), state_bytes()
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(target.parent) + os.sep + ".")
        install()
        assert remove() == 2
        assert target.read_bytes() == before
        assert state_bytes() == state
        output, error = child.communicate(input="\n", timeout=40)
        assert child.returncode == 0, output + error
    finally:
        if child.poll() is None:
            child.kill()
            child.communicate()
    assert "g6._allowance.statusline" in json.loads(target.read_bytes())["statusLine"]["command"]
    assert remove() == 0
    assert json.loads(target.read_bytes()) == original


def test_refused_cli_removal_preserves_crash_staging_and_receipts():
    target, original = settings()
    child = subprocess.run([sys.executable, "-X", "utf8", "-c", CHILD],
                           env={**os.environ, "G6_TEST_CUT": "settings:before:install"},
                           capture_output=True, text=True, timeout=40)
    assert child.returncode == 77, child.stdout + child.stderr
    assert list(target.parent.glob(".g6-settings-*")), "the real crash must leave staging for this check"
    target.write_bytes(json.dumps({**original, "statusLine": {"type": "command", "command": "echo user after crash"}}).encode())
    config_before = {p.name: p.read_bytes() for p in target.parent.iterdir()}
    home_before = state_bytes()
    assert remove() == 2
    assert {p.name: p.read_bytes() for p in target.parent.iterdir()} == config_before
    assert state_bytes() == home_before


REFUSED = "G6_E_STATUSLINE_CHANGED"


def operator_step(target):
    return f"Edit statusLine in {target} by hand."


@pytest.mark.parametrize("receipt", ["keyed", "legacy", "legacy_unknown", "legacy_digest_only"])
@pytest.mark.parametrize("edit", ["command", "padding", "missing", "theme", "other_keys", "whitespace", "none"])
def test_removal_compares_only_evidenced_statusline(receipt, edit, capsys):
    target, original = settings()
    if receipt == "keyed":
        install()
    else:
        path = legacy(target, original, known=receipt == "legacy")
        if receipt == "legacy_digest_only":
            import hashlib
            saved = json.loads(path.read_bytes())
            saved["installed_digest"] = hashlib.sha256(target.read_bytes()).hexdigest()
            path.write_bytes(json.dumps(saved).encode())
    value = json.loads(target.read_bytes())
    if edit == "command":
        value["statusLine"]["command"] += " --profile=edited"
    elif edit == "padding":
        value["statusLine"]["padding"] = 7
    elif edit == "missing":
        del value["statusLine"]
    elif edit == "theme":
        value["theme"] = "light"
    elif edit == "other_keys":
        value.update(theme="light", permissions={"allow": ["Read"]}, extra=True)
    if edit != "none":
        target.write_bytes(json.dumps(value, indent=4 if edit == "whitespace" else None).encode())
    before, state = target.read_bytes(), state_bytes()
    capsys.readouterr()
    refused = edit in ("command", "padding", "missing") or receipt in ("legacy_unknown", "legacy_digest_only")
    assert remove() == (2 if refused else 0)
    output = capsys.readouterr().out
    if refused:
        assert REFUSED in output
        assert operator_step(target) in output
        assert target.read_bytes() == before
        assert state_bytes() == state, "refused removal mutated its receipts or journal"
    else:
        assert json.loads(target.read_bytes()) == {**value, "statusLine": original["statusLine"]}
        assert "g6._allowance.statusline" not in json.loads(target.read_bytes())["statusLine"]["command"]


@pytest.mark.parametrize("receipt", ["keyed", "legacy_unknown"])
def test_doctor_reports_same_refusal_and_operator_step(receipt, capsys):
    target, original = settings()
    if receipt == "keyed":
        install()
        value = json.loads(target.read_bytes())
        value["statusLine"]["command"] += " --profile=edited"
        target.write_bytes(json.dumps(value).encode())
    else:
        legacy(target, original, known=False)
    record, _ = setup._statusline_record(target)
    backup, journal = setup._statusline_files(target)
    tracked = [record, backup, journal, Path(os.environ["G6_HOME"]) / "setup/statusline.json"]
    before = target.read_bytes(), {str(p): p.read_bytes() for p in tracked if p.exists()}
    capsys.readouterr()
    cli.main(["doctor", "--json"])
    checks = json.loads(capsys.readouterr().out)["checks"]
    check = next(c for c in checks if c["name"] == "status line")
    assert check["status"] == "warn"
    assert REFUSED in check["detail"]
    assert check["fix"] == operator_step(target)
    assert remove() == 2
    output = capsys.readouterr().out
    assert REFUSED in output and operator_step(target) in output
    assert (target.read_bytes(), {str(p): p.read_bytes() for p in tracked if p.exists()}) == before


@pytest.mark.parametrize("recovery", ["doctor", "setup"])
@pytest.mark.parametrize("edge", ["before", "after"])
def test_crash_then_statusline_save_preserves_journal_and_refuses(recovery, edge, capsys):
    target, _ = settings()
    child = subprocess.run([sys.executable, "-X", "utf8", "-c", CHILD],
                           env={**os.environ, "G6_TEST_CUT": f"settings:{edge}:install"},
                           capture_output=True, text=True, timeout=40)
    assert child.returncode == 77, child.stdout + child.stderr
    value = json.loads(target.read_bytes())
    value["statusLine"] = {"type": "command", "command": "echo saved after crash"}
    target.write_bytes(json.dumps(value).encode())
    before, state = target.read_bytes(), state_bytes()
    capsys.readouterr()
    if recovery == "doctor":
        cli.main(["doctor", "--json"])
        check = next(c for c in json.loads(capsys.readouterr().out)["checks"] if c["name"] == "status line")
        assert check["status"] == "warn" and REFUSED in check["detail"]
        assert check["fix"] == operator_step(target)
    else:
        messages = []
        assert setup.main(setup_args(), say=messages.append) == 2
        assert REFUSED in " ".join(messages) and operator_step(target) in " ".join(messages)
    record, _ = setup._statusline_record(target)
    _, journal = setup._statusline_files(target)
    assert journal.exists()
    # Doctor has unrelated durable checks; all installer state must remain byte-identical.
    assert all((Path(os.environ["G6_HOME"]) / name).read_bytes() == data for name, data in state.items())
    state = state_bytes()
    assert remove() == 2
    assert target.read_bytes() == before
    assert state_bytes() == state
