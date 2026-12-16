# SPDX-License-Identifier: Apache-2.0
"""Repair 2: accepted owned depth and landed-install retirement stay manageable."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from g6.cli import setup


ORIGINAL = b'{"statusLine":{"type":"command","command":"echo original"},"foreign":1.0}'
SAVED_ALLOWANCE = b'{"profiles":{"other":"keep","claude":"claude"},"saved_by":"another writer"}\n'
DOORS = ("recover", "doctor", "remove", "install")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for name, child in (("G6_HOME", "state"), ("CLAUDE_CONFIG_DIR", "config"),
                        ("CODEX_HOME", "client"), ("HOME", "home"), ("USERPROFILE", "home")):
        folder = tmp_path / child
        folder.mkdir(exist_ok=True)
        monkeypatch.setenv(name, str(folder))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")


def install(*, requested=True):
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    messages = []
    setup.statusline(parser.parse_args(["--statusline"] if requested else []), lambda _: "no", messages.append)
    return " ".join(messages)


def door(name, *, hand_restored=False):
    if name == "install":
        text = install(requested=not hand_restored)
        return ("already removed" if hand_restored else "already installed") in text, text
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
    messages = []
    ok = setup.remove_statusline(messages.append) == 0 if name == "remove" else setup.recover_statusline(messages.append)
    return ok, " ".join(messages)


def seed(data=ORIGINAL):
    target = setup._claude_settings()
    target.write_bytes(data)
    return target


def allowance():
    return Path(os.environ["G6_HOME"]) / "allowances/settings.json"


def evidence(target):
    record, _ = setup._statusline_record(target)
    backup, journal = setup._statusline_files(target)
    return record, backup, journal


class Crash(BaseException):
    """Stop an installer without invoking its caught-error rollback."""


def crash_after_replace(monkeypatch, target, cut, action):
    record, _, journal = evidence(target)
    ordinary = os.replace

    def replace(source, destination):
        hit = (Path(destination) == record if cut == "record" else
               Path(destination) == journal and json.loads(Path(source).read_bytes())["state"] == cut)
        result = ordinary(source, destination)
        if hit:
            raise Crash
        return result

    with monkeypatch.context() as fault:
        fault.setattr(os, "replace", replace)
        with pytest.raises(Crash):
            action()


@pytest.mark.parametrize("name", DOORS)
@pytest.mark.parametrize("hand_restored", (False, True))
def test_owned_depth_accepted_at_install_remains_manageable(name, hand_restored):
    nested = b'{"a":[' * 300 + b'1' + b']}' * 300
    original = ORIGINAL.replace(b'"command":"echo original"', b'"command":"echo original","extra":' + nested)
    target = seed(original)
    assert "now wraps" in install()
    installed = target.read_bytes()
    if hand_restored:
        target.write_bytes(original)
    ok, diagnostic = door(name, hand_restored=hand_restored)
    assert ok, diagnostic
    assert target.read_bytes() == (original if hand_restored or name == "remove" else installed)
    if hand_restored or name == "remove":
        assert not any(path.exists() for path in evidence(target))


@pytest.mark.parametrize("name", DOORS)
@pytest.mark.parametrize("cut", ("receipt", "record"))
def test_landed_install_hand_restore_retires_without_undoing_another_save(monkeypatch, name, cut):
    target = seed()
    crash_after_replace(monkeypatch, target, cut, install)
    assert target.read_bytes() != ORIGINAL
    assert json.loads(evidence(target)[2].read_bytes())["state"] == "receipt"
    target.write_bytes(ORIGINAL)
    allowance().write_bytes(SAVED_ALLOWANCE)
    stamp = target.stat().st_mtime_ns
    ok, diagnostic = door(name, hand_restored=True)
    assert ok, diagnostic
    assert target.read_bytes() == ORIGINAL and target.stat().st_mtime_ns == stamp
    assert allowance().read_bytes() == SAVED_ALLOWANCE
    assert not any(path.exists() for path in evidence(target))
    assert setup.recover_statusline([].append)


@pytest.mark.parametrize("cut", ("remove_receipt", "remove_backup", "remove_journal"))
def test_landed_hand_restore_retirement_crash_keeps_later_allowance_save(monkeypatch, cut):
    target = seed()
    crash_after_replace(monkeypatch, target, "receipt", install)
    target.write_bytes(ORIGINAL)
    crash_after_replace(monkeypatch, target, cut, lambda: setup.recover_statusline([].append))
    allowance().write_bytes(SAVED_ALLOWANCE)
    messages = []
    for _ in range(2):
        assert setup.recover_statusline(messages.append), " ".join(messages)
    assert target.read_bytes() == ORIGINAL
    assert allowance().read_bytes() == SAVED_ALLOWANCE
    assert not any(path.exists() for path in evidence(target))


@pytest.mark.parametrize("cut", ("prepared", "allowances", "stage", "ready"))
def test_install_interrupted_before_settings_write_still_rolls_back(monkeypatch, cut):
    target = seed()
    prior = b'{"profiles":{"other":"keep"}}\n'
    allowance().parent.mkdir(parents=True)
    allowance().write_bytes(prior)
    crash_after_replace(monkeypatch, target, cut, install)
    assert target.read_bytes() == ORIGINAL
    messages = []
    assert setup.recover_statusline(messages.append), " ".join(messages)
    assert target.read_bytes() == ORIGINAL
    assert allowance().read_bytes() == prior
    assert not any(path.exists() for path in evidence(target))


def test_allowance_depth_refusal_names_allowance_step_and_exact_depth():
    target = seed()
    data = b'{"profiles":{},"extra":' + b'[' * 6000 + b'0' + b']' * 6000 + b'}'
    with pytest.raises(RecursionError):
        json.loads(data)
    allowance().parent.mkdir(parents=True)
    allowance().write_bytes(data)
    diagnostic = install()
    assert "G6_E_STATUSLINE_" in diagnostic and "nesting depth 6001 " in diagnostic
    assert "$G6_HOME/allowances/settings.json" in diagnostic
    assert "Edit statusLine in" not in diagnostic
    assert target.read_bytes() == ORIGINAL and allowance().read_bytes() == data
    assert not any(path.exists() for path in evidence(target))
