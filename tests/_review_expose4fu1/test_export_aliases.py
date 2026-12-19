"""(a)/(e): an export whose target is the same FILE as the active state, but not the same name.

save_state is an export (ruling 2): a new generation on the named target. fu4
repair 1 redirects an export that "aliases" the active file (os.path.samefile)
to the active path for its CAS. These nodes name targets that samefile reports
as the active file but which the active file's atomic rename does not update.
"""
import json
import os

import pytest

from support_x4 import allow_files, call, setup  # noqa: F401


def own_write(monkeypatch, server):
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.31}', "objective": -0.0001})
    assert reply.get("n_records") == 41, reply


def generation(path):
    return json.loads(path.read_bytes())["generation"]


@pytest.fixture
def active(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    path = tmp_path / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(path))
    own_write(monkeypatch, server)
    assert generation(path) == 1
    return server, original, tmp_path, path


def test_export_to_hard_link_of_active_file_writes_the_named_target(monkeypatch, active):
    """backup.json is a hard link to the active file. The reply says it was saved;
    backup.json must then hold that save, and loading it back must not be a rollback."""
    server, original, folder, path = active
    backup = folder / "backup.json"
    os.link(path, backup)
    assert os.path.samefile(path, backup)
    before = path.read_bytes()
    reply = call(monkeypatch, server, "save_state", {"path": "backup.json"})
    on_disk = {"active": generation(path), "backup": generation(backup),
               "saved": reply.get("saved"), "state": reply.get("completion_state"),
               "message": (reply.get("warning_card") or {}).get("message")}
    problems = []
    if reply.get("saved") is None:
        # Ruling 2: a refusal writes nothing.
        if path.read_bytes() != before:
            problems.append("refused export wrote the active file")
    elif on_disk["backup"] < 2:
        problems.append("reported export left the named target unwritten")
    # Nobody else wrote: exporting to backup.json (now or on retry) succeeds,
    # and the named target then loads back.
    retry = call(monkeypatch, server, "save_state", {"path": "backup.json"})
    if retry.get("saved") != "backup.json":
        problems.append("retry refused: " + str(retry.get("error")))
    loaded = call(monkeypatch, server, "load_state", {"path": "backup.json"})
    if loaded.get("loaded") != "backup.json":
        problems.append("load refused: " + str(loaded.get("error")))
    assert not problems, {"problems": problems, **on_disk}


def test_control_export_to_plain_copy_of_active_file(monkeypatch, active):
    """Control: an independent copy (not the same file) exports and loads back."""
    server, original, folder, path = active
    backup = folder / "backup.json"
    backup.write_bytes(path.read_bytes())
    reply = call(monkeypatch, server, "save_state", {"path": "backup.json"})
    assert reply.get("saved") == "backup.json", reply
    assert generation(backup) >= 2
    loaded = call(monkeypatch, server, "load_state", {"path": "backup.json"})
    assert loaded.get("loaded") == "backup.json", loaded


@pytest.mark.skipif(os.name != "nt", reason="NTFS alternate data streams")
def test_export_to_alternate_stream_never_reports_an_unwritten_save(monkeypatch, active):
    """state.json:alt is a different stream (different bytes) of the active file.
    Either the export is refused, or the named stream holds the saved record."""
    server, original, folder, path = active
    before = path.read_bytes()
    reply = call(monkeypatch, server, "save_state", {"path": "state.json:alt"})
    if reply.get("saved") is None:
        assert reply.get("completion_state") == "blocked-escalated", reply
        assert path.read_bytes() == before
        return
    stream = str(path) + ":alt"
    assert os.path.exists(stream), {"reply_saved": reply.get("saved"),
                                    "active_generation": generation(path)}
