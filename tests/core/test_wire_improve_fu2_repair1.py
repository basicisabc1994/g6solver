# SPDX-License-Identifier: Apache-2.0
"""Status-line refusals preserve ownership, directory identity and private staging."""
import argparse
import json
import os
from pathlib import Path

import pytest

from g6.cli import setup
from g6.cli import _statusline_lock as locks
from g6.core import refusals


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
    target.write_bytes(b'{"statusLine":{"type":"command","command":"echo original"},"theme":"dark"}')
    return target


def install():
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    messages = []
    setup.statusline(parser.parse_args(["--statusline"]), lambda _: "no", messages.append)
    return " ".join(messages)


def run(operation):
    if operation == "install":
        return install()
    messages = []
    if operation == "remove":
        setup.remove_statusline(messages.append)
    else:
        setup.recover_statusline(messages.append)
    return " ".join(messages)


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and p.suffix != ".lock"}


@pytest.mark.parametrize("operation", ["install", "remove", "recover"])
def test_contention_has_busy_code_and_retry_hint(operation):
    target = seed()
    assert "now wraps" in install()
    before = target.read_bytes()
    state = Path(os.environ["G6_HOME"])
    with locks.settings_lock(target):
        evidence = snapshot(state)
        diagnostic = run(operation)
        assert "G6_E_STATUSLINE_BUSY" in diagnostic
        assert "lock is busy" in diagnostic.lower()
        assert "retry" in diagnostic.lower()
        assert "G6_E_STATUSLINE_IO" not in diagnostic
        assert "unknown" not in diagnostic.lower()
        assert target.read_bytes() == before
        assert snapshot(state) == evidence
    assert refusals.layer("G6_E_STATUSLINE_BUSY").fix_by == "retry"


def test_builder_refuses_replaced_directory_without_writes(monkeypatch, tmp_path):
    from g6._allowance import statusline

    target = seed()
    ordinary = statusline.preview
    snapshots = []
    retired = tmp_path / "retired"
    state = Path(os.environ["G6_HOME"])

    def preview(*args, **kwargs):
        made = ordinary(*args, **kwargs)
        target.parent.rename(retired)
        target.parent.mkdir()
        (retired / target.name).rename(target)
        snapshots.append((snapshot(retired), snapshot(target.parent), snapshot(state)))
        return made

    monkeypatch.setattr(statusline, "preview", preview)
    diagnostic = install()
    assert snapshots
    assert (snapshot(retired), snapshot(target.parent), snapshot(state)) == snapshots[0]
    assert "G6_E_STATUSLINE_DIRECTORY_CHANGED" in diagnostic
    assert "directory was replaced" in diagnostic
    assert "nothing was changed" in diagnostic
    assert "unknown" not in diagnostic.lower()


@pytest.mark.parametrize("operation", ["install", "remove"])
def test_settings_stage_is_only_under_g6_home(monkeypatch, operation):
    target = seed()
    if operation == "remove":
        assert "now wraps" in install()
    ordinary = os.replace
    sources = []

    def replace(source, destination):
        if Path(destination) == target:
            sources.append(Path(source))
            assert Path(source).exists()
            assert Path(source).is_relative_to(Path(os.environ["G6_HOME"]))
            assert not Path(source).is_relative_to(target.parent)
        return ordinary(source, destination)

    monkeypatch.setattr(os, "replace", replace)
    run(operation)
    assert len(sources) == 1
    assert not sources[0].exists()


@pytest.mark.parametrize("operation,cause,phrase", [
    (operation, cause, phrase)
    for operation in ("install", "remove", "recover")
    for cause, phrase in (("changed", "settings changed since read"), ("unmanaged", "not managed by G6"))
] + [("remove", "directory", "directory was replaced")])
def test_prewrite_refusal_names_cause(monkeypatch, tmp_path, operation, cause, phrase):
    target = seed()
    assert "now wraps" in install()
    if cause == "changed":
        value = json.loads(target.read_bytes())
        value["statusLine"]["command"] = "echo edited"
        target.write_bytes(json.dumps(value).encode())
    elif cause == "unmanaged":
        setup._statusline_record(target)[0].unlink()
        setup._statusline_files(target)[1].unlink()
    else:
        # Pause before the first journal mutation, with the real lock held.
        ordinary = setup._statusline_begin

        def begin(path, **fields):
            path.parent.rename(tmp_path / "retired")
            path.parent.mkdir()
            path.write_bytes(original)
            return ordinary(path, **fields)

        monkeypatch.setattr(setup, "_statusline_begin", begin)
    original = target.read_bytes()
    state = Path(os.environ["G6_HOME"])
    evidence = snapshot(state)
    diagnostic = run(operation)
    assert phrase in diagnostic
    assert "nothing was changed" in diagnostic
    assert "unknown" not in diagnostic.lower()
    assert target.read_bytes() == original
    assert snapshot(state) == evidence


def test_huge_exponent_normalization_refuses_as_unmanaged():
    value = setup._json_loads("1e" + "9" * 4400)
    with pytest.raises(ValueError, match="G6_E_STATUSLINE_UNMANAGED"):
        setup._canonical_json(value)


@pytest.mark.parametrize("left,right", [("1e+00012", "1e12"), ("10e-1", "1.0"),
                                       ("1e" + "0" * 4400 + "12", "1e12")])
def test_bounded_exponents_still_compare_exactly(left, right):
    assert setup._json_same(setup._json_loads(left), setup._json_loads(right))


@pytest.mark.parametrize("location", ["owned", "unowned"])
def test_huge_exponent_never_blocks_removing_unchanged_owned_entry(location):
    target = seed()
    token = b"1e" + b"9" * 4400
    if location == "owned":
        target.write_bytes(target.read_bytes().replace(b'"echo original"', b'"echo original","padding":' + token))
    assert "now wraps" in install()
    if location == "unowned":
        target.write_bytes(b'{"userNumber":' + token + b"," + target.read_bytes()[1:])
    else:
        # Receipt ordering must not affect equality of retained opaque tokens.
        value = setup._json_loads(target.read_bytes())
        value["statusLine"] = dict(reversed(list(value["statusLine"].items())))
        target.write_bytes(setup._json_bytes(value))
    messages = []
    assert setup.remove_statusline(messages.append) == 0, messages
    restored = target.read_bytes()
    assert token in restored
    assert b"g6._allowance.statusline" not in restored
    assert setup._json_loads(restored)["statusLine"]["command"] == "echo original"


def test_edited_huge_owned_number_refuses_as_unmanaged():
    target = seed()
    target.write_bytes(target.read_bytes().replace(b'"echo original"', b'"echo original","padding":1.0'))
    assert "now wraps" in install()
    import re
    changed = re.sub(rb'"padding"\s*:\s*1\.0', b'"padding": 1e' + b"9" * 4400, target.read_bytes())
    target.write_bytes(changed)
    assert b"1e" + b"9" * 4400 in target.read_bytes()
    messages = []
    assert setup.remove_statusline(messages.append) == 2
    assert "G6_E_STATUSLINE_UNMANAGED" in " ".join(messages)
    assert target.read_bytes() == changed


def test_overlapping_home_refuses_staging_inside_config(monkeypatch):
    target = seed()
    before = target.read_bytes()
    monkeypatch.setenv("G6_HOME", str(target.parent / "state"))
    diagnostic = install()
    assert "G6_E_STATUSLINE_UNMANAGED" in diagnostic
    assert "temporary directory is inside" in diagnostic
    assert target.read_bytes() == before
    assert not list(target.parent.rglob(".g6-settings-*"))
