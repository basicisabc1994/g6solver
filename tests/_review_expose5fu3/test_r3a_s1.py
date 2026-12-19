"""Review 3a (S1): EX5R2-2 for evidence that is not a live receipt.

EX5R2-2: a missing record with evidence, reached through any spelling, loads
as "missing" (LIBRARY_CORRUPT), and save_state never recreates it.

`_initial_absence` (library.py:299-316) counts `_observed_state_paths` and
`_receipt_floors` as evidence, but only for `_entry_aliases(path)`, and
`_entry_aliases` (library.py:460-484) joins only spellings with a live
`_receipt_entries` value. An observation without a receipt (an unreadable
record that a door inspected) therefore stays with its own spelling.

Setup: an unreadable record at bk/backup.json is inspected by load_state
through one spelling (observed, never receipted). A junction alias -> bk is
made with `mklink /J`. The record is deleted. Every door, through either
spelling, must answer LIBRARY_CORRUPT and must not write the file.
Rows where observe == access are controls.
"""
import os
import subprocess

import pytest

from support_fu2 import CORRUPT, allow_files, blocked, call, setup, summary  # noqa: F401

pytestmark = [pytest.mark.timeout(120),
              pytest.mark.skipif(os.name != "nt", reason="Windows junctions are required")]


def mklink_junction(link, target):
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                          capture_output=True, text=True)
    assert done.returncode == 0 and os.path.isdir(link), (done.returncode, done.stdout, done.stderr)


def spelling(which):
    return "bk/backup.json" if which == "held" else "alias/backup.json"


@pytest.mark.parametrize("door", ["load_state", "save_state"])
@pytest.mark.parametrize("access", ["held", "junction"])
@pytest.mark.parametrize("observe", ["held", "junction"])
def test_observed_only_missing_record_is_missing_through_any_spelling(
        monkeypatch, setup, tmp_path, observe, access, door):
    server, _, _ = setup
    (tmp_path / "bk").mkdir()
    allow_files(monkeypatch, server, tmp_path)
    record = tmp_path / "bk" / "backup.json"
    record.write_text("{not json", encoding="utf-8")
    mklink_junction(tmp_path / "alias", tmp_path / "bk")
    try:
        first = call(monkeypatch, server, "load_state", {"path": spelling(observe)})
        assert "escaped" not in first and first.get("completion_state") == "blocked-escalated", summary(first)
        library = server._library
        observed_key = library._state_key(str(tmp_path / spelling(observe)))
        # Precondition: observed-only evidence (no live receipt on any spelling).
        assert observed_key in library._observed_state_paths
        assert not any(entry is not None for entry in library._receipt_entries.values())
        record.unlink()
        reply = call(monkeypatch, server, door, {"path": spelling(access)})
        try:
            blocked(reply, CORRUPT)
        finally:
            assert not record.exists(), ("the missing record was recreated", summary(reply))
    finally:
        os.rmdir(tmp_path / "alias")
