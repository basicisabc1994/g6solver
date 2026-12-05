# Review 4 of "Codex reach, parts A and B" (9cb2eb42): the R3-1 repair (restore the set-aside receipt on a failed write).
# Every test uses a temporary home, a temporary CODEX_HOME and a temporary G6_HOME; nothing reads the person's own.
# Names: test_finding_* fail on this commit for the stated reason; test_control_* pass and guard the fixture.
import errno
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
    monkeypatch.setenv("G6_CLAUDE", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_CODEX", r"C:\nonexistent\g6-no-host.exe")
    assert codex_hooks.hook_path() == home / ".codex" / "hooks.json"
    assert str(tmp_path) in str(hook_install._receipt(home / ".codex" / "hooks.json"))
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
    receipt = hook_install._receipt(target)
    return receipt, receipt.read_bytes(), target.read_bytes()


class Faults:
    """Count os.open calls on the receipt path; fail chosen ones; optionally fail os.replace onto the hooks file."""

    def __init__(self, monkeypatch, receipt, target):
        self.receipt, self.target = receipt, target
        self.open_failures = {}            # call number (1-based, receipt path only) -> exception
        self.partial_on = None             # call number whose stream writes half its bytes, then raises ENOSPC
        self.replace_fails = False
        self.opens, self.partial_fds, self.calls = 0, set(), []
        real_open, real_fdopen, real_replace = os.open, os.fdopen, os.replace

        def fake_open(path, flags, mode=0o777, *a, **k):
            if Path(path) == receipt:
                self.opens += 1
                self.calls.append((flags, mode))
                if self.opens in self.open_failures:
                    raise self.open_failures[self.opens]
                fd = real_open(path, flags, mode, *a, **k)
                if self.opens == self.partial_on:
                    self.partial_fds.add(fd)
                return fd
            return real_open(path, flags, mode, *a, **k)

        def fake_fdopen(fd, *a, **k):
            stream = real_fdopen(fd, *a, **k)
            if fd in self.partial_fds:
                self.partial_fds.discard(fd)         # fd numbers are reused: wrap this stream only
                real_write = stream.write

                def write(data):
                    real_write(data[: len(data) // 2])
                    stream.flush()
                    raise OSError(errno.ENOSPC, "fixture: no space left on the device")
                stream.write = write
            return stream

        def fake_replace(src, dst, *a, **k):
            if self.replace_fails and Path(dst) == target:
                raise PermissionError(13, "fixture: the hooks file is held open")
            return real_replace(src, dst, *a, **k)

        monkeypatch.setattr(os, "open", fake_open)
        monkeypatch.setattr(os, "fdopen", fake_fdopen)
        monkeypatch.setattr(os, "replace", fake_replace)


# --- residual risk (a): the old receipt is unlinked before the new receipt's os.open, outside the guarded try -------

def test_finding_r4_1_new_receipt_creation_failing_after_the_set_aside_loses_the_old_receipt(target, monkeypatch):
    """hook_install.offer 373 unlinks the old receipt; 374-377 (mkdir, os.open of the new receipt) sit before the try at
    378, so an OSError from os.open goes straight to the outer except at 403: no restore, no clause. The person is told
    only 'the hook edit could not finish (PermissionError)', and G6's record of OLDER's groups is gone for good."""
    receipt, old_bytes, file_bytes = _stale_with_new_python(target, monkeypatch)
    faults = Faults(monkeypatch, receipt, target)
    faults.open_failures = {1: PermissionError(13, "fixture: access denied creating the receipt")}
    wrote, text = offer()
    assert not wrote and target.read_bytes() == file_bytes, text
    last = text.splitlines()[-1]
    kept = receipt.exists() and receipt.read_bytes() == old_bytes
    assert kept or str(receipt) in last, f"old receipt kept: {kept}; the person was told: {last}"


def test_control_r4_1_receipt_write_failing_after_the_set_aside_restores_the_old_receipt(target, monkeypatch):
    """The same failure one step later (inside the try) is repaired as R3-1 ruled: the old bytes come back exactly."""
    receipt, old_bytes, file_bytes = _stale_with_new_python(target, monkeypatch)
    faults = Faults(monkeypatch, receipt, target)
    faults.replace_fails = True
    wrote, text = offer()
    last = text.splitlines()[-1]
    assert not wrote and target.read_bytes() == file_bytes
    assert receipt.read_bytes() == old_bytes and faults.opens == 2
    assert last.endswith("as it was: the hook edit could not finish (PermissionError)."), last
    faults.replace_fails = False
    wrote, _ = offer(remove=True)
    assert wrote and held(target, OLDER) == [], target.read_text(encoding="utf-8")



# --- residual risk (b): a recreate that fails partway leaves a partial receipt on disk -----------------------------

def test_finding_r4_2_a_restore_that_fails_partway_leaves_a_partial_receipt_at_the_named_path(target, monkeypatch):
    """hook_install.offer 388-392: the restore's os.open succeeds and its write fails (disk full). The except names the
    receipt ('could not be put back at R'), but the half-written file stays at R. The next setup reads it as a stale
    receipt with no record (json fails -> record {}), so OLDER's ownership is lost anyway; the line says nothing was put
    back while a file G6 itself wrote stands at that path."""
    receipt, old_bytes, file_bytes = _stale_with_new_python(target, monkeypatch)
    faults = Faults(monkeypatch, receipt, target)
    faults.replace_fails, faults.partial_on = True, 2
    wrote, text = offer()
    last = text.splitlines()[-1]
    assert not wrote and target.read_bytes() == file_bytes
    assert f"could not be put back at {receipt}." in last, last          # the ruled clause is said
    left = receipt.read_bytes() if receipt.exists() else None
    assert left in (None, old_bytes), f"left at the receipt path: {left!r} (old receipt is {len(old_bytes)} bytes)"


def test_control_r4_2_restore_failing_at_creation_says_the_clause_and_raises_the_original_error(target, monkeypatch):
    """R3-1 ruling: if recreating fails, one added clause names the receipt path, and the original error is the one
    raised (the line names PermissionError from os.replace, not the restore's FileExistsError)."""
    receipt, old_bytes, file_bytes = _stale_with_new_python(target, monkeypatch)
    faults = Faults(monkeypatch, receipt, target)
    faults.replace_fails = True
    faults.open_failures = {2: FileExistsError(17, "fixture: the name is taken")}
    wrote, text = offer()
    last = text.splitlines()[-1]
    assert not wrote and target.read_bytes() == file_bytes and not receipt.exists()
    assert last == (f"[{codex_hooks.CONFIG_ERROR}] G6 left {target} as it was: the hook edit could not finish "
                    f"(PermissionError); G6's record of its earlier entries could not be put back at {receipt}."), last


def test_control_r4_2_a_left_alone_failure_also_restores_the_old_receipt(target, monkeypatch):
    """_replace's own re-check ('it changed while setup waited') is inside the try: the old receipt comes back."""
    receipt, old_bytes, file_bytes = _stale_with_new_python(target, monkeypatch)
    real_checked = hook_install._checked
    calls = {"n": 0}

    def checked(path):
        result = real_checked(path)
        if Path(path) == target:
            calls["n"] += 1
            if calls["n"] == 4:            # offer's read, offer's re-check, _replace's two re-checks: the last one
                return None if result is None else (result[0], result[1], result[2] + b" ", result[3])
        return result
    monkeypatch.setattr(hook_install, "_checked", checked)
    wrote, text = offer()
    last = text.splitlines()[-1]
    assert not wrote and receipt.read_bytes() == old_bytes and target.read_bytes() == file_bytes
    assert last.endswith("as it was: it changed while setup waited."), last


def test_control_r4_3_a_discard_that_fails_leaves_the_new_receipt_which_still_carries_older_entries(target, monkeypatch):
    """When the new receipt cannot be discarded, the restore's O_EXCL refuses the taken name and the clause is said;
    the new receipt left there still records OLDER's groups, so a later removal takes out both generations."""
    receipt, old_bytes, file_bytes = _stale_with_new_python(target, monkeypatch)
    faults = Faults(monkeypatch, receipt, target)
    faults.replace_fails = True
    real_unlink = Path.unlink
    unlinks = {"n": 0, "on": True}

    def unlink(self, *a, **k):
        if self == receipt and unlinks["on"]:
            unlinks["n"] += 1
            if unlinks["n"] == 2:
                raise PermissionError(13, "fixture: the receipt is held open")
        return real_unlink(self, *a, **k)
    monkeypatch.setattr(Path, "unlink", unlink)
    wrote, text = offer()
    assert not wrote and "G6 could not remove its installation receipt" in text
    assert text.splitlines()[-1].endswith(f"could not be put back at {receipt}."), text.splitlines()[-1]
    record = json.loads(receipt.read_bytes())
    assert OLDER["hooks"]["Stop"][0] in record["hooks"]["Stop"], record
    faults.replace_fails, unlinks["on"] = False, False
    wrote, _ = offer(remove=True)
    assert wrote and held(target, OLDER) == [] and held(target, NEWER) == []


def test_control_r4_4_a_first_install_that_fails_leaves_no_receipt_and_says_no_clause(target, monkeypatch):
    """No receipt existed: nothing is restored (has_receipt is False), and no clause is added."""
    target.write_bytes(FOREIGN)
    monkeypatch.setattr(codex_hooks, "configuration", lambda: NEWER)
    receipt = hook_install._receipt(target)
    faults = Faults(monkeypatch, receipt, target)
    faults.replace_fails = True
    wrote, text = offer()
    assert not wrote and not receipt.exists() and faults.opens == 1 and "put back" not in text
    assert target.read_bytes() == FOREIGN


def test_control_r4_5_the_module_docstring_states_the_l1_limit_verbatim():
    doc = " ".join(hook_install.__doc__.split())
    assert ("Limit: after a stale receipt is set aside, the new receipt's `before` is the file without G6's older "
            "entries, so a later removal leaves the file without them, not as it was before G6's first install.") in doc


def test_control_r4_6_l1_is_true_a_later_rollback_leaves_the_file_without_the_older_entries(target, monkeypatch):
    receipt, _, _ = _stale_with_new_python(target, monkeypatch)
    assert offer()[0]
    wrote, text = offer(remove=True)
    assert wrote and "Removal will restore these earlier bytes" in text
    assert held(target, OLDER) == [] and held(target, NEWER) == []
    assert target.read_bytes() != FOREIGN        # not as it was before G6's first install (the hooks shape differs)


def test_control_r4_2b_what_the_next_setup_does_with_the_partial_receipt(target, monkeypatch):
    """Consequence of R4-2 (observed, passing): the next setup reads the partial receipt as stale with no record, so the
    new receipt records only NEWER, and a later removal leaves OLDER's Stop group. The person was told at the failure."""
    receipt, old_bytes, file_bytes = _stale_with_new_python(target, monkeypatch)
    faults = Faults(monkeypatch, receipt, target)
    faults.replace_fails, faults.partial_on = True, 2
    assert not offer()[0]
    faults.replace_fails, faults.partial_on = False, None
    wrote, text = offer()
    # LEAD NOTE 2026-12-01 (ruling R4-2): the failed restore now removes its partial file, so the next setup finds no
    # receipt (it does not read a stale one); it records NEWER only, and a later removal still leaves OLDER's Stop group.
    assert wrote and "no longer matches" not in text, text
    assert json.loads(receipt.read_bytes())["hooks"] == NEWER["hooks"]
    target.write_bytes(target.read_bytes() + b"\n")
    wrote, _ = offer(remove=True)
    assert wrote and held(target, NEWER) == [] and held(target, OLDER) == [OLDER["hooks"]["Stop"][0]]

def test_control_r4_7_the_restore_creates_exclusively_with_mode_0600(target, monkeypatch):
    """R3-1 ruling: the old receipt is recreated with O_EXCL and mode 0o600 (checked as arguments: this account is
    Windows-only, where the mode bits are not observable)."""
    receipt, old_bytes, _ = _stale_with_new_python(target, monkeypatch)
    faults = Faults(monkeypatch, receipt, target)
    faults.replace_fails = True
    assert not offer()[0] and receipt.read_bytes() == old_bytes
    assert len(faults.calls) == 2
    flags, mode = faults.calls[1]
    assert flags & os.O_EXCL and flags & os.O_CREAT and flags & os.O_WRONLY and mode == 0o600, (flags, oct(mode))