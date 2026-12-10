# SPDX-License-Identifier: Apache-2.0
"""Installer identity, strict JSON ownership and unmanaged-wrapper regressions."""
import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import sys

import pytest

from g6.cli import doctor, setup
from g6.cli import _statusline_lock as locks


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch, isolated_claude_config_dir, isolated_codex_home, no_real_host_program):
    for name, child in (("HOME", "user"), ("USERPROFILE", "user"), ("G6_HOME", "state"),
                        ("CLAUDE_CONFIG_DIR", "claude"), ("CODEX_HOME", "codex")):
        folder = tmp_path / child
        folder.mkdir(exist_ok=True)
        monkeypatch.setenv(name, str(folder))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "user")
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setattr(doctor, "_isolation", lambda: doctor.Check("isolation", "ok", "fixture"))
    monkeypatch.setattr(doctor, "_confined_git", lambda: None)


def seed(padding=0):
    target = setup._claude_settings()
    original = {"statusLine": {"type": "command", "command": "echo original", "padding": padding}, "theme": "dark"}
    target.write_bytes(json.dumps(original).encode())
    return target, original


def install():
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    said = []
    setup.statusline(parser.parse_args(["--statusline"]), lambda _: "no", said.append)
    assert "now wraps" in " ".join(said), said


def legacy(target, original):
    from g6._allowance.statusline import preview
    made = preview(original, python=sys.executable, profile="claude", shell="sh", invocation_shell="sh")
    target.write_bytes(made["settings_line"].encode())
    saved = {"settings": str(target.resolve()), "original": original["statusLine"],
             "installed": json.loads(made["settings_line"])["statusLine"]}
    record = Path(os.environ["G6_HOME"]) / "setup/statusline.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_bytes(json.dumps(saved).encode())
    return record, saved


@pytest.mark.skipif(os.name != "nt", reason="Windows path aliases")
@pytest.mark.parametrize("form", ["extended", "case", "slash", "short"])
def test_directory_alias_has_one_namespace_and_lock(monkeypatch, form):
    target, original = seed()
    directory = str(target.parent.resolve())
    if form == "extended":
        alias = "\\\\?\\" + directory
    elif form == "case":
        alias = directory.swapcase()
    elif form == "slash":
        alias = directory.replace("\\", "/")
    else:
        import ctypes
        buffer = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetShortPathNameW(directory, buffer, len(buffer))
        if not size or size >= len(buffer) or buffer.value == directory:
            pytest.skip("filesystem did not supply a distinct 8.3 directory spelling")
        alias = buffer.value
    alternate = Path(alias) / "settings.json"
    assert os.path.samefile(target.parent, alternate.parent)
    assert setup._statusline_record(target)[0] == setup._statusline_record(alternate)[0]
    assert setup._statusline_files(target) == setup._statusline_files(alternate)
    with locks.settings_lock(target):
        with pytest.raises(ValueError):
            with locks.settings_lock(alternate):
                pytest.fail("an alias acquired the held directory lock")
    install()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", alias)
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(target.read_bytes()) == original


def test_unreadable_directory_identity_refuses_without_writes(monkeypatch):
    target, _ = seed()
    before = target.read_bytes()

    def unavailable(_directory):
        raise OSError("synthetic unreadable directory identity")

    monkeypatch.setattr(locks, "_directory_identity", unavailable)
    said = []
    assert setup.remove_statusline(said.append) == 2
    assert "G6_E_STATUSLINE_IDENTITY" in " ".join(said)
    assert not setup.recover_statusline(said.append)
    check = next(c for c in doctor.run_checks() if c.name == "status line")
    assert check.status == "warn" and "G6_E_STATUSLINE_IDENTITY" in check.detail
    assert "Check access" in check.fix
    assert target.read_bytes() == before
    assert not (Path(os.environ["G6_HOME"]) / "setup").exists()


@pytest.mark.parametrize("evidence", ["journal", "receipt", "legacy", "original"])
@pytest.mark.parametrize("before,after", list(itertools.permutations([False, 0, 0.0, True, 1, 1.0], 2)))
def test_json_types_do_not_grant_ownership(evidence, before, after):
    target, original = seed(before)
    if evidence == "legacy":
        legacy(target, original)
    else:
        install()
        if evidence in ("receipt", "original"):
            setup._statusline_files(target)[1].unlink()
    current = json.loads(target.read_bytes())
    if evidence == "original":
        current["statusLine"] = original["statusLine"]
    current["statusLine"]["padding"] = after
    target.write_bytes(json.dumps(current).encode())
    unchanged = target.read_bytes()
    said = []
    assert setup.remove_statusline(said.append) == 2
    assert "G6_E_STATUSLINE_CHANGED" in " ".join(said)
    assert target.read_bytes() == unchanged


def test_foreign_global_receipt_is_read_only_noop(monkeypatch, tmp_path):
    target, original = seed()
    record, _ = legacy(target, original)
    before = target.read_bytes(), record.read_bytes()
    other = tmp_path / "other"
    other.mkdir()
    settings = other / "settings.json"
    settings.write_bytes(b'{"theme":"keep"}')
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(other))
    said = []
    assert setup.remove_statusline(said.append) == 0
    assert "no G6 observer is installed" in " ".join(said)
    assert settings.read_bytes() == b'{"theme":"keep"}'
    assert (target.read_bytes(), record.read_bytes()) == before
    assert not (record.parent / "statusline").exists()


def test_doctor_and_removal_share_unmanaged_diagnosis():
    target, original = seed()
    record, _ = legacy(target, original)
    record.unlink()
    before = target.read_bytes()
    said = []
    assert setup.remove_statusline(said.append) == 2
    check = next(c for c in doctor.run_checks() if c.name == "status line")
    assert check.status == "warn"
    for code in ("G6_E_STATUSLINE_UNMANAGED", "G6_E_STATUSLINE_CHANGED"):
        assert code in check.detail and code in " ".join(said)
    # LEAD NOTE 2026-12-10 (wimp fu r3 step 4): the operator step names the file relative to its root, never an absolute path
    assert check.fix == "Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand."
    assert target.read_bytes() == before


def test_old_spelling_receipt_migrates_under_identity_lock():
    target, original = seed()
    global_record, saved = legacy(target, original)
    global_record.unlink()
    spelling = os.path.normcase(str(target.resolve()))
    old = global_record.parent / "statusline" / (hashlib.sha256(spelling.encode()).hexdigest() + ".json")
    old.parent.mkdir()
    old.write_bytes(json.dumps(saved).encode())
    before = target.read_bytes()
    assert setup.recover_statusline(lambda _: None)
    record, _ = setup._statusline_record(target)
    assert record.exists() and record != old and not old.exists()
    assert target.read_bytes() == before
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(target.read_bytes()) == original


def test_old_spelling_journal_refuses_and_keeps_every_file():
    target, _ = seed()
    install()
    record, _ = setup._statusline_record(target)
    old = record.with_name(hashlib.sha256(os.path.normcase(str(target.resolve())).encode()).hexdigest() + ".json")
    for source in (record, *setup._statusline_files(target), record.with_suffix(".generation")):
        source.rename(old.with_name(old.stem + source.name[len(record.stem):]))
    files = {path: path.read_bytes() for path in old.parent.iterdir()}
    before = target.read_bytes()
    said = []
    assert setup.remove_statusline(said.append) == 2
    assert "G6_E_STATUSLINE_IDENTITY" in " ".join(said)
    assert not setup.recover_statusline(said.append)
    assert {path: path.read_bytes() for path in old.parent.iterdir()} == files
    assert target.read_bytes() == before


def test_equivalent_json_key_order_and_unicode_still_removes():
    target, _ = seed()
    install()
    current = json.loads(target.read_bytes())
    current["statusLine"] = dict(reversed(list(current["statusLine"].items())))
    current["theme"] = "user saved \u2603"
    target.write_bytes(json.dumps(current, ensure_ascii=False).encode())
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(target.read_bytes())["theme"] == "user saved \u2603"


@pytest.mark.parametrize("edge", ["receipt", "source_removed", "backup_removed"])
def test_old_spelling_migration_recovers_interruption(monkeypatch, edge):
    target, original = seed()
    global_record, saved = legacy(target, original)
    global_record.unlink()
    old = global_record.parent / "statusline" / (hashlib.sha256(os.path.normcase(str(target.resolve())).encode()).hexdigest() + ".json")
    old.parent.mkdir()
    old.write_bytes(json.dumps(saved).encode())
    old.with_suffix(".backup.json").write_bytes(json.dumps(original).encode())
    old.with_suffix(".generation").write_bytes(b'"old-generation"')

    class Interrupted(BaseException):
        pass

    ordinary_write, ordinary_unlink = setup._write_json, Path.unlink
    record, _ = setup._statusline_record(target)

    def write(path, value):
        ordinary_write(path, value)
        if edge == "receipt" and path == record:
            raise Interrupted()

    def unlink(path, *args, **kwargs):
        ordinary_unlink(path, *args, **kwargs)
        if ((edge == "source_removed" and path == old)
                or (edge == "backup_removed" and path == old.with_suffix(".backup.json"))):
            raise Interrupted()

    with monkeypatch.context() as patch:
        patch.setattr(setup, "_write_json", write)
        patch.setattr(Path, "unlink", unlink)
        with pytest.raises(Interrupted):
            setup.recover_statusline(lambda _: None)
    assert setup.recover_statusline(lambda _: None)
    assert not any(path.exists() for path in (old, old.with_suffix(".backup.json"), old.with_suffix(".generation")))
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(target.read_bytes()) == original
