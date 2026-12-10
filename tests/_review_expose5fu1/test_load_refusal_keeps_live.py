"""(e)/ruling 2: a refused load must not have replaced the live library.

With no configured state file, load_state(source) publishes the decoded
source as the live library (server.py _commit_locked, reading_current) and
only then builds its reply, whose final check takes the source's sibling lock
(server.py _read_reply -> Library.saved_current -> _state_lock). When that lock
cannot be opened, as in a folder the person may read but not write, the reply
is a blocked refusal while the live library has already been replaced:
unsaved live work is gone and the reply says nothing was loaded.
Two fixtures: the lock name is a directory (no ACL), and a test-owned deny ACE
on the folder (add-file and write-data denied, read allowed), removed in finally.
"""
import json
import os

import pytest

from support_x7 import allow_files, call, export, own_write, setup, summary  # noqa: F401

pytestmark = pytest.mark.timeout(120)


def prepare(monkeypatch, server, tmp_path):
    folder = tmp_path / "ro"
    folder.mkdir()
    allow_files(monkeypatch, server, tmp_path)
    export(monkeypatch, server, "ro/backup.json")
    own_write(monkeypatch, server, 0.31)  # unsaved live work: no state file is configured
    (folder / "backup.json.lock").unlink()
    assert len(server._library.domains["toy"].records) == 41
    return folder


def check(server, reply, generation):
    live = len(server._library.domains["toy"].records)
    if reply.get("loaded"):
        return
    assert live == 41 and server._library._generation == generation, {
        "reply": summary(reply), "live_records": live,
        "generation": (generation, server._library._generation)}


def test_lock_directory(monkeypatch, setup, tmp_path):
    server, _, _ = setup
    folder = prepare(monkeypatch, server, tmp_path)
    (folder / "backup.json.lock").mkdir()
    try:
        generation = server._library._generation
        reply = call(monkeypatch, server, "load_state", {"path": "ro/backup.json"})
        check(server, reply, generation)
    finally:
        os.rmdir(folder / "backup.json.lock")


@pytest.mark.skipif(os.name != "nt", reason="Windows ACL fixture")
def test_read_only_folder(monkeypatch, setup, tmp_path):
    from acl_fixture import control_rights, deny, restore

    server, _, _ = setup
    folder = prepare(monkeypatch, server, tmp_path)
    control = control_rights()
    try:
        deny(folder, "(WD,AD)", control)
        with pytest.raises(OSError):
            open(folder / "probe.lock", "a+b").close()
        assert json.loads((folder / "backup.json").read_bytes())["generation"] == 1
        generation = server._library._generation
        reply = call(monkeypatch, server, "load_state", {"path": "ro/backup.json"})
        check(server, reply, generation)
    finally:
        restore([folder], control)
