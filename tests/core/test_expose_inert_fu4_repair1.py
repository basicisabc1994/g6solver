# SPDX-License-Identifier: Apache-2.0
"""Named-path evidence and directory refusals through the existing MCP doors."""
import ctypes
import json
import os

import pytest

from tests.core.test_expose_inert_fu_repair2 import call, setup as setup


CORRUPT = "G6_E_LIBRARY_CORRUPT"
DIRECTORY = "G6_E_ABSTRACTION_PATH_REFUSED"


def allow_files(monkeypatch, server, folder):
    monkeypatch.setenv(server.DIR_ENV, str(folder))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")


def refused(reply, operation, code):
    assert reply.get("completion_state") == "blocked-escalated", reply
    assert reply["warning_card"]["code"] == code, reply
    assert reply["request_id"] and reply["run_id"]
    assert reply["evidence"]["entry_id"] is None
    assert reply["verification_report"]["operation"] == operation
    assert reply["human_review_required"] is True


def write_once(monkeypatch, server):
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.31}', "objective": -0.0001})
    assert reply.get("n_records") == 41, reply


@pytest.mark.skipif(os.name != "nt", reason="Windows 8.3 names are required")
def test_mcp_deleted_saved_short_name_keeps_evidence(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    target = tmp_path / "longstatefile.json"
    saved = call(monkeypatch, server, "save_state", {"path": target.name})
    assert saved.get("saved") == target.name, saved
    buffer = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetShortPathNameW(str(target), buffer, len(buffer))
    if not length or os.path.basename(buffer.value).lower() == target.name:
        pytest.skip("8.3 short names are not generated on this volume")
    monkeypatch.setenv(server.STATE_ENV, buffer.value)
    from g6.abstraction import Library
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    monkeypatch.setattr(server.mcp, "run", lambda: None)
    server.main()
    write_once(monkeypatch, server)
    assert json.loads(target.read_bytes())["generation"] == 2
    target.unlink()
    for _ in range(2):
        reply = call(monkeypatch, server, "leaderboard", {})
        refused(reply, "leaderboard", CORRUPT)
        assert "Saved library missing" in reply["error"]
    assert original["entry_id"] in server._library.entries


@pytest.mark.parametrize("record", ["libraryless", "unreadable"])
@pytest.mark.parametrize("door", ["save_state", "load_state", "startup"])
def test_mcp_refused_observation_survives_deletion(monkeypatch, setup, tmp_path, record, door):
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    target = tmp_path / "observed.json"
    target.write_text('{"version":1,"generation":2,"domains":{}}'
                      if record == "libraryless" else '{"version":1,', encoding="utf-8")
    if door == "startup":
        monkeypatch.setenv(server.STATE_ENV, str(target))
        monkeypatch.setattr(server.mcp, "run", lambda: None)
        server.main()
        monkeypatch.delenv(server.STATE_ENV)
    else:
        first = call(monkeypatch, server, door, {"path": target.name})
        assert first.get("completion_state") == "blocked-escalated", first
        assert first.get("saved") is None and first.get("loaded") is None
    target.unlink()
    reply = call(monkeypatch, server, "load_state", {"path": target.name})
    refused(reply, "load_state", CORRUPT)
    assert "Saved library missing" in reply["error"]
    assert not target.exists()
    assert original["entry_id"] in server._library.entries


def test_mcp_lost_a_then_fresh_b_then_a(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    path_a = tmp_path / "a.json"
    path_b = tmp_path / "b.json"
    monkeypatch.setenv(server.STATE_ENV, str(path_a))
    write_once(monkeypatch, server)
    path_a.unlink()
    refused(call(monkeypatch, server, "leaderboard", {}), "leaderboard", CORRUPT)
    monkeypatch.setenv(server.STATE_ENV, str(path_b))
    board = call(monkeypatch, server, "leaderboard", {})
    assert "error" not in board, board
    assert original["entry_id"] in {entry["entry_id"] for entry in board["leaderboard"]}
    assert not path_b.exists()
    saved = call(monkeypatch, server, "save_state", {"path": "backup.json"})
    assert saved.get("saved") == "backup.json", saved
    saved = call(monkeypatch, server, "save_state", {"path": path_b.name})
    assert saved.get("saved") == path_b.name, saved
    before = path_b.read_bytes()
    monkeypatch.setenv(server.STATE_ENV, str(path_a))
    reply = call(monkeypatch, server, "leaderboard", {})
    refused(reply, "leaderboard", CORRUPT)
    assert "Saved library missing" in reply["error"]
    assert path_b.read_bytes() == before
    assert not path_a.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions are required")
def test_mcp_export_alias_keeps_active_compare_and_swap(monkeypatch, setup, tmp_path):
    """Separate spelling evidence must not turn an active-file alias into an export bypass."""
    import _winapi
    from g6.abstraction import Library

    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    target = tmp_path / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(target))
    write_once(monkeypatch, server)
    alias = tmp_path / "alias"
    _winapi.CreateJunction(str(tmp_path), str(alias))
    try:
        real_save = Library.save
        fired = []

        def racing_save(library, path, domains, **kwargs):
            if not fired:
                fired.append(True)
                other, saved_domains = Library.load(str(target))
                saved_domains["toy"].append({"x": 0.555}, -0.0625)
                real_save(other, str(target), saved_domains)
            return real_save(library, path, domains, **kwargs)

        monkeypatch.setattr(Library, "save", racing_save)
        reply = call(monkeypatch, server, "save_state", {"path": "alias/state.json"})
        assert fired
        assert reply.get("completion_state") == "blocked-escalated", reply
        configs = [row["config"] for row in json.loads(target.read_bytes())["domains"]["toy"]["records"]]
        assert {"x": 0.555} in configs
    finally:
        alias.rmdir()


@pytest.mark.parametrize("door", ["leaderboard", "save_state", "load_state"])
def test_mcp_directory_state_path_refuses_without_writes(monkeypatch, setup, tmp_path, door):
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    target = tmp_path / "state.json"
    target.mkdir()
    if door == "leaderboard":
        monkeypatch.setenv(server.STATE_ENV, str(target))
        monkeypatch.setattr(server.mcp, "run", lambda: None)
        server.main()
    before = server._library.to_state(server._library.domains)
    reply = call(monkeypatch, server, door, {} if door == "leaderboard" else {"path": target.name})
    refused(reply, door, DIRECTORY)
    assert "state path is a directory" in reply["error"].lower(), reply
    assert list(tmp_path.iterdir()) == [target]
    assert list(target.iterdir()) == []
    assert server._library.to_state(server._library.domains) == before
    target.rmdir()
    monkeypatch.setenv(server.STATE_ENV, str(target))
    board = call(monkeypatch, server, "leaderboard", {})
    assert "error" not in board, board
