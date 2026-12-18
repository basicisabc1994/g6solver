"""Review 3b (S4): the server's own doors with other spellings of the held entry.

The doors pass keys that may already be normalised (server.py:254, 416,
528-556, 616, 1352). Lead S4: does every door give one treatment to every
spelling of the held entry? Spellings without links: case, backslashes,
dot segments, and the 8.3 short name of the parent folder (skipped when the
volume makes none).

Setup: save_state writes longfolder_review/backup.json. Then the record is
either changed at the same generation (EX5R2-1: LIBRARY_CORRUPT) or deleted
(EX5R2-2: LIBRARY_CORRUPT, and never recreated). load_state and save_state
are then run through each spelling.
"""
import ctypes
import json
import os

import pytest

from support_fu2 import CORRUPT, allow_files, blocked, call, setup, summary  # noqa: F401

pytestmark = pytest.mark.timeout(120)
FOLDER = "longfolder_review"


def short_folder(root):
    buffer = ctypes.create_unicode_buffer(32768)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(root / FOLDER), buffer, len(buffer))
    name = os.path.basename(buffer.value) if n else ""
    if not name or name.lower() == FOLDER:
        pytest.skip("the volume made no 8.3 name")
    return name


def spelling(root, which):
    if which == "case":
        return FOLDER.upper() + "/BACKUP.JSON"
    if which == "backslash":
        return FOLDER + "\\backup.json"
    if which == "dots":
        return "./" + FOLDER + "/../" + FOLDER + "/./backup.json"
    return short_folder(root) + "/backup.json"


@pytest.mark.skipif(os.name != "nt", reason="Windows spellings")
@pytest.mark.parametrize("door", ["load_state", "save_state"])
@pytest.mark.parametrize("event", ["changed", "deleted"])
@pytest.mark.parametrize("which", ["case", "backslash", "dots", "short"])
def test_every_spelling_of_held_entry_gets_one_treatment(monkeypatch, setup, tmp_path, which, event, door):
    server, _, _ = setup
    (tmp_path / FOLDER).mkdir()
    allow_files(monkeypatch, server, tmp_path)
    record = tmp_path / FOLDER / "backup.json"
    other = spelling(tmp_path, which)
    first = call(monkeypatch, server, "save_state", {"path": FOLDER + "/backup.json"})
    assert first.get("saved") == FOLDER + "/backup.json", summary(first)
    if event == "changed":
        state = json.loads(record.read_text(encoding="utf-8"))
        state["library"]["mu"] = 0.5123
        record.write_text(json.dumps(state), encoding="utf-8")
        before = record.read_bytes()
    else:
        record.unlink()
        before = None
    reply = call(monkeypatch, server, door, {"path": other})
    try:
        blocked(reply, CORRUPT)
    finally:
        now = record.read_bytes() if record.exists() else None
        assert now == before, ("the record was rewritten or recreated", summary(reply))
