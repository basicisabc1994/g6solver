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
    # LEAD NOTE 2026-12-10 (wimp A r3c): Windows refuses renaming a directory that holds G6's open staging handle:
    if os.name == "nt" and (operation, boundary, occurrence, edge) in OPEN_STAGE_CASES:
        pytest.skip("Windows refuses renaming a directory that holds G6's open staging handle")
    exercise_mutation(monkeypatch, tmp_path, operation, boundary, occurrence, edge)


OPEN_STAGE_CASES = [(operation, boundary, 1, edge)
                    for operation, boundary in (("install", "settings"), ("remove", "remove-settings-file"),
                                                ("rollback", "rollback-settings-file"))
                    for edge in ("write", "flush", "sync")]


# LEAD NOTE 2026-12-10 (wimp A fu2 r1): test_windows_open_staging_handle_refuses_directory_rename
# is RETIRED. It asserted that Windows refuses renaming the Claude settings directory while G6
# holds its staging file open there. Since F3, G6 stages in G6_HOME/tmp/statusline, so no G6
# handle pins the Claude directory and the OS refusal it relied on is gone by design. Outcome
# mapping (each retired node -> the node that now carries its outcome):
#
# | retired node [operation-boundary-1-edge], edge in write/flush/sync | outcome it protected                 | carried by                                                                                   |
# |---------------------------------------------------------------------|--------------------------------------|----------------------------------------------------------------------------------------------|
# | [install-settings-1-*]                (3)                           | no staged user JSON in Claude config  | tests/_review_wimpfua3/test_adversarial.py::test_nothing_staged_in_claude_config[install]    |
# | [remove-remove-settings-file-1-*]     (3)                           | no staged user JSON in Claude config  | tests/_review_wimpfua3/test_adversarial.py::test_nothing_staged_in_claude_config[remove]     |
# | [rollback-rollback-settings-file-1-*] (3)                           | no staged user JSON in Claude config  | tests/_review_wimpfua3/test_adversarial.py::test_nothing_staged_in_claude_config[install]    |
# |                                                                     | (rollback stages through the same     | (install drives the shared _write_bytes staging path)                                        |
# |                                                                     | _write_bytes path as install)         |                                                                                              |
# | all 9                                                               | a directory replaced while G6 builds  | tests/_review_wimpfua3/test_adversarial.py::test_replacement_during_build_cannot_inherit_transaction |
# |                                                                     | or replaces never receives G6's write | and test_replacement_after_begin_cannot_be_claimed (final-replace cases) below               |
# | all 9, same boundaries                                              | changed identity at the open-staging  | test_changed_identity_at_open_staging_mutation (same OPEN_STAGE_CASES, kept)                  |
# |                                                                     | mutation refuses and writes nothing   |                                                                                              |
#
# Revert proof (ops x-worktree, mutants of abef4232): staging back in the Claude directory makes
# both test_nothing_staged_in_claude_config nodes fail; dropping the starting-identity checks
# makes test_replacement_during_build_cannot_inherit_transaction fail.


@pytest.mark.parametrize("operation,boundary,occurrence,edge", OPEN_STAGE_CASES)
def test_changed_identity_at_open_staging_mutation(
        monkeypatch, tmp_path, operation, boundary, occurrence, edge):
    exercise_mutation(monkeypatch, tmp_path, operation, boundary, occurrence, edge, mode="identity")


def exercise_mutation(monkeypatch, tmp_path, operation, boundary, occurrence, edge, *, mode="swap"):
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
    ordinary_identity = locks._directory_identity
    held = tmp_path / "held-directory"
    replacement = tmp_path / "replacement-directory"
    if mode != "swap":
        replacement.mkdir()
        (replacement / "settings.json").write_bytes(
            b'{"statusLine":{"type":"command","command":"echo independent"},"theme":"replacement"}')
    replacement_before = snapshot(replacement) if mode != "swap" else None
    changed_identity = ordinary_identity(replacement) if mode == "identity" else None
    before = []
    active = []
    states = []
    reached = []
    failed_receipt = []
    calls_after_swap = []
    refused = []
    destinations = []
    streams = []

    def resolve(label, action):
        if active and active[-1] and label == edge:
            reached.append(True)
        if active and active[-1] and label == edge and len(reached) == occurrence and not before:
            if mode == "os-refusal" and not refused:
                assert any(not stream.closed for stream in streams), "G6's staging handle must still be open"
                try:
                    target.parent.rename(held)
                except PermissionError as exc:
                    assert exc.winerror in (5, 32), exc
                    refused.append(exc)
                    raise
                pytest.fail("Windows allowed a rename with G6's staging handle open")
            elif mode == "identity":
                before.append((snapshot(target.parent), replacement_before, snapshot(Path(os.environ["G6_HOME"]))))
            elif mode == "swap":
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
                    if active and active[-1]:
                        streams.append(stream)
                    return Stream(stream) if active and active[-1] else stream
                return fdopen
            return action

    def write(path, data, **kw):
        destinations.append(path)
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
        if mode == "identity":
            patch.setattr(locks, "_directory_identity", lambda path:
                          changed_identity if before and path == target.parent else ordinary_identity(path))
        if operation == "remove":
            assert setup.remove_statusline(said.append) == 2, said
        elif operation == "migration":
            assert not setup.recover_statusline(said.append), said
        else:
            setup.statusline(args("--statusline"), lambda _: "no", said.append)
    if mode == "os-refusal":
        assert refused, "Windows open staging handle boundary was not exercised"
        assert not held.exists()
        assert snapshot(replacement) == replacement_before
        state = Path(os.environ["G6_HOME"])
        assert all(path.is_relative_to(target.parent) or path.is_relative_to(state) for path in destinations)
        diagnostic = " ".join(said)
        assert "Traceback" not in diagnostic, said
        assert "G6_E_STATUSLINE_" in diagnostic, said
        return
    assert before, "mutation boundary was not exercised"
    assert "G6_E_STATUSLINE_DIRECTORY_CHANGED" in " ".join(said), said
    # LEAD NOTE 2026-12-10 (wimp A fu2 r1, F4): the refusal names its cause; "G6 stopped writing" replaces "unknown".
    assert "G6 stopped writing" in " ".join(said), said
    assert not calls_after_swap, calls_after_swap
    assert snapshot(target.parent if mode == "identity" else held) == before[0][0]
    assert snapshot(replacement if mode == "identity" else target.parent) == before[0][1]
    assert snapshot(Path(os.environ["G6_HOME"])) == before[0][2]
    if mode == "identity":
        replacement_is_independent(monkeypatch, replacement / "settings.json")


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
    # LEAD NOTE 2026-12-10 (wimp A r3c): item 4 aborts at begin; the replacement installs after the abort.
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
    # LEAD NOTE 2026-12-10 (wimp A fu2 r1, F4): the refusal names its cause; "G6 stopped writing" replaces "unknown".
    assert "G6 stopped writing" in " ".join(said), said
    assert snapshot(held) == snapshots[0][0]
    assert snapshot(target.parent) == snapshots[0][1]
    # A fresh operation identifies and locks the replacement independently.
    target.write_bytes(newer)
    install()
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(target.read_bytes()) == json.loads(newer)


def replacement_is_independent(monkeypatch, target):
    """Foreign evidence cannot claim, recover or retire this directory."""
    from g6.cli import doctor
    from g6.core import keys

    original = target.read_bytes()
    before = snapshot(target.parent)
    identity = list(locks.directory_identity(target))
    key = locks.identity_key(identity)
    evidence = Path(os.environ["G6_HOME"]) / "setup" / "statusline"
    saved = snapshot(evidence)
    assert not any(name.startswith(key) for name in saved), saved.keys()

    def no_claim(value):
        if isinstance(value, dict):
            assert value.get("identity") != identity, value
            for child in value.values():
                no_claim(child)
        elif isinstance(value, list):
            for child in value:
                no_claim(child)

    for name, payload in saved.items():
        if name.endswith(".json") and not name.endswith(".backup.json"):
            no_claim(json.loads(payload))

    with monkeypatch.context() as patch:
        patch.setenv("CLAUDE_CONFIG_DIR", str(target.parent))
        said = []
        assert setup.recover_statusline(said.append), said
        assert snapshot(target.parent) == before
        # Keep doctor's real status-line recovery, isolating unrelated probes.
        for name in ("_python", "_package", "_home", "_sqlite", "_keys", "_model", "_isolation",
                     "_components", "_names", "_codex_hook", "_patch_review"):
            patch.setattr(doctor, name, lambda *a, **kw: doctor.Check("unrelated", "ok", "fixture"))
        patch.setattr(doctor, "_extras", lambda: [])
        patch.setattr(doctor, "_components", lambda: [])  # run_checks unpacks it as a list
        patch.setattr(doctor, "_confined_git", lambda: None)
        patch.setattr(keys, "read", lambda: {})
        health = next(check for check in doctor.run_checks(env={}) if check.name == "status line")
        assert health.status == "ok", health.detail
        assert snapshot(target.parent) == before
        assert snapshot(evidence) == saved
        install()
        record = setup._statusline_record(target)[0]
        assert json.loads(record.read_bytes())["identity"] == identity
        assert setup.remove_statusline(said.append) == 0, said
        assert json.loads(target.read_bytes()) == json.loads(original)
        assert not list(target.parent.glob(".g6-settings-*"))
    for name, payload in saved.items():
        assert (evidence / name).read_bytes() == payload


@pytest.mark.parametrize("operation", ["install", "remove"])
@pytest.mark.parametrize("step", ["staging-write", "journal-write", "final-replace"])
def test_replacement_after_begin_cannot_be_claimed(monkeypatch, tmp_path, operation, step):
    """Removing a last-moment identity guard would corrupt the replacement."""
    target, _ = seed()
    if operation == "remove":
        install()
    _, journal = setup._statusline_files(target)
    ordinary_begin, ordinary_bytes, ordinary_os = setup._statusline_begin, setup._write_bytes, setup.os
    held = tmp_path / "held-directory"
    begun, before, active = [], [], []

    def begin(path, **fields):
        entry = ordinary_begin(path, **fields)
        begun.append(entry.copy())
        return entry

    def swap():
        assert begun, "replacement must follow a successful begin"
        assert journal.exists(), "begin must have durably prepared the old journal"
        target.parent.rename(held)
        target.parent.mkdir()
        target.write_bytes(b'{"statusLine":{"type":"command","command":"echo newer original"},"theme":"newer"}')
        (target.parent / "sentinel.bin").write_bytes(b"replacement sentinel\x00\xff")
        before.append((snapshot(held), snapshot(target.parent), snapshot(Path(os.environ["G6_HOME"]))))

    def write(path, data, **kw):
        if begun and not before and ((step == "staging-write" and path == target)
                                     or (step == "journal-write" and path == journal)):
            swap()
        active.append(path == target)
        try:
            return ordinary_bytes(path, data, **kw)
        finally:
            active.pop()

    class OS:
        def __getattr__(self, name):
            action = getattr(ordinary_os, name)
            # Resolve the callable before _statusline_mutate checks identity;
            # the real staging handle is already closed at final replacement.
            if (name == "replace" and step == "final-replace" and active and active[-1] and not before):
                swap()
            return action

    said = []
    with monkeypatch.context() as patch:
        patch.setattr(setup, "_statusline_begin", begin)
        patch.setattr(setup, "_write_bytes", write)
        patch.setattr(setup, "os", OS())
        if operation == "remove":
            assert setup.remove_statusline(said.append) == 2, said
        else:
            setup.statusline(args("--statusline"), lambda _: "no", said.append)
    assert begun and before, f"post-begin {step} boundary was not exercised"
    assert "G6_E_STATUSLINE_DIRECTORY_CHANGED" in " ".join(said), said
    assert "unknown" in " ".join(said), said
    assert snapshot(held) == before[0][0]
    assert snapshot(target.parent) == before[0][1]
    assert snapshot(Path(os.environ["G6_HOME"])) == before[0][2]
    assert set(before[0][1]) == {"settings.json", "sentinel.bin"}
    replacement_is_independent(monkeypatch, target)
