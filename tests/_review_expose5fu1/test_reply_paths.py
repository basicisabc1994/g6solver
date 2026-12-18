"""(b) Replies must not carry a spelling path that the floor map holds.

The floor map itself never reaches a reply (test_no_floor_on_disk). This file
checks the remaining channel: an OS error raised while a floor-held spelling
is in use. Its text names the absolute spelling (plus ".lock"), and the
generic failure reply copies it into "error". The lock path is made a
directory (a deterministic stand-in for any OS refusal on that file).
"""
import json
import os

import pytest

from support_x7 import allow_files, call, export, floors, key, setup, summary  # noqa: F401

pytestmark = pytest.mark.timeout(120)


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from strings(item)


def assert_no_spelling(reply, spelling):
    """Decoded reply text, raw and repr-escaped (an OSError shows its filename with repr)."""
    forms = {spelling.lower(), spelling.lower().replace("\\", "\\\\"), spelling.lower().replace("\\", "/")}
    for text in strings(reply):
        for form in forms:
            assert form not in text.lower(), ("reply carries the absolute floor spelling", text[:160])


@pytest.mark.parametrize("door", ["save_state", "load_state"])
def test_os_error_reply_has_no_floor_spelling(monkeypatch, setup, tmp_path, door):
    server, _, _ = setup
    (tmp_path / "bk").mkdir()
    allow_files(monkeypatch, server, tmp_path)
    export(monkeypatch, server, "bk/backup.json")
    spelling = key(server, tmp_path / "bk" / "backup.json")
    assert spelling in floors(server) or spelling in server._library._saved_generations
    lock = tmp_path / "bk" / "backup.json.lock"
    lock.unlink()
    lock.mkdir()
    try:
        reply = call(monkeypatch, server, door, {"path": "bk/backup.json"})
        assert reply.get("completion_state") == "blocked-escalated", summary(reply)
        assert_no_spelling(reply, spelling)
    finally:
        os.rmdir(lock)
