# SPDX-License-Identifier: Apache-2.0
"""Missing-library evidence belongs to the state path being loaded."""
import json

import pytest

from tests.core.test_expose_inert_fu_repair2 import blocked, call, setup as setup


@pytest.mark.parametrize("evidence", ["unsaved", "path-record"])
def test_mcp_fresh_path_distinguishes_unsaved_entries_from_path_record(
        monkeypatch, setup, tmp_path, evidence):
    """Global in-memory work cannot make an unseen path corrupt; its own record can."""
    server, original, _ = setup
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    if evidence == "unsaved":
        for radius in (.12, .15, .2):
            reply = call(monkeypatch, server, "evaluate_abstraction", {
                "spec_json": json.dumps({"kind": "quotient", "radius": radius, "lipschitz": 2}),
                "domain": "toy", "budget": 20})
            assert "entry_id" in reply, reply
    path = tmp_path / "active.json"
    entries = {key: entry.to_dict() for key, entry in server._library.entries.items()}
    assert original["entry_id"] in entries
    assert not server._library._saved_generations
    if evidence == "path-record":
        # R2-3: an in-session record at this exact source, without any receipt.
        path.write_text('{"version":1,"generation":2,"domains":{}}', encoding="utf-8")
        reply = call(monkeypatch, server, "load_state", {"path": "active.json"})
        blocked(reply, "load_state", cause="Saved library missing")
        assert not server._library._saved_generations
        path.unlink()
    monkeypatch.setenv(server.STATE_ENV, str(path))
    if evidence == "unsaved":
        assert not path.exists()
        board = call(monkeypatch, server, "leaderboard", {})
        assert "error" not in board, board
        assert {entry["entry_id"] for entry in board["leaderboard"]} == set(entries)
        rows = tmp_path / "rows.json"
        rows.write_text(json.dumps([
            {"x": i / 19, "score": -(i / 19 - .3) ** 2} for i in range(20)
        ]), encoding="utf-8")
        reply = call(monkeypatch, server, "load_dataset", {
            "path": "rows.json", "objective": "score", "name": "other"})
        assert reply.get("loaded") == "other", reply
        board = call(monkeypatch, server, "leaderboard", {})
        assert "error" not in board, board
        assert {entry["entry_id"] for entry in board["leaderboard"]} == set(entries)
        saved = json.loads(path.read_text(encoding="utf-8"))
        assert {entry["entry_id"] for entry in saved["library"]["entries"]} == set(entries)
    else:
        for _ in range(2):
            reply = call(monkeypatch, server, "leaderboard", {})
            blocked(reply, "leaderboard", cause="Saved library missing")
            assert "Saved library missing" in reply["error"], reply
            assert not path.exists()
    assert {key: entry.to_dict() for key, entry in server._library.entries.items()} == entries


@pytest.mark.parametrize("reload", ["active", "explicit"])
def test_mcp_save_a_then_fresh_b_keeps_a_loss_corrupt(monkeypatch, setup, tmp_path, reload):
    """A receipt for A must neither contaminate B nor disappear when B is saved."""
    server, original, _ = setup
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    saved = call(monkeypatch, server, "save_state", {"path": "a.json"})
    assert saved.get("saved") == "a.json", saved
    (tmp_path / "a.json").unlink()
    path_b = tmp_path / "b.json"
    monkeypatch.setenv(server.STATE_ENV, str(path_b))
    for _ in range(2):
        board = call(monkeypatch, server, "leaderboard", {})
        assert "error" not in board, board
        assert original["entry_id"] in {entry["entry_id"] for entry in board["leaderboard"]}
        assert not path_b.exists()
    saved = call(monkeypatch, server, "save_state", {"path": "b.json"})
    assert saved.get("saved") == "b.json", saved
    before = path_b.read_bytes()
    if reload == "active":
        monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "a.json"))
        reply = call(monkeypatch, server, "leaderboard", {})
        operation = "leaderboard"
    else:
        reply = call(monkeypatch, server, "load_state", {"path": "a.json"})
        operation = "load_state"
    blocked(reply, operation, cause="Saved library missing")
    assert "Saved library missing" in reply["error"], reply
    assert path_b.read_bytes() == before
    assert not (tmp_path / "a.json").exists()
    assert original["entry_id"] in server._library.entries
