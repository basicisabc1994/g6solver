"""(f) The floor refusal names the receipt, the basename, restart and retire, with no local path,
for a rollback reached through a replaced folder too; a restart then accepts the older copy."""
import json

import pytest

from support_x7 import (NOT_TIGHTENED, allow_files, blocked, call, export, own_write,  # noqa: F401
                        replace_folder, restart, setup, summary)

pytestmark = pytest.mark.timeout(120)


def wording(reply, base, tmp_path):
    error = reply.get("error") or ""
    assert "receipt" in error and base in error, summary(reply)
    assert "restart" in error.lower() and "retire" in error.lower(), summary(reply)
    text = json.dumps(reply).lower()
    for form in {str(tmp_path).lower(), json.dumps(str(tmp_path).lower())[1:-1]}:
        assert form not in text, summary(reply)


@pytest.mark.parametrize("door", ["load_state", "save_state"])
def test_export_rollback_in_replaced_folder(monkeypatch, setup, tmp_path, door):
    server, _, _ = setup
    (tmp_path / "bk").mkdir()
    allow_files(monkeypatch, server, tmp_path)
    export(monkeypatch, server, "bk/backup.json")
    older = (tmp_path / "bk" / "backup.json").read_bytes()
    own_write(monkeypatch, server, 0.31)
    export(monkeypatch, server, "bk/backup.json")
    replace_folder(str(tmp_path / "bk"))
    (tmp_path / "bk" / "backup.json").write_bytes(older)
    reply = call(monkeypatch, server, door, {"path": "bk/backup.json"})
    blocked(reply, NOT_TIGHTENED)
    wording(reply, "backup.json", tmp_path)
    assert (tmp_path / "bk" / "backup.json").read_bytes() == older
    restart(monkeypatch, server)
    loaded = call(monkeypatch, server, "load_state", {"path": "bk/backup.json"})
    assert loaded.get("loaded") == "bk/backup.json", summary(loaded)


def test_active_rollback_in_replaced_folder(monkeypatch, setup, tmp_path):
    server, _, _ = setup
    (tmp_path / "act").mkdir()
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "act" / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    server._library.save(str(active), server._domains)
    older = active.read_bytes()
    own_write(monkeypatch, server, 0.31)
    replace_folder(str(tmp_path / "act"))
    active.write_bytes(older)
    reply = call(monkeypatch, server, "leaderboard", {})
    blocked(reply, NOT_TIGHTENED)
    wording(reply, "state.json", tmp_path)
    restart(monkeypatch, server)
    board = call(monkeypatch, server, "leaderboard", {})
    assert "error" not in board, summary(board)
    assert json.loads(active.read_bytes()) == json.loads(older)
