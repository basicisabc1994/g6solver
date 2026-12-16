# SPDX-License-Identifier: Apache-2.0
"""OS refusals have a stable recovery step and never disclose filesystem paths."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re

import pytest

from g6.cli import setup
from g6.core import refusals


IO_CODE = "G6_E_STATUSLINE_IO"
OPERATOR_STEP = ("Check access to the settings directory and inspect the status-line records in "
                 "G6_HOME/setup/statusline by hand before retrying.")
# Synthetic examples only; none is opened or created.
PATH_TEXT = r"Q:\synthetic\settings.json \\fixture-server\share\settings.json /fixture/settings.json ~/fixture/settings.json"
# LEAD NOTE 2026-12-10 (wimp fu r3 step 4): the operator step names the file relative to its root, never an absolute path
ABSOLUTE_PATH = re.compile(r"[A-Za-z]:[\\/]|\\\\[^\\\s]+[\\/]|(?<![\w/~])/(?!/)")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch, isolated_claude_config_dir, isolated_codex_home, no_real_host_program):
    for name, child in (("HOME", "user"), ("USERPROFILE", "user"), ("G6_HOME", "state"),
                        ("CLAUDE_CONFIG_DIR", "claude"), ("CODEX_HOME", "codex")):
        folder = tmp_path / child
        folder.mkdir(exist_ok=True)
        monkeypatch.setenv(name, str(folder))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "user")
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, "C:" + r"\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")


def install(say):
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    setup.statusline(parser.parse_args(["--statusline"]), lambda _: "no", say)


def seed():
    target = setup._claude_settings()
    original = b'{"statusLine":{"type":"command","command":"echo original"},"theme":"dark"}'
    target.write_bytes(original)
    return target, original


def os_error():
    return OSError(13, "synthetic OS refusal: " + PATH_TEXT)


def assert_no_paths(messages):
    assert messages
    for message in messages:
        assert not ABSOLUTE_PATH.search(message), message
        assert "synthetic OS refusal" not in message, message


INSTALL_WRITES = [(name, 1) for name in (
    "prepared", "generation", "backup", "allowances", "allowances-file", "stage", "ready", "settings",
    "receipt", "receipt-file", "installed")]
REMOVE_WRITES = [("remove_settings", 1), ("remove_settings", 2), ("settings", 1),
                 ("remove_receipt", 1), ("remove_backup", 1), ("remove_journal", 1)]
ROLLBACK_WRITES = [("rollback_settings", 1), ("rollback_settings", 2), ("settings", 1),
                   ("remove_receipt", 1), ("remove_backup", 1), ("remove_journal", 1)]
WRITE_CASES = [(operation, boundary, occurrence, edge)
               for operation, boundaries in (("install", INSTALL_WRITES), ("remove", REMOVE_WRITES),
                                              ("rollback", ROLLBACK_WRITES))
               for boundary, occurrence in boundaries
               for edge in ("mkdir", "create", "write", "flush", "sync", "replace", "cleanup")]
WRITE_CASES += [(operation, boundary, occurrence, "unlink")
                for operation in ("remove", "rollback")
                for boundary, occurrence in (("unlink-stage", 1), ("unlink-stage", 2),
                                             ("unlink-receipt", 1), ("unlink-backup", 1), ("unlink-journal", 1))]
WRITE_CASES += [("remove", "unlink-stage", 3, "unlink")]


def exercise_failure(monkeypatch, operation, boundary, occurrence, edge):
    target, original = seed()
    if operation == "remove":
        messages = []
        install(messages.append)
        assert any("now wraps" in message for message in messages), messages
    record = setup._statusline_record(target)[0]
    backup, journal = setup._statusline_files(target)
    selected = {"generation": record.with_suffix(".generation"), "backup": backup, "settings": target,
                "allowances-file": Path(os.environ["G6_HOME"]) / "allowances" / "settings.json",
                "receipt-file": record}
    deletions = {"unlink-receipt": record, "unlink-backup": backup, "unlink-journal": journal}
    ordinary_bytes, ordinary_json = setup._write_bytes, setup._write_json
    ordinary_mutate, ordinary_unlink = setup._statusline_mutate, setup._statusline_unlink
    active, states, reached, failed, rollback = [], [], [], [], []

    def write(path, data, **kwargs):
        eligible = operation != "rollback" or bool(rollback)
        matches = path == selected.get(boundary) or (path == journal and states and states[-1] == boundary)
        if eligible and matches:
            reached.append(True)
        active.append(eligible and matches and len(reached) == occurrence)
        try:
            return ordinary_bytes(path, data, **kwargs)
        finally:
            active.pop()

    def write_json(path, value):
        if operation == "rollback" and path == record and not rollback:
            rollback.append(True)
            raise os_error()
        states.append(value.get("state") if path == journal and isinstance(value, dict) else None)
        try:
            return ordinary_json(path, value)
        finally:
            states.pop()

    def fail(*args, **kwargs):
        failed.append(True)
        raise os_error()

    def mutate(action, *args, **kwargs):
        label = {"mkstemp": "create", "open": "create", "fsync": "sync", "unlink": "cleanup"}.get(
            action.__name__, action.__name__)
        if active and active[-1] and not failed:
            if edge == "cleanup" and label == "replace":
                # Replacement failure leaves the real staging file to clean up.
                raise OSError("synthetic prerequisite for staging cleanup")
            if label == edge:
                return ordinary_mutate(fail, *args, **kwargs)
        return ordinary_mutate(action, *args, **kwargs)

    def unlink(path):
        matches = (path == deletions.get(boundary)
                   or (boundary == "unlink-stage" and path.name.startswith(".g6-settings-")))
        if matches:
            reached.append(True)
            if len(reached) == occurrence and not failed:
                return ordinary_mutate(fail)
        return ordinary_unlink(path)

    messages = []
    with monkeypatch.context() as patch:
        patch.setattr(setup, "_write_bytes", write)
        patch.setattr(setup, "_write_json", write_json)
        patch.setattr(setup, "_statusline_mutate", mutate)
        patch.setattr(setup, "_statusline_unlink", unlink)
        if operation == "remove":
            assert setup.remove_statusline(messages.append) == 2, messages
        else:
            install(messages.append)
    assert failed, (operation, boundary, occurrence, edge)
    return messages, target, original


@pytest.mark.parametrize("operation,boundary,occurrence,edge", WRITE_CASES)
def test_os_error_at_each_write_step(monkeypatch, operation, boundary, occurrence, edge):
    """Raw exception interpolation or a false all-clear breaks this contract."""
    messages, _, _ = exercise_failure(monkeypatch, operation, boundary, occurrence, edge)
    diagnostic = " ".join(messages)
    assert IO_CODE in diagnostic, messages
    assert OPERATOR_STEP in diagnostic, messages
    if operation == "install":
        assert "nothing was installed" in diagnostic, messages
    else:
        assert "unknown" in diagnostic, messages
        assert "nothing was changed" not in diagnostic, messages
    assert_no_paths(messages)


def test_no_message_contains_an_absolute_path(monkeypatch):
    messages, target, original = exercise_failure(monkeypatch, "install", "settings", 1, "write")
    assert_no_paths(messages)
    assert target.read_bytes() == original


@pytest.mark.parametrize("operation", ["install", "remove", "recover"])
def test_preflight_os_error_is_coded_and_masked(monkeypatch, operation):
    seed()

    def fail(*args, **kwargs):
        raise os_error()

    monkeypatch.setattr(setup, "_statusline_journal", fail)
    messages = []
    if operation == "install":
        install(messages.append)
    elif operation == "remove":
        assert setup.remove_statusline(messages.append) == 2
    else:
        assert not setup.recover_statusline(messages.append)
    diagnostic = " ".join(messages)
    assert IO_CODE in diagnostic and OPERATOR_STEP in diagnostic, messages
    assert "unknown" in diagnostic and "nothing was changed" not in diagnostic, messages
    assert_no_paths(messages)


def test_io_refusal_has_a_declared_operator_step():
    declaration = refusals.layer(IO_CODE)
    assert declaration.fix_by == "person"
    assert declaration.words == OPERATOR_STEP


@pytest.mark.parametrize("operation", ["install", "remove", "recover"])
@pytest.mark.parametrize("edge", ["read", "lock", "identity"])
def test_wrapped_os_error_keeps_a_code_and_masks_paths(monkeypatch, operation, edge):
    from g6.cli import _statusline_lock as locks

    target, original = seed()
    if operation != "install":
        install(lambda _: None)
    before = target.read_bytes()
    if edge == "read":
        ordinary_read = Path.read_bytes

        def read(path):
            if path == target:
                raise os_error()
            return ordinary_read(path)

        monkeypatch.setattr(Path, "read_bytes", read)
    elif edge == "lock":
        @contextmanager
        def lock(path, *, expected_identity=None):
            try:
                raise os_error()
            except OSError as exc:
                raise ValueError("the status-line installer lock is busy or unavailable") from exc
            yield

        monkeypatch.setattr(locks, "settings_lock", lock)
    else:
        def identity(path):
            raise os_error()

        monkeypatch.setattr(locks, "_directory_identity", identity)
    messages = []
    if operation == "install":
        install(messages.append)
    elif operation == "remove":
        assert setup.remove_statusline(messages.append) == 2
    else:
        assert not setup.recover_statusline(messages.append)
    diagnostic = " ".join(messages)
    expected = "G6_E_STATUSLINE_IDENTITY" if edge == "identity" else IO_CODE
    assert expected in diagnostic, messages
    assert "by hand before retrying." in diagnostic, messages
    assert_no_paths(messages)
    # Use the file API unaffected by the read fault to check preservation.
    with target.open("rb") as stream:
        assert stream.read() == (original if operation == "install" else before)


def test_prompt_os_error_is_reported_without_paths():
    target, original = seed()
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)

    def ask(prompt):
        raise os_error()

    messages = []
    setup.statusline(parser.parse_args([]), ask, messages.append)
    diagnostic = " ".join(messages)
    assert IO_CODE in diagnostic and OPERATOR_STEP in diagnostic, messages
    assert "nothing was installed" in diagnostic, messages
    assert_no_paths(messages)
    assert target.read_bytes() == original


def test_masked_success_and_changed_messages_preserve_the_owned_entry():
    target, original = seed()
    messages = []
    install(messages.append)
    assert_no_paths(messages)
    installed = target.read_bytes()
    changed = json.loads(installed)
    changed["statusLine"]["command"] = "echo edited"
    target.write_bytes(json.dumps(changed).encode())
    edited = target.read_bytes()
    messages = []
    assert setup.remove_statusline(messages.append) == 2
    assert "G6_E_STATUSLINE_CHANGED" in " ".join(messages)
    # LEAD NOTE 2026-12-10 (wimp fu r3 step 4): the operator step names the file relative to its root, never an absolute path
    assert "Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand." in " ".join(messages)
    assert_no_paths(messages)
    assert target.read_bytes() == edited
    target.write_bytes(installed)
    messages = []
    assert setup.remove_statusline(messages.append) == 0
    assert_no_paths(messages)
    assert json.loads(target.read_bytes()) == json.loads(original)
