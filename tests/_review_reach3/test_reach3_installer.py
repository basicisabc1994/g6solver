# Review 3 of "Codex reach, parts A and B" (973346f5): the receipt set-aside (R2-1, R2-2), exact groups (R2-3).
# Every test uses a temporary home, a temporary CODEX_HOME and a temporary G6_HOME; nothing reads the person's own.
# Names: test_finding_* fail on this commit for the stated reason; test_control_* pass and guard the fixture.
import json
import os
from pathlib import Path

import pytest

from g6.cli import hook_install, setup
from g6.harness import codex_hooks

FOREIGN = b'{\r\n "description" : "my hooks",\r\n "hooks": {"Stop": [ { "hooks": [{"type":"command", "command":"echo mine"}]} ]}\r\n}\r\n'


def _group(command, timeout):
    return {"hooks": [{"type": "command", "command": command, "timeout": timeout}]}


OLDER = {"hooks": {"Stop": [_group("old-python -P -m g6 stop", 5)],
                   "UserPromptSubmit": [_group("shared-python -P -m g6 prompt", 6)]}}
NEWER = {"hooks": {"Stop": [_group("new-python -P -m g6 stop", 5)],
                   "UserPromptSubmit": [_group("shared-python -P -m g6 prompt", 6)]}}


@pytest.fixture(autouse=True)
def homes(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".codex").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    assert codex_hooks.hook_path() == home / ".codex" / "hooks.json"
    return home


@pytest.fixture
def target(homes):
    return homes / ".codex" / "hooks.json"


def offer(*, remove=False, answer="yes"):
    said = []
    wrote = setup.codex_hooks(lambda _: answer, said.append, remove=remove)
    return wrote, "\n".join(said)


def held(target, config):
    parsed = hook_install.document(target.read_bytes()).get("hooks", {}) if target.exists() else {}
    return [one for event, entries in config["hooks"].items() for one in entries if one in parsed.get(event, [])]


def _stale_with_new_python(target, monkeypatch):
    """Install OLDER over the person's file, edit the file (the receipt no longer matches), switch to NEWER."""
    target.write_bytes(FOREIGN)
    monkeypatch.setattr(codex_hooks, "configuration", lambda: OLDER)
    assert offer()[0]
    target.write_bytes(target.read_bytes() + b"\n")
    monkeypatch.setattr(codex_hooks, "configuration", lambda: NEWER)
    return hook_install._receipt(target)


# --- R3-1: a set-aside whose write fails deletes the old receipt, and with it G6's ownership of its older entries ---

def test_control_a_set_aside_that_succeeds_lets_removal_take_out_both_generations(target, monkeypatch):
    _stale_with_new_python(target, monkeypatch)
    wrote, text = offer()
    assert wrote and "no longer matches" in text
    target.write_bytes(target.read_bytes() + b"\n")          # another edit: removal by matching groups
    wrote, text = offer(remove=True)
    assert wrote and held(target, OLDER) == [] and held(target, NEWER) == [], target.read_text(encoding="utf-8")


def test_finding_r3_1_a_set_aside_whose_write_fails_loses_g6s_older_entries_for_good(target, monkeypatch):
    """hook_install.offer 365-369 unlinks the old receipt on the yes, before the new receipt is written and before
    _replace. When the write then fails (here os.replace of the hooks file raises PermissionError, as a file held open
    by an editor or scanner does on Windows), the except at 379-381 discards the NEW receipt, and the person is told
    'G6 left ... as it was'. But the old receipt, the only record that OLDER's groups (still in the file) are G6's, is
    gone. Removal then matches only the current configuration: 'none of G6's hook commands are in it', and OLDER's
    Stop group stays for good (the dead end D-4 and R2-2 were ruled to close)."""
    receipt = _stale_with_new_python(target, monkeypatch)
    real_replace = os.replace

    def replace(src, dst, *a, **k):
        if Path(dst) == target and failing:
            raise PermissionError(13, "fixture: the hooks file is held open")
        return real_replace(src, dst, *a, **k)
    failing = True
    monkeypatch.setattr(os, "replace", replace)
    wrote, text = offer()
    assert not wrote and "as it was" in text, text.splitlines()[-1]
    failing = False
    kept = receipt.exists()
    wrote, removal = offer(remove=True)
    assert held(target, OLDER) == [], (f"old receipt kept after the failed write: {kept}; removal said: "
                                       + removal.splitlines()[-1] + "\nfile:\n" + target.read_text(encoding="utf-8"))


# --- R2-2 extras: one group shared by both generations is owned once, and a superset group is not G6's -----------

def test_control_a_group_both_generations_share_is_recorded_once(target, monkeypatch):
    receipt = _stale_with_new_python(target, monkeypatch)
    assert offer()[0]
    record = json.loads(receipt.read_bytes())
    assert record["hooks"]["UserPromptSubmit"] == NEWER["hooks"]["UserPromptSubmit"], record["hooks"]
    assert record["hooks"]["Stop"] == NEWER["hooks"]["Stop"] + OLDER["hooks"]["Stop"], record["hooks"]


def test_control_the_set_aside_rollback_restores_the_persons_bytes_without_either_generation(target, monkeypatch):
    _stale_with_new_python(target, monkeypatch)
    assert offer()[0]
    wrote, text = offer(remove=True)                         # the file matches the new write: rollback
    assert wrote and "Removal will restore these earlier bytes" in text
    assert held(target, OLDER) == [] and held(target, NEWER) == []
    parsed = hook_install.document(target.read_bytes())
    assert parsed["description"] == "my hooks" and {"hooks": [{"type": "command", "command": "echo mine"}]} in \
        parsed["hooks"]["Stop"]


def test_control_install_adds_g6s_group_beside_a_persons_superset_group(target, monkeypatch):
    """merge must not read a group with one more key as G6's (R2-3's exact-group rule in merge's direction)."""
    own = {"hooks": {"Stop": [_group("g6-python -P -m g6 stop", 5)]}}
    monkeypatch.setattr(codex_hooks, "configuration", lambda: own)
    person = {**own["hooks"]["Stop"][0], "matcher": "x"}
    target.write_bytes(json.dumps({"hooks": {"Stop": [person]}}).encode())
    wrote, text = offer()
    assert wrote and held(target, own) == own["hooks"]["Stop"], text.splitlines()[-1]


def test_control_install_adds_g6s_group_beside_a_persons_group_with_one_more_hook(target, monkeypatch):
    own = {"hooks": {"Stop": [_group("g6-python -P -m g6 stop", 5)]}}
    monkeypatch.setattr(codex_hooks, "configuration", lambda: own)
    person = {"hooks": own["hooks"]["Stop"][0]["hooks"] + [{"type": "command", "command": "echo mine"}]}
    target.write_bytes(json.dumps({"hooks": {"Stop": [person]}}).encode())
    wrote, text = offer()
    assert wrote and held(target, own) == own["hooks"]["Stop"], text.splitlines()[-1]


def test_control_nothing_to_match_with_a_receipt_says_both_lines(target):
    target.write_bytes(FOREIGN)
    assert offer()[0]
    receipt = hook_install._receipt(target)
    target.write_bytes(FOREIGN)
    wrote, text = offer(remove=True)
    assert not wrote and not receipt.exists()
    assert "found none of its hook commands" in text and "G6 removed its installation receipt" in text
