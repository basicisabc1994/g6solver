# SPDX-License-Identifier: Apache-2.0
"""Scratch creation checks at the opener and against the opened file's identity."""
import builtins
import os
from pathlib import Path

import pytest

from g6.core import storage
from g6.research import component


@pytest.fixture
def home(monkeypatch, tmp_path):
    home = tmp_path / "home"
    monkeypatch.setenv("G6_HOME", str(home))
    monkeypatch.setattr(component, "_process_start", lambda pid: 1)
    return home


def test_scratch_is_rechecked_inside_open(home, monkeypatch):
    """A path refused after entering open must never reach the OS creation."""
    entered = []
    rechecked = []
    created = []
    real_opened_inside = storage._opened_inside
    real_os_open = os.open

    def checked(root, path):
        if entered:
            rechecked.append(Path(path))
            return None  # The current opener's containment check refuses this path.
        return real_opened_inside(root, path)

    def opening(path, *args, **kwargs):
        entered.append(Path(path))
        return builtins.open(path, *args, **kwargs)

    def creating(path, *args, **kwargs):
        if Path(path).name == "ledger.jsonl":
            created.append(Path(path))
        return real_os_open(path, *args, **kwargs)

    # contained is only used during initial folder setup. The current opener
    # rechecks _opened_inside before os.open, then validates its OS descriptor.
    monkeypatch.setattr(storage, "_opened_inside", checked)
    monkeypatch.setattr(component, "open", opening, raising=False)
    monkeypatch.setattr(os, "open", creating)
    with pytest.raises(component._Refused) as refused:
        with component._ledger_file("untrusted text"):
            pytest.fail("a refused scratch path was yielded")
    assert refused.value.code == component.LEDGER_BROKEN
    assert entered
    assert rechecked == entered
    assert not created
    assert not list(home.rglob("ledger.jsonl"))


@pytest.mark.parametrize("preexisting", [False, True])
def test_opened_file_outside_home_is_refused(home, monkeypatch, tmp_path, preexisting):
    """An OS-level redirection must not write text or delete someone else's file."""
    outside = tmp_path / "outside-home"
    outside.mkdir()
    target = outside / "ledger.jsonl"
    sentinel = outside / "keep.txt"
    sentinel.write_text("keep", encoding="utf-8")
    if preexisting:
        target.write_text("existing", encoding="utf-8")
    real_open = os.open
    attempted = []

    def redirected(path, flags, *args, **kwargs):
        if Path(path).name == "ledger.jsonl":
            attempted.append(Path(path))
            return real_open(target, flags, *args, **kwargs)
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", redirected)
    with pytest.raises((component._Refused, storage.PathRefused)):
        with component._ledger_file("untrusted text"):
            pytest.fail("an outside-home file was yielded")
    assert attempted
    assert sentinel.read_text(encoding="utf-8") == "keep"
    if preexisting:
        assert target.read_text(encoding="utf-8") == "existing"
    else:
        assert not target.exists()


def test_plain_scratch_is_readable_and_cleaned(home):
    with component._ledger_file("ledger text\n") as path:
        assert path.resolve().is_relative_to(home.resolve())
        assert path.read_text(encoding="utf-8") == "ledger text\n"
    assert not path.exists()
