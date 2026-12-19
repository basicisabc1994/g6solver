# SPDX-License-Identifier: Apache-2.0
"""Pins for the fu3 ruling: preserve evidence and make every door actionable."""
import argparse
from contextlib import ExitStack
import errno
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from g6.cli import setup

ORIGINAL = b'{"statusLine":{"type":"command","command":"echo original"},"foreign":1.0}'
PRIOR = b'{"profiles":{"other":"keep"}}\n'
DOORS = ("install", "remove", "recover", "doctor")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for name, child in (("G6_HOME", "state"), ("CLAUDE_CONFIG_DIR", "config"),
                        ("CODEX_HOME", "client"), ("HOME", "home"), ("USERPROFILE", "home")):
        folder = tmp_path / child
        folder.mkdir(exist_ok=True)
        monkeypatch.setenv(name, str(folder))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, "C:" + r"\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")


def install():
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    messages = []
    setup.statusline(parser.parse_args(["--statusline"]), lambda _: "no", messages.append)
    return " ".join(messages)


def door(name):
    messages = []
    if name == "install":
        text = install()
        return "now wraps" in text or "already installed" in text, text
    if name == "doctor":
        from g6.cli import doctor
        from g6.core import keys
        with ExitStack() as stack:
            for check in ("_python", "_package", "_home", "_sqlite", "_keys", "_model",
                          "_isolation", "_names", "_codex_hook", "_patch_review"):
                stack.enter_context(patch.object(doctor, check,
                                                 lambda *a, **kw: doctor.Check("fixture", "ok", "fixture")))
            for check in ("_extras", "_components"):
                stack.enter_context(patch.object(doctor, check, lambda: []))
            stack.enter_context(patch.object(doctor, "_confined_git", lambda: None))
            stack.enter_context(patch.object(keys, "read", lambda: {}))
            result = next(c for c in doctor.run_checks(env={}) if c.name == "status line")
            return result.status == "ok", result.detail + " " + result.fix
    ok = setup.remove_statusline(messages.append) == 0 if name == "remove" else setup.recover_statusline(messages.append)
    return ok, " ".join(messages)


def seed(data=ORIGINAL):
    target = setup._claude_settings()
    target.write_bytes(data)
    return target


def files():
    root = Path(os.environ["G6_HOME"])
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and p.suffix != ".lock"}


@pytest.mark.parametrize("name", DOORS)
def test_completed_install_restored_by_hand_retires_records_without_rollback(name):
    target = seed()
    assert "now wraps" in install()
    record, _ = setup._statusline_record(target)
    backup, journal = setup._statusline_files(target)
    assert json.loads(journal.read_bytes())["state"] == "installed"
    allowance = Path(os.environ["G6_HOME"]) / "allowances/settings.json"
    allowance.write_bytes(b'{"profiles":{"other":"new save","claude":"claude"}}')
    target.write_bytes(ORIGINAL)
    before = target.read_bytes(), target.stat().st_mtime_ns, allowance.read_bytes()
    if name == "install":
        # Enter setup's installation door, declining a fresh installation after
        # recovery has honored the person's hand restoration.
        parser = argparse.ArgumentParser()
        setup.add_arguments(parser)
        messages = []
        setup.statusline(parser.parse_args([]), lambda _: "no", messages.append)
        diagnostic = " ".join(messages)
        ok = "already removed" in diagnostic
    else:
        ok, diagnostic = door(name)
    assert ok, diagnostic
    assert (target.read_bytes(), target.stat().st_mtime_ns, allowance.read_bytes()) == before
    assert not any(path.exists() for path in (record, backup, journal))
    assert ("no interrupted status-line transaction remains" if name == "doctor" else "already removed") in diagnostic.lower()
    assert setup.recover_statusline([].append), "retirement must not leave a refusal loop"


@pytest.mark.parametrize("cut", ("record", "backup", "journal"))
def test_completed_hand_restoration_retirement_resumes_without_undoing_allowance_save(monkeypatch, cut):
    target = seed()
    assert "now wraps" in install()
    record, _ = setup._statusline_record(target)
    backup, journal = setup._statusline_files(target)
    allowance = Path(os.environ["G6_HOME"]) / "allowances/settings.json"
    allowance.write_bytes(b'{"profiles":{"other":"new save","claude":"claude"}}')
    target.write_bytes(ORIGINAL)
    before = target.read_bytes(), target.stat().st_mtime_ns, allowance.read_bytes()
    interrupted = {"record": record, "backup": backup, "journal": journal}[cut]
    ordinary = setup._statusline_unlink

    def fail_after_retirement(path):
        ordinary(path)
        if path == interrupted:
            raise OSError(errno.EXDEV, "injected retirement interruption")

    with monkeypatch.context() as fault:
        fault.setattr(setup, "_statusline_unlink", fail_after_retirement)
        assert not setup.recover_statusline([].append)
    messages = []
    assert setup.recover_statusline(messages.append), " ".join(messages)
    assert (target.read_bytes(), target.stat().st_mtime_ns, allowance.read_bytes()) == before
    assert not any(path.exists() for path in (record, backup, journal))
    assert setup.recover_statusline([].append)


@pytest.mark.parametrize("name", DOORS)
@pytest.mark.parametrize("depth", (400, 600))
def test_deep_foreign_value_is_preserved_without_blocking_owned_operation(name, depth):
    nested = b'{"a":' * depth + b'1' + b'}' * depth
    target = seed()
    if name != "install":
        assert "now wraps" in install()
    data = target.read_bytes().replace(b'"foreign":1.0', b'"foreign":' + nested)
    data = data.replace(b'"foreign": 1.0', b'"foreign":' + nested)
    target.write_bytes(data)
    ok, diagnostic = door(name)
    assert ok, diagnostic
    # Compare source tokens without recursively comparing Python containers.
    compact = b"".join(target.read_bytes().split())
    assert b'"foreign":' + nested in compact


@pytest.mark.parametrize("name", DOORS)
def test_foreign_nesting_beyond_parser_limit_refuses_with_depth_and_keeps_state(name):
    target = seed()
    if name != "install":
        assert "now wraps" in install()
    nested = b'{"a":' * 4000 + b'1' + b'}' * 4000
    data = target.read_bytes().replace(b'"foreign":1.0', b'"foreign":' + nested)
    data = data.replace(b'"foreign": 1.0', b'"foreign":' + nested)
    with pytest.raises(RecursionError):
        json.loads(data)  # Establish an actual parser limit, not a traversal limit.
    target.write_bytes(data)
    before = files()
    ok, diagnostic = door(name)
    assert not ok, diagnostic
    assert "G6_E_STATUSLINE_" in diagnostic
    assert "nesting depth 4001" in diagnostic
    assert "settings changed since read" not in diagnostic
    assert target.read_bytes() == data and files() == before


KINDS = ("journal-not-json", "journal-bad-rollback-files", "journal-bad-before-digest",
         "journal-bad-staging", "journal-bad-allowances-after", "receipt-not-json")


@pytest.mark.parametrize("name", DOORS)
@pytest.mark.parametrize("kind", KINDS)
def test_damaged_evidence_has_code_and_manual_step(kind, name):
    target = seed()
    assert "now wraps" in install()
    record, _ = setup._statusline_record(target)
    _, journal = setup._statusline_files(target)
    if kind == "receipt-not-json":
        journal.unlink()
        record.write_bytes(b'{"settings":')
    elif kind == "journal-not-json":
        journal.write_bytes(b'{"settings":')
    else:
        entry = json.loads(journal.read_bytes())
        field, value = {
            "journal-bad-rollback-files": ("rollback_files", {"allowances": 5}),
            "journal-bad-before-digest": ("before_digest", "0" * 64),
            "journal-bad-staging": ("staging", "../foreign"),
            "journal-bad-allowances-after": ("allowances_after", "***not base64***"),
        }[kind]
        entry[field] = value
        journal.write_text(json.dumps(entry), encoding="utf-8")
    before = files(), target.read_bytes()
    ok, diagnostic = door(name)
    assert not ok, diagnostic
    assert (files(), target.read_bytes()) == before
    assert "G6_E_STATUSLINE_CHANGED" in diagnostic
    assert "Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand" in diagnostic


@pytest.mark.parametrize("name", DOORS)
def test_unfinished_recovery_inventories_files_and_only_surviving_backup(monkeypatch, name):
    target = seed()
    allowance = Path(os.environ["G6_HOME"]) / "allowances/settings.json"
    allowance.parent.mkdir(parents=True)
    allowance.write_bytes(PRIOR)
    assert "now wraps" in install()
    backup, journal = setup._statusline_files(target)
    entry = json.loads(journal.read_bytes())
    # An interrupted installer after its allowance write, before settings replacement.
    entry["state"] = "allowances"
    journal.write_text(json.dumps(entry), encoding="utf-8")
    target.write_bytes(ORIGINAL)
    ordinary = os.replace

    def fail_restore(source, destination):
        if Path(destination) == allowance:
            raise OSError(errno.EXDEV, "injected allowance restore failure")
        return ordinary(source, destination)

    monkeypatch.setattr(os, "replace", fail_restore)
    ok, diagnostic = door(name)
    assert not ok, diagnostic
    assert "G6_E_STATUSLINE_IO" in diagnostic
    assert "$G6_HOME/allowances/settings.json" in diagnostic
    assert journal.name in diagnostic
    assert "Files still differing" in diagnostic
    if "Backup: $G6_HOME/" in diagnostic:
        named = diagnostic.split("Backup: $G6_HOME/", 1)[1].split()[0].rstrip(".")
        assert (Path(os.environ["G6_HOME"]) / named).is_file()
    assert backup.exists(), "failed allowance restoration must keep recovery evidence"


def test_duplicate_owned_key_rollback_restores_original_bytes(monkeypatch):
    original = (b'{"statusLine":{"type":"command","command":"echo first"},"foreign":1.0,'
                b'"statusLine":{"type":"command","command":"echo original"}}')
    target = seed(original)
    record, _ = setup._statusline_record(target)
    ordinary = os.replace

    def fail_receipt(source, destination):
        if Path(destination) == record:
            raise OSError(errno.EXDEV, "injected receipt replacement failure")
        return ordinary(source, destination)

    monkeypatch.setattr(os, "replace", fail_receipt)
    diagnostic = install()
    assert "nothing was installed" in diagnostic or "did not finish" in diagnostic
    assert target.read_bytes() == original


def test_owned_surrogate_refusal_is_coded_and_keeps_state():
    target = seed(br'{"statusLine":{"type":"command","command":"echo \ud800"}}')
    before = target.read_bytes(), files()
    diagnostic = install()
    assert (target.read_bytes(), files()) == before
    assert "nothing was changed" in diagnostic
    assert "G6_E_STATUSLINE_" in diagnostic


def test_hardlinked_settings_refusal_names_cause_and_preserves_bytes(tmp_path):
    target = seed()
    alias = tmp_path / "linked-settings.json"
    try:
        os.link(target, alias)
        before = target.read_bytes()
        diagnostic = install()
        assert target.read_bytes() == alias.read_bytes() == before
        assert "hard-linked" in diagnostic
        assert "G6_E_STATUSLINE_CHANGED" in diagnostic
    finally:
        alias.unlink(missing_ok=True)
