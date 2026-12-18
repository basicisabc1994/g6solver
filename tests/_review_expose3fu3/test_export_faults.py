"""(d): export faults at each step on a first run with unsaved work, then export again and restore."""
import json
import os

import pytest

from support_r3 import NOT_TIGHTENED, allow_files, call, envelope, setup  # noqa: F401


@pytest.mark.parametrize("fault", ["before-rename", "after-rename", "reread"])
def test_first_run_export_fault_then_recover(monkeypatch, setup, tmp_path, fault):
    server, original, _ = setup
    from g6.abstraction import library as library_module
    allow_files(monkeypatch, server, tmp_path)
    monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "active.json"))
    before = server._library.to_state(server._library.domains)
    real_replace = os.replace
    real_decode = library_module._decode_json
    armed = {"on": True}

    def replace(src, dst):
        if armed["on"] and fault == "before-rename":
            armed["on"] = False
            raise OSError("injected before rename")
        real_replace(src, dst)
        if armed["on"] and fault == "after-rename":
            armed["on"] = False
            raise OSError("injected after rename")

    def decode(text):
        if armed["on"] and fault == "reread" and '"generation": 1' in text:
            armed["on"] = False
            raise ValueError("injected reread fault")
        return real_decode(text)

    monkeypatch.setattr(library_module.os, "replace", replace)
    monkeypatch.setattr(library_module, "_decode_json", decode)
    reply = call(monkeypatch, server, "save_state", {"path": "backup.json"})
    assert "escaped" not in reply, reply
    if reply.get("saved") is None:
        envelope(reply, "save_state")
    assert not (tmp_path / "active.json").exists()
    assert server._library._disk_error is None, server._library._disk_error
    assert server._library.to_state(server._library.domains)["library"]["entries"] == before["library"]["entries"]
    board = call(monkeypatch, server, "leaderboard", {})
    assert "error" not in board, board
    assert original["entry_id"] in {entry["entry_id"] for entry in board["leaderboard"]}
    again = call(monkeypatch, server, "save_state", {"path": "backup.json"})
    assert again.get("saved") == "backup.json", again
    backup = json.loads((tmp_path / "backup.json").read_bytes())
    more = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.31}', "objective": -0.0001})
    assert more.get("n_records") == 41, more
    loaded = call(monkeypatch, server, "load_state", {"path": "backup.json"})
    assert loaded.get("loaded") == "backup.json", loaded
    live = server._library.to_state(server._library.domains)
    assert live["library"] == backup["library"] and live["domains"] == backup["domains"]
    durable = json.loads((tmp_path / "active.json").read_bytes())
    assert durable["library"] == backup["library"] and durable["domains"] == backup["domains"]
