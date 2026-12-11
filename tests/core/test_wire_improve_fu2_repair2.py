# SPDX-License-Identifier: Apache-2.0
"""Repair 2: ownership-only recovery, stable refusals and complete rollback."""
import argparse
import errno
import json
import os
from pathlib import Path

import pytest

from g6.cli import setup
from g6.cli import _statusline_lock as locks


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch, isolated_claude_config_dir, isolated_codex_home, no_real_host_program):
    for name, child in (("HOME", "home"), ("USERPROFILE", "home"), ("G6_HOME", "state"),
                        ("CLAUDE_CONFIG_DIR", "config"), ("CODEX_HOME", "client")):
        folder = tmp_path / child
        folder.mkdir(exist_ok=True)
        monkeypatch.setenv(name, str(folder))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, "C:" + r"\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")


def seed():
    target = setup._claude_settings()
    target.write_bytes(b'{"statusLine":{"type":"command","command":"echo original","opaque":1.0},"n":1.0}')
    return target


def install():
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    messages = []
    setup.statusline(parser.parse_args(["--statusline"]), lambda _: "no", messages.append)
    return " ".join(messages)


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and p.suffix != ".lock"}


def pending_remove(target):
    """A real removal journal plus its named stage at the replacement boundary."""
    assert "now wraps" in install()
    with locks.settings_lock(target):
        _, saved, _ = setup._statusline_saved(target)
        seen = setup._read(target)
        restored = setup._json_bytes(setup._statusline_restore(setup._json_loads(seen[2]), saved["original"]))
        entry = setup._statusline_begin(target, operation="remove", state="remove_settings",
                                        before_digest=setup._bytes_digest(restored),
                                        before_data=setup._statusline_encoded(restored),
                                        installed=saved["installed"], installed_digest=setup._bytes_digest(seen[2]))
        stage = setup._statusline_stage(target, entry)
        stage.write_bytes(restored)
    return stage


def _strict_constant(name):
    raise ValueError("non-standard JSON constant " + name)


_AS_TEXT = dict(parse_int=str, parse_float=str, parse_constant=str)


@pytest.mark.parametrize("number", [b"1e9999999", b"[1e9999999]", b'{"v":1e9999999}'])
def test_recovery_preserves_unowned_opaque_numbers(number):
    # Comparing the whole restored object numerically wrongly rejects this save.
    # Lead note 2026-12-11: "byte-exact" means every number token is kept
    # verbatim (never re-formatted or converted) and the parsed structure is
    # unchanged; whitespace may change. The builder's byte-substring check of
    # the whole nested value missed only re-indentation.
    target = seed()
    stage = pending_remove(target)
    import re
    target.write_bytes(re.sub(rb'"n"\s*:\s*1\.0', lambda _: b'"n": ' + number, target.read_bytes()))
    assert number in target.read_bytes()
    messages = []
    assert setup.recover_statusline(messages.append), messages
    after = target.read_bytes()
    assert b"1e9999999" in after
    expected = b'{"statusLine":{"type":"command","command":"echo original","opaque":1.0},"n":' + number + b"}"
    assert json.loads(after, **_AS_TEXT) == json.loads(expected, **_AS_TEXT)
    json.loads(after, parse_constant=_strict_constant)
    assert b'"command": "echo original"' in after
    assert not stage.exists()


def test_numeric_ownership_refusal_keeps_named_stage():
    target = seed()
    stage = pending_remove(target)
    import re
    target.write_bytes(re.sub(rb'"opaque"\s*:\s*1\.0', b'"opaque": 1e9999999', target.read_bytes()))
    assert b"1e9999999" in target.read_bytes()
    state = Path(os.environ["G6_HOME"])
    before = snapshot(state), target.read_bytes()
    messages = []
    assert not setup.recover_statusline(messages.append)
    assert "G6_E_STATUSLINE_CHANGED" in " ".join(messages)
    assert (snapshot(state), target.read_bytes()) == before
    assert stage.exists()


@pytest.mark.parametrize("operation", ["install", "remove", "recover"])
def test_changed_owned_opaque_number_has_manual_step(operation):
    target = seed()
    assert "now wraps" in install()
    import re
    target.write_bytes(re.sub(rb'"opaque"\s*:\s*1\.0', b'"opaque": 1e9999999', target.read_bytes()))
    assert b"1e9999999" in target.read_bytes()
    before = snapshot(Path(os.environ["G6_HOME"])), target.read_bytes()
    messages = []
    if operation == "install":
        messages.append(install())
    elif operation == "remove":
        assert setup.remove_statusline(messages.append) == 2
    else:
        assert not setup.recover_statusline(messages.append)
    diagnostic = " ".join(messages)
    assert "G6_E_STATUSLINE_CHANGED" in diagnostic
    assert "G6_E_STATUSLINE_UNMANAGED" in diagnostic
    assert "Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand" in diagnostic
    assert (snapshot(Path(os.environ["G6_HOME"])), target.read_bytes()) == before


def test_unreadable_identity_after_preview_stops_writing(monkeypatch):
    from g6._allowance import statusline

    target = seed()
    ordinary = statusline.preview

    def preview(*args, **kwargs):
        made = ordinary(*args, **kwargs)

        def unreadable(directory):
            raise OSError("injected identity query failure")

        monkeypatch.setattr(locks, "_directory_identity", unreadable)
        return made

    monkeypatch.setattr(statusline, "preview", preview)
    before = target.read_bytes(), snapshot(Path(os.environ["G6_HOME"]))
    diagnostic = install()
    assert "G6_E_STATUSLINE_DIRECTORY_CHANGED" in diagnostic
    assert "G6 stopped writing" in diagnostic
    assert (target.read_bytes(), snapshot(Path(os.environ["G6_HOME"]))) == before


@pytest.mark.parametrize("where", ["stage", "records"])
def test_resolution_os_error_keeps_io_code(monkeypatch, where):
    target = seed()
    state = Path(os.environ["G6_HOME"])
    ordinary = Path.resolve

    def resolve(path, *args, **kwargs):
        if ((where == "stage" and path == state / "tmp/statusline")
                or (where == "records" and path.parent == state / "setup/statusline")):
            raise PermissionError(errno.EACCES, "injected path query failure")
        return ordinary(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", resolve)
    before = snapshot(state), target.read_bytes()
    diagnostic = install()
    assert "G6_E_STATUSLINE_IO" in diagnostic
    assert (snapshot(state), target.read_bytes()) == before


def test_escaping_stage_refusal_has_statusline_code(monkeypatch):
    from g6.core.storage import PathRefused

    target = seed()
    ordinary = setup._statusline_temp

    def outside():
        raise PathRefused("state path escapes G6_HOME", outside=True)

    monkeypatch.setattr(setup, "_statusline_temp", outside)
    before = target.read_bytes()
    diagnostic = install()
    assert "G6_E_STATUSLINE_UNMANAGED" in diagnostic
    assert target.read_bytes() == before
    monkeypatch.setattr(setup, "_statusline_temp", ordinary)


@pytest.mark.parametrize("prior", [False, True])
def test_cross_device_rollback_restores_prior_files(monkeypatch, prior):
    target = seed()
    state = Path(os.environ["G6_HOME"])
    if prior:
        record, _ = setup._statusline_record(target)
        record.parent.mkdir(parents=True)
        record.with_suffix(".generation").write_bytes(b'"previous epoch"\n')
        record.with_suffix(".backup.json").write_bytes(b"previous backup\n")
        allowance = state / "allowances/settings.json"
        allowance.parent.mkdir()
        allowance.write_bytes(b'{ "profiles": {"other": "keep"}, "n": 1e9999999 }\n')
    ordinary = os.replace

    def replace(source, destination):
        if Path(destination) == target:
            raise OSError(errno.EXDEV, "injected cross-device refusal")
        return ordinary(source, destination)

    monkeypatch.setattr(os, "replace", replace)
    before = snapshot(state), target.read_bytes()
    diagnostic = install()
    assert "G6_E_STATUSLINE_IO" in diagnostic
    assert (snapshot(state), target.read_bytes()) == before


def test_interrupted_ancillary_restore_recovers_prior_generation(monkeypatch):
    target = seed()
    state = Path(os.environ["G6_HOME"])
    record, _ = setup._statusline_record(target)
    record.parent.mkdir(parents=True)
    epoch = record.with_suffix(".generation")
    epoch.write_bytes(b'"prior epoch"\n')
    allowance = state / "allowances/settings.json"
    allowance.parent.mkdir()
    prior_allowance = b'{ "profiles": {"other": "keep"} }\n'
    allowance.write_bytes(prior_allowance)
    before = snapshot(state), target.read_bytes()
    ordinary_replace, ordinary_write = os.replace, setup._write_bytes

    class Interrupted(BaseException):
        pass

    def replace(source, destination):
        if Path(destination) == target:
            raise OSError(errno.EXDEV, "injected cross-device refusal")
        return ordinary_replace(source, destination)

    def write(path, data, **kwargs):
        if path == allowance and data == prior_allowance:
            raise Interrupted()
        return ordinary_write(path, data, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(os, "replace", replace)
        fault.setattr(setup, "_write_bytes", write)
        with pytest.raises(Interrupted):
            install()
    assert setup._statusline_files(target)[1].exists()
    messages = []
    assert setup.recover_statusline(messages.append), messages
    assert (snapshot(state), target.read_bytes()) == before


def test_failed_rollback_lists_remaining_files(monkeypatch):
    target = seed()
    state = Path(os.environ["G6_HOME"])
    allowance = state / "allowances/settings.json"
    ordinary_replace, ordinary_unlink = os.replace, Path.unlink

    def replace(source, destination):
        if Path(destination) == target:
            raise OSError(errno.EXDEV, "injected cross-device refusal")
        return ordinary_replace(source, destination)

    def unlink(path, *args, **kwargs):
        if path == allowance:
            raise PermissionError(errno.EACCES, "injected rollback deletion failure")
        return ordinary_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(Path, "unlink", unlink)
    diagnostic = install()
    record, _ = setup._statusline_record(target)
    journal = setup._statusline_files(target)[1]
    assert "rollback failed" in diagnostic
    assert "Files still differing from the prior state:" in diagnostic
    assert "$G6_HOME/allowances/settings.json" in diagnostic
    assert record.with_suffix(".generation").name in diagnostic
    assert journal.name in diagnostic
    assert allowance.exists() and record.with_suffix(".generation").exists() and journal.exists()
    assert b'"command":"echo original"' in target.read_bytes()
