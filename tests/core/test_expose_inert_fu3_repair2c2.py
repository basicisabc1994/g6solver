# SPDX-License-Identifier: Apache-2.0
"""Missing content at first startup is empty; lost confirmed content is corrupt."""
from copy import deepcopy
import json

import pytest

from tests.core.test_expose_inert_fu_repair2 import blocked, call, setup as _setup, state
from tests.core.test_expose_inert_fu2_repair3 import read_args
from tests.core.test_expose_inert_fu2_repair3_step3 import OPERATIONS


@pytest.fixture
def setup(monkeypatch):
    return _setup.__wrapped__(monkeypatch)


def empty_reply(reply):
    assert "error" not in reply, reply
    assert reply["leaderboard"] == [], reply
    assert reply["promotable_kinds"] == [], reply
    assert reply.get("warning_card", {}).get("code") != "G6_E_LIBRARY_CORRUPT", reply


@pytest.mark.parametrize("operation,args", OPERATIONS)
def test_startup_missing_library_serves_empty_normally(monkeypatch, setup, tmp_path, operation, args):
    from g6.abstraction import Library

    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    data = json.loads(path.read_bytes())
    del data["library"]
    path.write_text(json.dumps(data), encoding="utf-8")
    saved = path.read_bytes()
    monkeypatch.setattr(server, "_library", Library())
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    assert not server._library._saved_generations
    reached = []

    def transport():
        reached.append(True)
        for _ in range(2):
            empty_reply(call(monkeypatch, server, "leaderboard", {}))
            arguments = read_args(operation, args, original["entry_id"])
            if operation == "tighten_abstraction":
                arguments["entry_id"] = original["entry_id"]
            reply = call(monkeypatch, server, operation, arguments)
            assert reply.get("warning_card", {}).get("code") != "G6_E_LIBRARY_CORRUPT", reply
            assert "Saved library missing" not in json.dumps(reply), reply
            if operation in {"leaderboard", "describe_domain"}:
                assert "error" not in reply, reply
                if operation == "leaderboard":
                    empty_reply(reply)
                else:
                    assert reply["name"] == "toy" and reply["n_records"] == 40, reply
            else:
                # Entry-dependent tools retain the ordinary absent-entry refusal.
                blocked(reply, operation)
                assert "no library entry" in reply["error"], reply
            assert not server._library.entries
            assert server._library._disk_error is None
            assert path.read_bytes() == saved

    monkeypatch.setattr(server.mcp, "run", transport)
    server.main()
    assert reached == [True]


@pytest.mark.parametrize("operation,args", OPERATIONS)
def test_in_session_missing_library_remains_corrupt(monkeypatch, setup, tmp_path, operation, args):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    live = server._library
    before = deepcopy(live.to_state(server._domains))
    tokens, digests = dict(live._saved_generations), dict(live._saved_digests)
    generation = live._generation
    assert tokens
    data = json.loads(path.read_bytes())
    del data["library"]
    path.write_text(json.dumps(data), encoding="utf-8")
    saved = path.read_bytes()
    files = {item.name: item.read_bytes() for item in tmp_path.iterdir()}
    arguments = read_args(operation, args, original["entry_id"])
    if operation == "tighten_abstraction":
        arguments["entry_id"] = original["entry_id"]

    for _ in range(2):
        reply = call(monkeypatch, server, operation, arguments)
        blocked(reply, operation, cause="Saved library missing")
        assert reply["error"] == "ValueError: Saved library missing", reply
        assert original["entry_id"] in live.entries
        assert live.to_state(server._domains) == before
        assert live._generation == generation
        assert live._saved_generations == tokens and live._saved_digests == digests
        assert live._disk_error is not None
        assert live.promotable() == []
        assert path.read_bytes() == saved
        assert {item.name: item.read_bytes() for item in tmp_path.iterdir()} == files


def test_fresh_home_starts_lists_and_saves_through_mcp(monkeypatch, tmp_path):
    from g6.abstraction import Library, server

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("G6_HOME", str(home))
    monkeypatch.setenv(server.DIR_ENV, str(home))
    monkeypatch.delenv(server.STATE_ENV, raising=False)
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    monkeypatch.setattr(server, "_library", Library())
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    assert not list(home.iterdir())
    reached = []

    def transport():
        reached.append(True)
        empty_reply(call(monkeypatch, server, "leaderboard", {}))
        assert not (home / "state.json").exists()
        reply = call(monkeypatch, server, "save_state", {"path": "state.json"})
        assert "error" not in reply, reply
        assert reply["saved"] == "state.json" and reply["n_entries"] == 0, reply
        saved = json.loads((home / "state.json").read_bytes())
        assert saved["library"]["entries"] == [] and saved["generation"] == 1
        empty_reply(call(monkeypatch, server, "leaderboard", {}))

    monkeypatch.setattr(server.mcp, "run", transport)
    server.main()
    assert reached == [True]


def test_empty_startup_then_save_confirms_library(monkeypatch, tmp_path):
    from g6.abstraction import Library, server

    path = tmp_path / "state.json"
    path.write_text(json.dumps({"version": 1, "generation": 3}), encoding="utf-8")
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.STATE_ENV, str(path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    monkeypatch.setattr(server, "_library", Library())
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    reached = []

    def transport():
        reached.append(True)
        empty_reply(call(monkeypatch, server, "leaderboard", {}))
        reply = call(monkeypatch, server, "save_state", {"path": path.name})
        assert "error" not in reply and reply["saved"] == path.name, reply
        data = json.loads(path.read_bytes())
        assert data["generation"] == 4 and data["library"]["entries"] == []
        del data["library"]
        path.write_text(json.dumps(data), encoding="utf-8")
        damaged = path.read_bytes()
        reply = call(monkeypatch, server, "leaderboard", {})
        blocked(reply, "leaderboard", cause="Saved library missing")
        assert reply["error"] == "ValueError: Saved library missing", reply
        assert path.read_bytes() == damaged

    monkeypatch.setattr(server.mcp, "run", transport)
    server.main()
    assert reached == [True]
