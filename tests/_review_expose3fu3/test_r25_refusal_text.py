"""(b): the R2-5 refusal names the receipt and a retire step that works, with no absolute path."""
import json

import pytest

from support_r3 import NOT_TIGHTENED, allow_files, call, envelope, restart, setup  # noqa: F401


def roll_back(monkeypatch, server, tmp_path, rel):
    assert call(monkeypatch, server, "save_state", {"path": rel}).get("saved") == rel
    older = (tmp_path / rel).read_bytes()
    assert call(monkeypatch, server, "save_state", {"path": rel}).get("saved") == rel
    (tmp_path / rel).write_bytes(older)
    return older


def no_local_path(reply, tmp_path):
    text = json.dumps(reply)
    for variant in {str(tmp_path), str(tmp_path).lower(), str(tmp_path).replace("\\", "/"),
                    json.dumps(str(tmp_path))[1:-1], json.dumps(str(tmp_path).lower())[1:-1]}:
        assert variant not in text, reply


@pytest.mark.parametrize("door", ["load_state", "save_state"])
def test_export_receipt_refusal_in_subfolder(monkeypatch, setup, tmp_path, door):
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    (tmp_path / "sub").mkdir()
    older = roll_back(monkeypatch, server, tmp_path, "sub/backup.json")
    reply = call(monkeypatch, server, door, {"path": "sub/backup.json"})
    envelope(reply, door, codes=(NOT_TIGHTENED,))
    assert "receipt" in reply["error"] and "backup.json" in reply["error"], reply
    assert "restart" in reply["error"].lower(), reply
    no_local_path(reply, tmp_path)
    assert (tmp_path / "sub" / "backup.json").read_bytes() == older
    restart(monkeypatch, server)
    loaded = call(monkeypatch, server, "load_state", {"path": "sub/backup.json"})
    assert loaded.get("loaded") == "sub/backup.json", loaded


def test_active_file_rolled_back_by_another_process_refusal_has_no_path(monkeypatch, setup, tmp_path):
    """The same check guards the active file: its refusal must also carry no absolute path."""
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "state.json"))
    first = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.31}', "objective": -0.0001})
    assert first.get("n_records") == 41, first
    older = (tmp_path / "state.json").read_bytes()
    second = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.71}', "objective": -0.2})
    assert second.get("n_records") == 42, second
    (tmp_path / "state.json").write_bytes(older)
    reply = call(monkeypatch, server, "leaderboard", {})
    envelope(reply, "leaderboard", codes=(NOT_TIGHTENED,))
    assert "state.json" in reply["error"] and "restart" in reply["error"].lower(), reply
    no_local_path(reply, tmp_path)
    restart(monkeypatch, server)
    board = call(monkeypatch, server, "leaderboard", {})
    assert "error" not in board, board
    assert json.loads((tmp_path / "state.json").read_bytes()) == json.loads(older)
