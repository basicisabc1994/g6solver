# SPDX-License-Identifier: Apache-2.0
"""Repair 3: staging distinguishes landed installs; invalid allowances name their file."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from g6.cli import setup


ORIGINAL = b'{"statusLine":{"type":"command","command":"echo original"},"foreign":1.0}'
OTHER_SAVE = b'{"profiles":{"claude":"claude","other":"keep"},"writer":"other"}\n'


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for name, child in (("G6_HOME", "state"), ("CLAUDE_CONFIG_DIR", "config"),
                        ("CODEX_HOME", "client"), ("HOME", "home"), ("USERPROFILE", "home")):
        folder = tmp_path / child
        folder.mkdir(exist_ok=True)
        monkeypatch.setenv(name, str(folder))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")


def install(*, requested=True):
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    messages = []
    setup.statusline(parser.parse_args(["--statusline"] if requested else []), lambda _: "no", messages.append)
    return " ".join(messages)


def seed():
    target = setup._claude_settings()
    target.write_bytes(ORIGINAL)
    return target


def allowance():
    return Path(os.environ["G6_HOME"]) / "allowances/settings.json"


def evidence(target):
    record, _ = setup._statusline_record(target)
    backup, journal = setup._statusline_files(target)
    return record, backup, journal


class Crash(BaseException):
    """Leave the install journal for recovery instead of caught-error rollback."""


def crash_install(monkeypatch, target, *, landed):
    ordinary = os.replace

    def replace(source, destination):
        if Path(destination) == target:
            if landed:
                ordinary(source, destination)
            raise Crash
        return ordinary(source, destination)

    with monkeypatch.context() as fault:
        fault.setattr(os, "replace", replace)
        with pytest.raises(Crash):
            install()
    assert json.loads(evidence(target)[2].read_bytes())["state"] == "ready"
    assert (target.read_bytes() != ORIGINAL) == landed


def recover_at(door):
    if door == "install":
        text = install(requested=False)
        return not text or "already removed" in text, text
    if door == "doctor":
        from g6.cli import doctor
        from g6.core import keys
        with ExitStack() as stack:
            for name in ("_python", "_package", "_home", "_sqlite", "_keys", "_model",
                         "_isolation", "_names", "_codex_hook", "_patch_review"):
                stack.enter_context(patch.object(doctor, name,
                                                 lambda *a, **kw: doctor.Check("fixture", "ok", "fixture")))
            for name in ("_extras", "_components"):
                stack.enter_context(patch.object(doctor, name, lambda: []))
            stack.enter_context(patch.object(doctor, "_confined_git", lambda: None))
            stack.enter_context(patch.object(keys, "read", lambda: {}))
            check = next(c for c in doctor.run_checks(env={}) if c.name == "status line")
        return check.status == "ok", check.detail + " " + check.fix
    messages = []
    ok = setup.remove_statusline(messages.append) == 0 if door == "remove" else setup.recover_statusline(messages.append)
    return ok, " ".join(messages)


@pytest.mark.parametrize("door", ("recover", "doctor", "remove", "install"))
@pytest.mark.parametrize("other_save", (False, True))
def test_ready_landed_hand_restore_is_final(monkeypatch, door, other_save):
    target = seed()
    crash_install(monkeypatch, target, landed=True)
    entry = json.loads(evidence(target)[2].read_bytes())
    assert not setup._statusline_stage(target, entry).exists()
    target.write_bytes(ORIGINAL)
    if other_save:
        allowance().write_bytes(OTHER_SAVE)
    saved = allowance().read_bytes()
    stamp = target.stat().st_mtime_ns
    for _ in range(2):
        ok, diagnostic = recover_at(door)
        assert ok, diagnostic
    assert target.read_bytes() == ORIGINAL and target.stat().st_mtime_ns == stamp
    assert allowance().read_bytes() == saved
    assert not any(path.exists() for path in evidence(target))


def test_ready_unlanded_keeps_staging_and_rolls_back(monkeypatch):
    target = seed()
    prior = b'{"profiles":{"other":"keep"}}\n'
    allowance().parent.mkdir(parents=True)
    allowance().write_bytes(prior)
    crash_install(monkeypatch, target, landed=False)
    entry = json.loads(evidence(target)[2].read_bytes())
    stage = setup._statusline_stage(target, entry)
    assert stage.is_file(), "ready without a landed change must retain its staging evidence"
    staged = json.loads(stage.read_bytes())
    assert "g6._allowance.statusline" in staged["statusLine"]["command"]
    assert setup.recover_statusline([].append)
    assert target.read_bytes() == ORIGINAL and allowance().read_bytes() == prior
    assert not stage.exists() and not any(path.exists() for path in evidence(target))


def test_ready_intent_already_has_filled_staging(monkeypatch):
    target = seed()
    journal = evidence(target)[2]
    ordinary = os.replace

    def replace(source, destination):
        result = ordinary(source, destination)
        if Path(destination) == journal:
            entry = json.loads(journal.read_bytes())
            if entry["state"] == "ready":
                stage = setup._statusline_stage(target, entry)
                assert stage.is_file(), "ready was published before staging existed"
                staged = json.loads(stage.read_bytes())
                assert "g6._allowance.statusline" in staged["statusLine"]["command"]
                assert target.read_bytes() == ORIGINAL
                raise Crash
        return result

    with monkeypatch.context() as fault:
        fault.setattr(os, "replace", replace)
        with pytest.raises(Crash):
            install()
    assert setup.recover_statusline([].append)
    assert target.read_bytes() == ORIGINAL and not allowance().exists()
    assert not any(path.exists() for path in evidence(target))


@pytest.mark.parametrize("content", (b'{"profiles":NaN}', b'[]', b'{"profiles":',
                                     b'{"profiles":"\xff"}', b'{"profiles":{}} // comment',
                                     b'{"profiles":[]}'),
                         ids=("nan", "array", "truncated", "invalid-utf8", "comment", "not-an-object"))
def test_invalid_allowance_names_its_file_and_step(content):
    target = seed()
    allowance().parent.mkdir(parents=True)
    allowance().write_bytes(content)
    diagnostic = install()
    assert "G6_E_STATUSLINE_" in diagnostic and "nothing was changed" in diagnostic
    assert "Edit $G6_HOME/allowances/settings.json by hand" in diagnostic
    assert "Edit statusLine in" not in diagnostic
    assert target.read_bytes() == ORIGINAL and allowance().read_bytes() == content
    assert not any(path.exists() for path in evidence(target))
