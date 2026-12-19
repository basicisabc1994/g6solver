"""(e) Ordinary saves and exports after an identical or newer folder replacement never reply superseded."""
import json

import pytest

from support_x7 import (allow_files, call, export, own_write, replace_folder, setup, summary)  # noqa: F401

pytestmark = pytest.mark.timeout(120)


def test_identical_active_folder_replacement(monkeypatch, setup, tmp_path):
    server, _, _ = setup
    (tmp_path / "act").mkdir()
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "act" / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    server._library.save(str(active), server._domains)
    own_write(monkeypatch, server, 0.31)
    same = active.read_bytes()
    replace_folder(str(tmp_path / "act"))
    active.write_bytes(same)
    replies = [call(monkeypatch, server, "save_state", {"path": "act/state.json"}),
               call(monkeypatch, server, "record_evaluation", {
                   "domain": "toy", "config_json": '{"x":0.7}', "objective": -0.2}),
               call(monkeypatch, server, "save_state", {"path": "copy.json"})]
    assert [r.get("superseded") for r in replies] == [None] * 3, [summary(r) for r in replies]
    assert replies[0].get("saved") and replies[1].get("n_records") == 42 and replies[2].get("saved"), [
        summary(r) for r in replies]


def test_newer_export_folder_replacement(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, _, _ = setup
    (tmp_path / "bk").mkdir()
    allow_files(monkeypatch, server, tmp_path)
    export(monkeypatch, server, "bk/backup.json")
    export(monkeypatch, server, "bk/backup.json")
    newer = json.loads((tmp_path / "bk" / "backup.json").read_bytes())
    replace_folder(str(tmp_path / "bk"))
    other, domains = Library.load.__func__(Library, str(tmp_path / "bk_old0" / "backup.json"))
    newer["generation"] = 9
    (tmp_path / "bk" / "backup.json").write_text(json.dumps(newer), encoding="utf-8")
    reply = call(monkeypatch, server, "save_state", {"path": "bk/backup.json"})
    assert reply.get("saved") == "bk/backup.json" and not reply.get("superseded"), summary(reply)
    assert json.loads((tmp_path / "bk" / "backup.json").read_bytes())["generation"] == 10
    loaded = call(monkeypatch, server, "load_state", {"path": "bk/backup.json"})
    assert loaded.get("loaded") == "bk/backup.json", summary(loaded)
