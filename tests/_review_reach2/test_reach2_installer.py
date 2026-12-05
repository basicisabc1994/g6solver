# Review 2 of "Codex reach, parts A and B" (4d0fb9b4): the receipt and removal (R-F1) and doctor's record check.
# Every test uses a temporary home, a temporary CODEX_HOME and a temporary G6_HOME; nothing reads the person's own.
# Names: test_finding_* fail on this commit for the stated reason; test_control_* pass and guard the fixture.
import json
import os
import random
import time
from pathlib import Path

import pytest

from g6.cli import doctor, hook_install, setup
from g6.harness import codex_hooks

FOREIGN = b'{\r\n "description" : "my hooks",\r\n "hooks": {"Stop": [ { "hooks": [{"type":"command", "command":"echo mine"}]} ]}\r\n}\r\n'
OTHER = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "other-python -P -m g6 stop", "timeout": 7}]}],
                   "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "other-python -P -m g6 prompt",
                                                    "timeout": 8}]}]}}


@pytest.fixture(autouse=True)
def homes(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".codex").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    return home


@pytest.fixture
def target(homes):
    return homes / ".codex" / "hooks.json"


def offer(*, remove=False, answer="yes", ask=None):
    said = []
    wrote = setup.codex_hooks(ask or (lambda _: answer), said.append, remove=remove)
    return wrote, "\n".join(said)


def groups(target, config):
    parsed = hook_install.document(target.read_bytes()).get("hooks", {})
    return [one for event, entries in config["hooks"].items() for one in entries if one in parsed.get(event, [])]


# --- R2-1: setting a stale receipt aside compares the receipt's access time --------------------------------------

def _stale(target):
    target.write_bytes(FOREIGN)
    assert offer()[0]
    receipt = hook_install._receipt(target)
    target.write_bytes(FOREIGN)            # the person undoes G6's write by hand: the receipt no longer matches
    return receipt


def test_control_a_stale_receipt_is_set_aside_on_a_yes(target):
    receipt = _stale(target)
    wrote, text = offer()
    assert wrote and "no longer matches" in text and str(receipt) in text, text.splitlines()[-1]
    assert json.loads(receipt.read_bytes())["installed_sha256"]


def test_finding_r2_1a_reading_the_receipt_is_a_change_that_refuses_the_set_aside(target):
    """offer() takes receipt.lstat() BEFORE it reads the receipt (hook_install.py 265, read at 269) and compares a fresh
    lstat after the yes (338). stat_result equality includes the integer st_atime. Any reader that moves only the
    access time (an indexer, a backup, or G6's own read on a file system that records access) makes setup refuse the
    set-aside with 'its installation receipt changed while setup waited': no content, mode or identity changed."""
    receipt = _stale(target)
    before = receipt.stat()

    def ask(_):
        os.utime(receipt, ns=(before.st_atime_ns + 3 * 86400 * 10**9, before.st_mtime_ns))   # access time only
        return "yes"
    wrote, text = offer(ask=ask)
    # LEAD NOTE 2026-12-01 (ruling R2-1): the set-aside now succeeds, and a successful set-aside writes a new receipt,
    # so its modification time moves; only the receipt's presence is checked here.
    assert receipt.read_bytes()
    assert wrote, text.splitlines()[-1]


@pytest.mark.skipif(os.name != "nt", reason="observes NTFS last-access updates on this computer")
def test_finding_r2_1b_a_receipt_last_read_days_ago_is_never_set_aside_where_access_times_are_kept(target):
    """The same with nothing but G6 touching the receipt: its access time is three days old (the receipt was written
    days ago). On a volume that keeps last-access times (this computer: fsutil says 'System Managed, Last Access Time
    Updates ENABLED'; Linux relatime updates on the first read after a write), G6's own read at 269 moves st_atime and
    the comparison at 338 refuses."""
    receipt = _stale(target)
    status = receipt.stat()
    os.utime(receipt, ns=(status.st_atime_ns - 3 * 86400 * 10**9, status.st_mtime_ns))
    time.sleep(0.05)
    wrote, text = offer()
    assert wrote, text.splitlines()[-1]


def test_control_a_stale_receipt_rewritten_while_the_person_answers_is_left_to_its_writer(target):
    """Kills mutant M05 (the receipt-change guard at 338 removed); no lane or review-1 test reaches that guard."""
    receipt = _stale(target)
    other = b'{"before": null, "installed_sha256": "another writer"}\n'

    def ask(_):
        receipt.write_bytes(other)
        return "yes"
    wrote, text = offer(ask=ask)
    assert not wrote and receipt.read_bytes() == other and target.read_bytes() == FOREIGN
    assert "its installation receipt changed while setup waited" in text


def test_control_doctor_says_unreadable_when_the_hooks_name_is_a_folder(target):
    """Kills mutant M11 (peek swallowing every OSError): R-F3 says peek gives None only for a missing file. The lane
    test replaces peek, so peek's own rule is held by no lane test."""
    target.mkdir()
    check = doctor._codex_hook()
    assert "unreadable or malformed" in check.detail, check.detail


# --- R2-2: a set-aside receipt's own entries are forgotten -------------------------------------------------------

def test_control_removal_after_an_edit_takes_out_g6s_entries(target):
    target.write_bytes(FOREIGN)
    assert offer()[0]
    target.write_bytes(target.read_bytes() + b"\n")
    wrote, text = offer(remove=True)
    assert wrote and not groups(target, codex_hooks.configuration())


def test_finding_r2_2_after_an_edit_and_a_new_python_g6s_older_entries_can_never_be_removed(target, monkeypatch):
    """D-4 adds the receipt's `hooks` so that 'after a Python upgrade plus any edit' G6 can still remove its older
    entries. But setting a stale receipt aside (R-F1 point 3) deletes it and the new receipt records only the current
    configuration; the older entries stay in the file and in the new receipt's `before`. A later removal restores
    `before` (older entries included) or subtracts only the new configuration: G6's older hook commands stay for good."""
    older = codex_hooks.configuration()
    target.write_bytes(FOREIGN)
    assert offer()[0]
    target.write_bytes(target.read_bytes() + b"\n")          # any edit: the receipt no longer matches
    monkeypatch.setattr(codex_hooks, "configuration", lambda: OTHER)   # a new Python / G6 install
    wrote, text = offer()
    assert wrote and "no longer matches" in text
    wrote, text = offer(remove=True)
    assert wrote and "were removed from" in text
    assert groups(target, older) == [], ("G6's older hook commands remain after removal:\n"
                                         + target.read_text(encoding="utf-8"))


# --- R2-3: removal compares by Python equality, so 30.0 is 30 ---------------------------------------------------

def _person_copy(timeout_text):
    own = codex_hooks.configuration()["hooks"]["Stop"][0]
    command = own["hooks"][0]["command"]
    group = ('{"hooks": [{"type": "command", "command": ' + json.dumps(command) + ', "timeout": ' + timeout_text + '}]}')
    return ('{\n "hooks": {"Stop": [' + group + ', {"hooks": [{"type": "command", "command": "echo mine"}]}]}\n}\n').encode()


def test_control_a_group_with_another_key_is_not_g6s(target):
    own = codex_hooks.configuration()["hooks"]["Stop"][0]
    data = ('{"hooks": {"Stop": [' + json.dumps({**own, "matcher": "x"}) + ']}}').encode()
    target.write_bytes(data)
    wrote, text = offer(remove=True)
    assert not wrote and target.read_bytes() == data and "none of G6's hook commands" in text


def test_finding_r2_3_a_group_whose_timeout_is_written_as_a_float_is_removed_as_g6s(target):
    """The person's own group with `"timeout": 420.0` (or `4.2e2`) is not G6's text, and a strict reader (Codex's u64
    field) does not read it as G6's integer either. subtract() compares parsed values with Python ==, where
    420.0 == 420, and removes it (merge likewise treats it as G6's installed entry)."""
    timeout = codex_hooks.configuration()["hooks"]["Stop"][0]["hooks"][0]["timeout"]
    data = _person_copy(f"{timeout}.0")
    target.write_bytes(data)
    wrote, text = offer(remove=True)
    assert target.read_bytes() == data, "removed the person's float-timeout group:\n" + text.splitlines()[-1]


# --- R2-4 (control): subtract over many shapes keeps every other byte and leaves valid JSON -----------------------

def _pad(rng):
    return rng.choice(["", " ", "\t", "\n", "\r\n", " \r\n  "])


def test_control_subtract_keeps_every_other_element_byte_for_byte():
    own = codex_hooks.configuration()["hooks"]
    rng = random.Random(4242)
    for _ in range(300):
        doc, expected, kept_texts = {}, {}, []
        for event in rng.sample(["Stop", "UserPromptSubmit", "PreToolUse"], rng.randrange(1, 4)):
            items = []
            for _ in range(rng.randrange(0, 5)):
                if rng.random() < 0.4 and event in own:
                    items.append((own[event][0], True))
                else:
                    person = {"hooks": [{"type": "command", "command": f"echo {rng.random()}"}]}
                    if rng.random() < 0.2 and event in own:     # a G6 group nested inside the person's: not G6's
                        person["nested"] = own[event][0]
                    items.append((person, False))
            texts = [json.dumps(value, indent=rng.choice([None, 1])) for value, _ in items]
            doc[event] = "[" + _pad(rng) + ("," + _pad(rng)).join(t + _pad(rng) for t in texts) + "]"
            expected[event] = [value for value, mine in items if not mine]
            kept_texts += [t for t, (_, mine) in zip(texts, items) if not mine]
        text = "{" + _pad(rng) + '"hooks"' + _pad(rng) + ":" + "{" + ",".join(
            json.dumps(e) + _pad(rng) + ":" + _pad(rng) + a for e, a in doc.items()) + "}" + _pad(rng) + "}\n"
        data = text.encode()
        after, removed = hook_install.subtract(data, own)
        parsed = hook_install.document(after)["hooks"]
        assert parsed == expected, text
        rest = iter(data)
        assert all(any(old == new for new in rest) for old in after)
        decoded = after.decode()
        assert all(t in decoded for t in kept_texts)


# --- R2-5 (control): doctor tolerates a refused record path ---------------------------------------------------

@pytest.mark.skipif(os.name != "nt", reason="junction")
def test_control_doctor_with_a_setup_folder_linked_out_of_g6_home_is_information(tmp_path):
    import _winapi
    outside, g6 = tmp_path / "outside", tmp_path / "g6"
    outside.mkdir()
    g6.mkdir()
    (outside / "codex.json").write_text("{}", encoding="utf-8")
    _winapi.CreateJunction(str(outside), str(g6 / "setup"))
    try:
        assert doctor._codex_hook().status == "ok"
    finally:
        os.rmdir(g6 / "setup")
