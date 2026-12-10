# SPDX-License-Identifier: Apache-2.0
"""Completion checks: each durable mutation is bound to the held directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

import pytest

from g6.cli import setup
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


def args(*options):
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    return parser.parse_args(list(options))


def seed():
    target = setup._claude_settings()
    original = b'{"statusLine":{"type":"command","command":"echo original","padding":0},"theme":"dark"}'
    target.write_bytes(original)
    return target, original


def install():
    said = []
    setup.statusline(args("--statusline"), lambda _: "no", said.append)
    assert "now wraps" in " ".join(said), said


def spelling_receipt(target, original):
    """Legacy receipts kept the path's case; the filename used normcase."""
    from g6._allowance.statusline import preview

    made = preview(json.loads(original), python=sys.executable, profile="claude",
                   shell="sh", invocation_shell="sh")
    target.write_bytes(made["settings_line"].encode())
    # Uppercase spelling is deliberate: it exercises the Windows regression
    # even when the temporary directory otherwise happens to be lowercase.
    stored = str(target.resolve()).upper() if os.name == "nt" else str(target.resolve())
    key = hashlib.sha256(os.path.normcase(stored).encode()).hexdigest()
    source = Path(os.environ["G6_HOME"]) / "setup" / "statusline" / (key + ".json")
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(json.dumps({"settings": stored, "original": json.loads(original)["statusLine"],
                                   "installed": json.loads(made["settings_line"])["statusLine"]}).encode())
    source.with_suffix(".backup.json").write_bytes(original)
    source.with_suffix(".generation").write_bytes(b'"old-generation"')
    return source


def snapshot(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*")
            if p.is_file() and p.suffix != ".lock"}


# All journal writes are selected by state, not by their ordinal position.
INSTALL_WRITES = ["prepared", "generation", "backup", "allowances", "allowances-file",
                  "stage", "ready", "settings", "receipt", "receipt-file", "installed"]
REMOVE_WRITES = ["remove_settings", "remove-settings-file", "remove_receipt", "remove_backup",
                 "remove_journal", "unlink-stage", "unlink-receipt", "unlink-backup", "unlink-journal"]
MIGRATION_WRITES = ["migrate_receipt", "generation", "receipt-file", "migrate_legacy", "unlink-source",
                    "unlink-old-backup", "unlink-old-generation", "installed"]
ROLLBACK_WRITES = ["rollback_settings", "rollback-settings-file", "remove_receipt", "remove_backup",
                   "remove_journal", "unlink-stage", "unlink-receipt", "unlink-backup", "unlink-journal"]
WRITE_CASES = [(operation, b, 1) for operation, boundaries in
               (("install", INSTALL_WRITES), ("remove", REMOVE_WRITES), ("migration", MIGRATION_WRITES),
                ("rollback", ROLLBACK_WRITES)) for b in boundaries]
WRITE_CASES += [("remove", "remove_settings", 2), ("migration", "migrate_receipt", 2),
                ("rollback", "rollback_settings", 2), ("remove", "unlink-stage", 2),
                ("remove", "unlink-stage", 3), ("rollback", "unlink-stage", 2)]


@pytest.mark.parametrize("operation,boundary,occurrence", WRITE_CASES)
def test_directory_replaced_before_each_write(monkeypatch, tmp_path, operation, boundary, occurrence):
    target, original = seed()
    record = setup._statusline_record(target)[0]
    backup, journal = setup._statusline_files(target)
    source = None
    if operation == "remove":
        install()
    elif operation == "migration":
        source = spelling_receipt(target, original)
    selected = {"generation": record.with_suffix(".generation"), "backup": backup,
                "allowances-file": Path(os.environ["G6_HOME"]) / "allowances" / "settings.json",
                "settings": target, "remove-settings-file": target, "rollback-settings-file": target,
                "receipt-file": record}
    deletions = {"unlink-receipt": record, "unlink-backup": backup, "unlink-journal": journal}
    if source is not None:
        deletions.update({"unlink-source": source, "unlink-old-backup": source.with_suffix(".backup.json"),
                          "unlink-old-generation": source.with_suffix(".generation")})
    ordinary_bytes, ordinary_json, ordinary_unlink = setup._write_bytes, setup._write_json, setup._statusline_unlink
    held = tmp_path / "held-directory"
    before = []
    reached = []
    failed_receipt = []
    retirement_calls_after_swap = []

    def swap():
        reached.append(True)
        if len(reached) != occurrence:
            return
        if before:
            return
        target.parent.rename(held)
        target.parent.mkdir()
        target.write_bytes(b'{"statusLine":{"type":"command","command":"echo replacement"}}')
        before.append((snapshot(held), snapshot(target.parent), snapshot(Path(os.environ["G6_HOME"]))))

    def write(path, data, **kwargs):
        if path == selected.get(boundary) and (operation != "rollback" or failed_receipt):
            swap()
        return ordinary_bytes(path, data, **kwargs)

    def write_json(path, value):
        if operation == "rollback" and path == record and not failed_receipt:
            failed_receipt.append(True)
            raise OSError("synthetic receipt failure requests rollback")
        if path == journal and isinstance(value, dict) and value.get("state") == boundary:
            swap()
        return ordinary_json(path, value)

    class RetirementPath(type(Path())):
        def __getattribute__(self, name):
            action = super().__getattribute__(name)
            if name == "unlink":
                swap()

                def invoke(*a, **kw):
                    if before:
                        retirement_calls_after_swap.append(True)
                    return action(*a, **kw)

                return invoke
            return action

    def unlink(path):
        selected_unlink = (path == deletions.get(boundary)
                           or (boundary == "unlink-stage" and path.name.startswith(".g6-settings-")))
        return ordinary_unlink(RetirementPath(path) if selected_unlink else path)

    said = []
    with monkeypatch.context() as patch:
        patch.setattr(setup, "_write_bytes", write)
        patch.setattr(setup, "_write_json", write_json)
        patch.setattr(setup, "_statusline_unlink", unlink)
        if operation == "remove":
            assert setup.remove_statusline(said.append) == 2, said
        elif operation == "migration":
            assert not setup.recover_statusline(said.append), said
        else:
            setup.statusline(args("--statusline"), lambda _: "no", said.append)
    assert before, boundary
    assert "G6_E_STATUSLINE_DIRECTORY_CHANGED" in " ".join(said), said
    assert not retirement_calls_after_swap
    assert snapshot(held) == before[0][0]
    assert snapshot(target.parent) == before[0][1]
    assert snapshot(Path(os.environ["G6_HOME"])) == before[0][2]


MUTATION_CASES = [(operation, boundary, occurrence, edge)
                  for operation, boundary, occurrence in WRITE_CASES if not boundary.startswith("unlink-")
                  for edge in ("write", "flush", "sync", "replace")]
MUTATION_CASES += [("install", "settings", 1, "create"), ("remove", "remove-settings-file", 1, "create"),
                   ("rollback", "rollback-settings-file", 1, "create")]


@pytest.mark.parametrize("operation,boundary,occurrence,edge", MUTATION_CASES)
def test_directory_replaced_at_mutation(monkeypatch, tmp_path, operation, boundary, occurrence, edge):
    """Resolve a mutation callable after the preceding identity check.

    These proxies keep the real filesystem operation. Moving the directory
    while resolving its callable tests that the last check follows preparation,
    including the final replace, rather than relying on an earlier checkpoint.
    """
    target, original = seed()
    if operation == "remove":
        install()
    elif operation == "migration":
        spelling_receipt(target, original)
    record = setup._statusline_record(target)[0]
    backup, journal = setup._statusline_files(target)
    selected = {"generation": record.with_suffix(".generation"), "backup": backup,
                "allowances-file": Path(os.environ["G6_HOME"]) / "allowances" / "settings.json",
                "settings": target, "remove-settings-file": target, "rollback-settings-file": target,
                "receipt-file": record}
    ordinary_bytes, ordinary_os = setup._write_bytes, setup.os
    ordinary_json = setup._write_json
    held = tmp_path / "held-directory"
    before = []
    active = []
    states = []
    reached = []
    failed_receipt = []
    calls_after_swap = []

    def resolve(label, action):
        if active and active[-1] and label == edge:
            reached.append(True)
        if active and active[-1] and label == edge and len(reached) == occurrence and not before:
            target.parent.rename(held)
            target.parent.mkdir()
            target.write_bytes(b'{"theme":"replacement"}')
            before.append((snapshot(held), snapshot(target.parent), snapshot(Path(os.environ["G6_HOME"]))))

        def invoke(*a, **kw):
            if before:
                calls_after_swap.append(label)
            return action(*a, **kw)

        return invoke

    class Stream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            self.stream.__enter__()
            return self

        def __exit__(self, *a):
            return self.stream.__exit__(*a)

        def __getattr__(self, name):
            action = getattr(self.stream, name)
            if name in ("write", "flush"):
                return resolve(name, action)
            return action

    class OS:
        def __getattr__(self, name):
            action = getattr(ordinary_os, name)
            labels = {"open": "create", "fsync": "sync", "replace": "replace"}
            if name in labels:
                return resolve(labels[name], action)
            if name == "fdopen":
                def fdopen(*a, **kw):
                    stream = action(*a, **kw)
                    return Stream(stream) if active and active[-1] else stream
                return fdopen
            return action

    def write(path, data, **kw):
        active.append((path == selected.get(boundary) and (operation != "rollback" or failed_receipt))
                      or (path == journal and states and states[-1] == boundary))
        try:
            return ordinary_bytes(path, data, **kw)
        finally:
            active.pop()

    def write_json(path, value):
        if operation == "rollback" and path == record and not failed_receipt:
            failed_receipt.append(True)
            raise OSError("synthetic receipt failure requests rollback")
        states.append(value.get("state") if path == journal and isinstance(value, dict) else None)
        try:
            return ordinary_json(path, value)
        finally:
            states.pop()

    said = []
    with monkeypatch.context() as patch:
        patch.setattr(setup, "_write_bytes", write)
        patch.setattr(setup, "_write_json", write_json)
        patch.setattr(setup, "os", OS())
        if operation == "remove":
            assert setup.remove_statusline(said.append) == 2, said
        elif operation == "migration":
            assert not setup.recover_statusline(said.append), said
        else:
            setup.statusline(args("--statusline"), lambda _: "no", said.append)
    assert before, "mutation boundary was not exercised"
    assert "G6_E_STATUSLINE_DIRECTORY_CHANGED" in " ".join(said), said
    assert not calls_after_swap, calls_after_swap
    assert snapshot(held) == before[0][0]
    assert snapshot(target.parent) == before[0][1]
    assert snapshot(Path(os.environ["G6_HOME"])) == before[0][2]


@pytest.mark.parametrize("entry", ["setup", "recover", "remove"])
@pytest.mark.parametrize("edge", [None, "receipt", "source_removed", "backup_removed"])
def test_legacy_spelling_migrates_and_recovers(monkeypatch, entry, edge):
    target, original = seed()
    source = spelling_receipt(target, original)
    installed = target.read_bytes()
    record = setup._statusline_record(target)[0]
    ordinary_write, ordinary_unlink = setup._write_json, Path.unlink

    class Interrupted(BaseException):
        pass

    def write(path, value):
        ordinary_write(path, value)
        if edge == "receipt" and path == record:
            raise Interrupted()

    def unlink(path, *a, **kw):
        ordinary_unlink(path, *a, **kw)
        if ((edge == "source_removed" and path == source)
                or (edge == "backup_removed" and path == source.with_suffix(".backup.json"))):
            raise Interrupted()

    def run():
        said = []
        if entry == "setup":
            assert setup.main(args("--statusline"), ask=lambda _: "no", say=said.append) == 0, said
        elif entry == "remove":
            assert setup.remove_statusline(said.append) == 0, said
        else:
            assert setup.recover_statusline(said.append), said

    monkeypatch.setattr(setup, "STEPS", ())
    if edge is not None:
        with monkeypatch.context() as patch:
            patch.setattr(setup, "_write_json", write)
            patch.setattr(Path, "unlink", unlink)
            with pytest.raises(Interrupted):
                run()
        assert target.read_bytes() == installed
    run()
    assert not any(p.exists() for p in (source, source.with_suffix(".backup.json"), source.with_suffix(".generation")))
    if entry != "remove":
        assert target.read_bytes() == installed
        saved = json.loads(record.read_bytes())
        assert saved["identity"] == list(locks.directory_identity(target))
        assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(target.read_bytes()) == json.loads(original)
    assert not list(target.parent.glob(".g6-settings-*"))


def test_install_remove_control():
    target, original = seed()
    install()
    assert setup.recover_statusline(lambda _: None)
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(target.read_bytes()) == json.loads(original)


def test_aborted_old_install_cannot_own_replacement(monkeypatch, tmp_path):
    target, _ = seed()
    ordinary = setup._statusline_begin
    held = tmp_path / "held-directory"
    snapshots = []
    newer = b'{"statusLine":{"type":"command","command":"echo newer user command"},"theme":"newer"}'

    def replace_before_begin(path, **fields):
        path.parent.rename(held)
        path.parent.mkdir()
        (held / "settings.json").rename(path)
        snapshots.append((snapshot(held), snapshot(path.parent)))
        return ordinary(path, **fields)

    said = []
    with monkeypatch.context() as patch:
        patch.setattr(setup, "_statusline_begin", replace_before_begin)
        setup.statusline(args("--statusline"), lambda _: "no", said.append)
    assert snapshots
    assert "G6_E_STATUSLINE_DIRECTORY_CHANGED" in " ".join(said), said
    assert snapshot(held) == snapshots[0][0]
    assert snapshot(target.parent) == snapshots[0][1]
    # A fresh operation identifies and locks the replacement independently.
    target.write_bytes(newer)
    install()
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(target.read_bytes()) == json.loads(newer)
