# SPDX-License-Identifier: Apache-2.0
"""Repair 3 acceptance: directory ownership and lossless settings edits."""
import argparse
import hashlib
import json
import os
from pathlib import Path

import pytest

from g6.cli import doctor, setup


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


def args():
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    return parser.parse_args(["--statusline"])


def seed():
    target = setup._claude_settings()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b'{"statusLine":{"type":"command","command":"echo original"}}')
    return target


def install():
    said = []
    setup.statusline(args(), lambda _: "no", said.append)
    assert "now wraps" in " ".join(said), said


@pytest.mark.parametrize("operation", ["setup", "doctor", "remove"])
def test_missing_directory_is_not_identity_failure(monkeypatch, tmp_path, operation):
    absent = tmp_path / "absent"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(absent))
    said = []
    if operation == "remove":
        assert setup.remove_statusline(said.append) == 0, said
    elif operation == "doctor":
        check = next(c for c in doctor.run_checks() if c.name == "status line")
        assert check.status == "ok", check
        assert "not installed" in check.detail
    else:
        monkeypatch.setattr(setup, "STEPS", ())
        assert setup.main(args(), ask=lambda _: "no", say=said.append) == 0, said
    assert not absent.exists()


@pytest.mark.parametrize("operation", ["setup", "doctor", "migration"])
def test_foreign_evidence_is_ignored(monkeypatch, tmp_path, operation):
    first = seed()
    install()
    record = setup._statusline_record(first)[0]
    old_value = json.loads(record.read_bytes())
    old_value.pop("identity", None)
    legacy = record.parent.parent / "statusline.json"
    legacy.write_bytes(json.dumps(old_value).encode())
    spelling = record.with_name(hashlib.sha256(old_value["settings"].encode()).hexdigest() + ".json")
    spelling.write_bytes(json.dumps(old_value).encode())
    spelling.with_suffix(".journal.json").write_bytes(setup._statusline_files(first)[1].read_bytes())
    evidence = {p: p.read_bytes() for p in record.parent.iterdir() if p.suffix != ".lock"}
    evidence[legacy] = legacy.read_bytes()
    first.parent.rename(tmp_path / "retired")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "second"))
    target = seed()
    if operation == "doctor":
        check = next(c for c in doctor.run_checks() if c.name == "status line")
        assert check.status == "ok", check
    elif operation == "migration":
        install()
        own = setup._statusline_record(target)[0]
        saved = json.loads(own.read_bytes())
        saved.pop("identity", None)
        spelling = os.path.normcase(str(target.resolve()))
        old = own.with_name(hashlib.sha256(spelling.encode()).hexdigest() + ".json")
        own.unlink()
        setup._statusline_files(target)[1].unlink()
        old.write_bytes(json.dumps(saved).encode())
        assert setup.recover_statusline(lambda _: None)
        assert own.exists() and not old.exists()
    else:
        install()
    assert all(p.read_bytes() == data for p, data in evidence.items())


@pytest.mark.parametrize("replacement", [False, True])
def test_receipt_follows_identity(monkeypatch, tmp_path, replacement):
    target = seed()
    original = target.read_bytes()
    install()
    record = setup._statusline_record(target)[0]
    setup._statusline_files(target)[1].unlink()
    installed = target.read_bytes()
    moved = tmp_path / "moved"
    target.parent.rename(moved)
    if replacement:
        target.parent.mkdir()
        target.write_bytes(installed)
        said = []
        assert setup.remove_statusline(said.append) == 2, said
        assert "G6_E_STATUSLINE_UNMANAGED" in " ".join(said)
        assert target.read_bytes() == installed and record.exists()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(moved))
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads((moved / "settings.json").read_bytes()) == json.loads(original)


@pytest.mark.parametrize("boundary", ["prepared", "generation", "backup", "allowances", "allowances-file",
                                      "stage", "ready", "settings", "receipt", "receipt-file", "installed",
                                      "remove_settings", "remove_receipt", "remove_backup", "remove_journal",
                                      "unlink-receipt", "unlink-backup", "unlink-journal", "unlink-stage"])
def test_replaced_directory_aborts_before_write(monkeypatch, tmp_path, boundary):
    target = seed()
    record = setup._statusline_record(target)[0]
    backup, journal = setup._statusline_files(target)
    selected = {"generation": record.with_suffix(".generation"), "backup": backup,
                "allowances-file": Path(os.environ["G6_HOME"]) / "allowances/settings.json",
                "settings": target, "receipt-file": record}
    ordinary_write, ordinary_json = setup._write_bytes, setup._write_json
    ordinary_unlink, path_unlink = getattr(setup, "_statusline_unlink", None), Path.unlink
    entered = []
    snapshots = []

    def swap():
        if entered:
            return
        entered.append(True)
        target.parent.rename(tmp_path / "held-directory")
        target.parent.mkdir()
        target.write_bytes(b'{"theme":"replacement"}')
        snapshots.append({p: p.read_bytes() for p in record.parent.iterdir() if p.suffix != ".lock"})

    def write(path, data, **kwargs):
        if path == selected.get(boundary):
            swap()
        return ordinary_write(path, data, **kwargs)

    def write_json(path, value):
        if path == journal and isinstance(value, dict) and value.get("state") == boundary:
            swap()
        return ordinary_json(path, value)

    def unlink(path, *a, **kw):
        if ((boundary == "unlink-receipt" and path == record)
                or (boundary == "unlink-backup" and path == backup)
                or (boundary == "unlink-journal" and path == journal)
                or (boundary == "unlink-stage" and path.name.startswith(".g6-settings-"))):
            swap()
        return ordinary_unlink(path) if ordinary_unlink else path_unlink(path, *a, **kw)

    removing = boundary.startswith(("remove_", "unlink-"))
    if removing:
        install()
    said = []
    with monkeypatch.context() as patch:
        patch.setattr(setup, "_write_bytes", write)
        patch.setattr(setup, "_write_json", write_json)
        if ordinary_unlink:
            patch.setattr(setup, "_statusline_unlink", unlink)
        else:
            patch.setattr(Path, "unlink", unlink)
        if removing:
            setup.remove_statusline(said.append)
        else:
            setup.statusline(args(), lambda _: "no", said.append)
    assert entered
    assert "G6_E_STATUSLINE_DIRECTORY_CHANGED" in " ".join(said), said
    assert target.read_bytes() == b'{"theme":"replacement"}'
    assert all(p.read_bytes() == data for p, data in snapshots[0].items())


@pytest.mark.parametrize("token", ["9007199254740992.1", "1e400", "-2.000000000000000000001e-400",
                                   "NaN", "Infinity", "-Infinity"])
@pytest.mark.parametrize("location", ["owned", "unowned"])
def test_exact_numbers_round_trip_or_refuse(token, location):
    target = seed()
    # Seed a nearby number so a rounded owned edit would falsely compare equal.
    initial = "9007199254740992.0" if token.startswith("9") else "1e399" if token == "1e400" else "0.0"
    target.write_bytes(target.read_bytes().replace(b'"echo original"', b'"echo original","padding":' + initial.encode()))
    finite = token not in ("NaN", "Infinity", "-Infinity")
    if location == "unowned" and finite:
        target.write_bytes(b'{"userNumber":' + token.encode() + b',' + target.read_bytes()[1:])
    install()
    installed = target.read_bytes()
    if location == "owned":
        import re
        data = re.sub(rb'"padding"\s*:\s*' + re.escape(initial.encode()),
                      lambda _: b'"padding": ' + token.encode(), installed)
    elif finite:
        assert token.encode() in installed
        data = installed
    else:
        data = b'{"userNumber":' + token.encode() + b',' + installed[1:]
    target.write_bytes(data)
    if location == "owned":
        assert token.encode() in target.read_bytes()
    said = []
    code = setup.remove_statusline(said.append)
    if location == "owned" or not finite:
        assert code == 2, said
        assert target.read_bytes() == data
        assert "G6_E_STATUSLINE_CHANGED" in " ".join(said)
    else:
        assert code == 0, said
        assert token.encode() in target.read_bytes()
