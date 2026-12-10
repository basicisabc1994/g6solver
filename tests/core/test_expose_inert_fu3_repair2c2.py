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
    # LEAD NOTE 2026-12-10 (expose-fu3 r3, one evidence rule): the fixture really saved this state file (generation,
    # entries) before its library was removed, so startup is LIBRARY_CORRUPT; the true first run is the fresh_home node.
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
            arguments = read_args(operation, args, original["entry_id"])
            if operation == "tighten_abstraction":
                arguments["entry_id"] = original["entry_id"]
            for name, sent in (("leaderboard", {}), (operation, arguments)):
                reply = call(monkeypatch, server, name, sent)
                blocked(reply, name, cause="Saved library missing")
                assert reply["error"] == "ValueError: Saved library missing", reply
            assert not server._library.entries
            assert server._library._disk_error is not None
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

    # LEAD NOTE 2026-12-10 (expose-fu3 r3, one evidence rule): intent is now "a state file with a generation but no
    # library is corrupt". generation 3 is evidence a library existed, so startup refuses and nothing is overwritten;
    # the true first run (no state file) is test_fresh_home_starts_lists_and_saves_through_mcp.
    def transport():
        reached.append(True)
        damaged = path.read_bytes()
        reply = call(monkeypatch, server, "leaderboard", {})
        blocked(reply, "leaderboard", cause="Saved library missing")
        assert reply["error"] == "ValueError: Saved library missing", reply
        reply = call(monkeypatch, server, "save_state", {"path": path.name})
        assert "error" in reply and reply.get("saved") is None, reply
        assert path.read_bytes() == damaged

    monkeypatch.setattr(server.mcp, "run", transport)
    server.main()
    assert reached == [True]
