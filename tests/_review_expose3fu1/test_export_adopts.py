"""save_state to an existing export file must never replace the live library with that file."""
import json

import pytest

from support3 import call, persistence, allow_files, records, restart, setup, toy  # noqa: F401


@pytest.mark.timeout(120)
def test_autosave_export_over_older_backup_keeps_disk_authority(monkeypatch, setup, tmp_path):
    """Autosave on. A restart forgets the backup's token; exporting again must not split live from disk."""
    server, original, _ = setup
    active = persistence(monkeypatch, server, tmp_path)
    saved = call(monkeypatch, server, "save_state", {"path": "backup.json"})
    assert saved.get("saved") == "backup.json", saved
    added = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x": 0.31}', "objective": -0.0001})
    assert added.get("n_records") == 41, added
    assert records(active) == 41 and records(tmp_path / "backup.json") == 40

    restart(monkeypatch, server)  # a new server process autoloads the active file
    assert call(monkeypatch, server, "describe_domain", {"name": "toy"})["n_records"] == 41

    first = call(monkeypatch, server, "save_state", {"path": "backup.json"})
    second = call(monkeypatch, server, "save_state", {"path": "backup.json"})
    exported = records(tmp_path / "backup.json")
    after = call(monkeypatch, server, "describe_domain", {"name": "toy"})
    # Disk authority: the active autosave file holds 41 records, so live must too.
    assert records(active) == 41, (first, second)
    if second.get("saved") == "backup.json":
        # A successful export writes the live state, which is the active file's 41 records.
        assert exported == 41, {"first": first.get("error"), "second": second.get("completion_state"),
                                "exported": exported}
    assert after.get("n_records") == 41, {"first": first.get("error"), "second": second.get("saved"),
                                          "after": after.get("n_records")}


@pytest.mark.timeout(120)
def test_autosave_export_over_older_backup_cannot_erase_active_records(monkeypatch, setup, tmp_path):
    """The split's consequence: the next ordinary MCP write drops the active file's record."""
    server, _, _ = setup
    active = persistence(monkeypatch, server, tmp_path)
    call(monkeypatch, server, "save_state", {"path": "backup.json"})
    call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x": 0.31}', "objective": -0.0001})
    restart(monkeypatch, server)
    call(monkeypatch, server, "save_state", {"path": "backup.json"})
    call(monkeypatch, server, "save_state", {"path": "backup.json"})
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x": 0.77}', "objective": -0.2})
    disk = json.loads(active.read_text(encoding="utf-8"))["domains"]["toy"]["records"]
    assert {"config": {"x": 0.31}, "objective": -0.0001} in disk, {
        "reply_n_records": reply.get("n_records"), "disk_records": len(disk)}


@pytest.mark.timeout(120)
def test_no_autosave_export_over_existing_file_keeps_unsaved_work(monkeypatch, setup, tmp_path):
    """Autosave off. Exporting the session over a file from an earlier session must not discard the session."""
    from g6.abstraction import Library
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    old = call(monkeypatch, server, "save_state", {"path": "export.json"})
    assert old.get("saved") == "export.json", old

    # A later session (new process): different work in memory, never saved.
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {"toy": toy()})
    work = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps({"kind": "quotient", "radius": .2, "lipschitz": 3}),
        "domain": "toy", "budget": 20})
    added = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x": 0.31}', "objective": -0.0001})
    assert added.get("n_records") == 41, added

    first = call(monkeypatch, server, "save_state", {"path": "export.json"})
    after = call(monkeypatch, server, "describe_domain", {"name": "toy"})
    board = call(monkeypatch, server, "leaderboard", {"include_superseded": True})
    ids = [row["entry_id"] for row in board.get("leaderboard", [])]
    assert after.get("n_records") == 41, {"first": first.get("error"), "after": after.get("n_records")}
    assert work["entry_id"] in ids and json.loads(json.dumps(work["spec"])) in [
        server._library.get(i).spec for i in ids], ids
