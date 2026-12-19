"""(d): after an export, a reload/restore through MCP keeps disk the single authority."""
import json

import pytest

from support_r2 import allow_files, call, persistence, restart, setup  # noqa: F401


@pytest.mark.parametrize("autosave", [False, True])
def test_export_then_newer_work_then_restore_backup(monkeypatch, setup, tmp_path, autosave):
    server, _, _ = setup
    if autosave:
        path = persistence(monkeypatch, server, tmp_path)
    else:
        allow_files(monkeypatch, server, tmp_path)
    saved = call(monkeypatch, server, "save_state", {"path": "backup.json"})
    assert saved.get("saved") == "backup.json", saved
    backup = json.loads((tmp_path / "backup.json").read_bytes())
    more = call(monkeypatch, server, "record_evaluation", {"domain": "toy", "config_json": '{"x":0.31}',
                                                            "objective": -0.0001})
    assert more.get("n_records") == 41, more
    loaded = call(monkeypatch, server, "load_state", {"path": "backup.json"})
    assert loaded.get("loaded") == "backup.json", loaded
    live = server._library.to_state(server._domains)
    assert live["library"] == backup["library"] and live["domains"] == backup["domains"]
    if autosave:
        durable = json.loads(path.read_bytes())
        assert durable["domains"] == backup["domains"] and durable["library"] == backup["library"]
    after = call(monkeypatch, server, "record_evaluation", {"domain": "toy", "config_json": '{"x":0.77}',
                                                             "objective": -0.2})
    assert after.get("n_records") == 41, after


def test_export_then_restart_on_active_keeps_active(monkeypatch, setup, tmp_path):
    server, _, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    assert call(monkeypatch, server, "save_state", {"path": "backup.json"}).get("saved") == "backup.json"
    call(monkeypatch, server, "record_evaluation", {"domain": "toy", "config_json": '{"x":0.31}',
                                                    "objective": -0.0001})
    active = json.loads(path.read_bytes())
    restart(monkeypatch, server)
    assert server._library.to_state(server._domains)["domains"] == active["domains"]
    reply = call(monkeypatch, server, "save_state", {"path": "backup.json"})
    assert reply.get("saved") == "backup.json", reply
    assert json.loads((tmp_path / "backup.json").read_bytes())["domains"] == active["domains"]


# Lead note (2026-12-10, R2-5): a ruled 0.5.0 release limit (RELEASE_LIMITS_050,
# expose-inert-fu3 R2-5). The export receipt keeps its anti-rollback check; the
# refusal names the receipt and how to retire it, asserted by
# tests/core/test_expose_inert_fu3_repair3.py::test_export_receipt_refusal_names_receipt_and_retirement.
@pytest.mark.xfail(strict=True, reason="0.5.0 release limit R2-5: an export receipt blocks loading an older copy of its target until a restart retires it")
def test_export_receipt_does_not_block_loading_an_older_copy_of_the_target(monkeypatch, setup, tmp_path):
    """Rule 2 probe: an export's target receipt is not live authority over that file."""
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    assert call(monkeypatch, server, "save_state", {"path": "backup.json"}).get("saved") == "backup.json"
    older = (tmp_path / "backup.json").read_bytes()
    assert call(monkeypatch, server, "save_state", {"path": "backup.json"}).get("saved") == "backup.json"
    (tmp_path / "backup.json").write_bytes(older)
    reply = call(monkeypatch, server, "load_state", {"path": "backup.json"})
    assert reply.get("loaded") == "backup.json", reply