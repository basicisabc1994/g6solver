# SPDX-License-Identifier: Apache-2.0
"""Follow-up repair 2: keep the causes and wording of named recovery refusals."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from g6.skills import install


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")


def test_naming_a_recovery_refusal_keeps_the_original_cause(tmp_path, monkeypatch):
    target = tmp_path / "skills" / "mine"
    pending = tmp_path / "state" / "skill-installs" / ("0" * 64 + ".pending")
    error = OSError(f"{install.RECOVERY}: recorded staging tree is missing")

    def refuse(*args):
        raise error

    monkeypatch.setattr(install, "_recover", refuse)
    with pytest.raises(OSError) as caught:
        install._recover_named(target, pending, pending.with_suffix(".json"), "d", "skill/mine")
    assert str(caught.value).startswith(
        f"{install.RECOVERY}: recorded staging tree is missing Journal: {pending}.")
    assert caught.value.__cause__ is error


def test_invalid_transaction_destination_keeps_its_wording_and_cause(tmp_path):
    root = tmp_path / "state" / "skill-installs"
    root.mkdir(parents=True)
    destination = os.path.normcase(str(tmp_path / "other" / "a\x00b"))
    pending = root / (hashlib.sha256(destination.encode("utf-8")).hexdigest() + ".pending")
    journal = {"after": {"destination": destination, "skill_id": "skill/mine"}}
    install._save(pending, journal)
    before = pending.read_bytes()
    target = tmp_path / "skills" / "mine"

    with pytest.raises(OSError) as caught:
        install.recover_installs(target)
    assert str(caught.value).startswith(
        f"{install.RECOVERY}: invalid transaction destination Journal: {pending}.")
    assert isinstance(caught.value.__cause__, ValueError)
    assert pending.read_bytes() == before
    assert not target.exists()
