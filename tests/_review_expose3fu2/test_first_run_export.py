"""(a)/(b)/(d): at first run the active autosave file does not exist yet.

Rule 3: a missing library at startup is a fresh, empty, normal library.
Rule 2: save_state(target) is an export of that live library; it never
adopts, and the active autosave authority is only reconciled, never required.
"""
import json

from support_r2 import CORRUPT, call


def first_run(monkeypatch, tmp_path):
    from g6.abstraction import Library, server
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "state.json"))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    monkeypatch.setattr(server.mcp, "run", lambda: None)
    server.main()
    assert not (tmp_path / "state.json").exists()
    return server


def test_first_run_with_configured_autosave_lists_an_empty_library(monkeypatch, tmp_path):
    """Rule 3: the configured state file does not exist yet; the leaderboard is ok and empty."""
    server = first_run(monkeypatch, tmp_path)
    board = call(monkeypatch, server, "leaderboard", {})
    assert "error" not in board and board["leaderboard"] == [], board


def test_first_run_export_to_backup_is_a_normal_export(monkeypatch, tmp_path):
    server = first_run(monkeypatch, tmp_path)
    reply = call(monkeypatch, server, "save_state", {"path": "backup.json"})
    assert "error" not in reply and reply.get("saved") == "backup.json", reply
    assert json.loads((tmp_path / "backup.json").read_bytes())["library"]["entries"] == []


def test_first_run_export_refusal_writes_nothing(monkeypatch, tmp_path):
    """Rule 2: a refused export writes nothing."""
    server = first_run(monkeypatch, tmp_path)
    reply = call(monkeypatch, server, "save_state", {"path": "backup.json"})
    if reply.get("completion_state") == "blocked-escalated":
        assert not (tmp_path / "backup.json").exists(), {"refusal": reply.get("error"),
                                                         "written": (tmp_path / "backup.json").read_text()}


def test_first_run_export_does_not_quarantine_the_session(monkeypatch, tmp_path):
    server = first_run(monkeypatch, tmp_path)
    call(monkeypatch, server, "save_state", {"path": "backup.json"})
    assert server._library._disk_error is None, server._library._disk_error
    board = call(monkeypatch, server, "leaderboard", {})
    assert "error" not in board and board.get("completion_state") != "blocked-escalated", board
    assert board.get("warning_card", {}).get("code") != CORRUPT, board


def test_first_run_export_then_load_dataset_works(monkeypatch, tmp_path):
    """The first useful action after an export must still be reachable through MCP."""
    server = first_run(monkeypatch, tmp_path)
    call(monkeypatch, server, "save_state", {"path": "backup.json"})
    rows = [{"x": k / 39, "score": -(k / 39 - .3) ** 2} for k in [(7 * i) % 40 for i in range(40)]]
    (tmp_path / "rows.json").write_text(json.dumps(rows), encoding="utf-8")
    reply = call(monkeypatch, server, "load_dataset", {"path": "rows.json", "objective": "score", "name": "toy"})
    assert "error" not in reply and reply.get("loaded") == "toy", reply


def test_control_first_run_save_to_active_path_works(monkeypatch, tmp_path):
    server = first_run(monkeypatch, tmp_path)
    reply = call(monkeypatch, server, "save_state", {"path": "state.json"})
    assert "error" not in reply and reply.get("saved") == "state.json", reply
    assert server._library._disk_error is None
