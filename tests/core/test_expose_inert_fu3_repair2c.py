# SPDX-License-Identifier: Apache-2.0
"""Missing saved library content has its own accurate MCP corruption diagnostic."""
from copy import deepcopy
import json

import pytest

from tests.core.test_expose_inert_fu_repair2 import call, setup as _setup, state
from tests.core.test_expose_inert_fu2_repair3 import read_args
from tests.core.test_expose_inert_fu2_repair3_step3 import OPERATIONS
from tests.core.test_expose_inert_fu3_repair1c import corrupt


@pytest.fixture
def setup(monkeypatch):
    return _setup.__wrapped__(monkeypatch)


MISSING = "Saved library missing"
CHANGED = "Saved library content changed without a new generation; restore the current state file."


@pytest.mark.parametrize("operation,args", [*OPERATIONS, ("load_state", {})])
@pytest.mark.parametrize("damage,message", [("missing-library", MISSING), ("same-generation-change", CHANGED)])
def test_corrupt_library_preserves_cause_and_visible_entries(
        monkeypatch, setup, tmp_path, operation, args, damage, message):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    live = server._library
    before = deepcopy(live.to_state(server._domains))
    generation = live._generation
    tokens, digests = dict(live._saved_generations), dict(live._saved_digests)
    data = json.loads(path.read_bytes())
    if damage == "missing-library":
        del data["library"]
    else:
        data["library"]["entries"][0]["notes"] = "changed at the confirmed generation"
    path.write_text(json.dumps(data), encoding="utf-8")
    damaged = path.read_bytes()
    files = {item.name: item.read_bytes() for item in tmp_path.iterdir()}
    arguments = read_args(operation, args, original["entry_id"])
    if operation == "tighten_abstraction":
        arguments["entry_id"] = original["entry_id"]
    elif operation == "load_state":
        arguments["path"] = path.name

    for _ in range(2):
        reply = call(monkeypatch, server, operation, arguments)
        assert reply["error"] == f"ValueError: {message}", reply
        corrupt(reply, operation, f"ValueError: {message}")
        assert reply.get("new_entry") is None
        assert "loaded" not in reply and "saved" not in reply
        assert server._library is live
        assert original["entry_id"] in live.entries
        assert live.to_state(server._domains) == before
        assert live._generation == generation
        assert live._saved_generations == tokens
        assert live._saved_digests == digests
        assert path.read_bytes() == damaged
        assert {item.name: item.read_bytes() for item in tmp_path.iterdir()} == files

    # An explicit failed load also leaves subsequent reads blocked, never current.
    reply = call(monkeypatch, server, "leaderboard", {"include_superseded": True})
    assert reply["error"] == f"ValueError: {message}", reply
    corrupt(reply, "leaderboard", f"ValueError: {message}")
    assert live._disk_error
    assert live.promotable() == []
    assert original["entry_id"] in live.entries
    assert live.to_state(server._domains) == before
    assert {item.name: item.read_bytes() for item in tmp_path.iterdir()} == files


def test_explicit_load_reports_missing_library_without_a_known_digest(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    source = tmp_path / "restore.json"
    data = json.loads(path.read_bytes())
    del data["library"]
    source.write_text(json.dumps(data), encoding="utf-8")
    files = {item.name: item.read_bytes() for item in tmp_path.iterdir()}
    before = deepcopy(server._library.to_state(server._domains))

    reply = call(monkeypatch, server, "load_state", {"path": source.name})

    assert reply["error"] == f"ValueError: {MISSING}", reply
    corrupt(reply, "load_state", f"ValueError: {MISSING}")
    assert "loaded" not in reply
    assert original["entry_id"] in server._library.entries
    assert server._library.to_state(server._domains) == before
    assert {item.name: item.read_bytes() for item in tmp_path.iterdir()} == files


@pytest.mark.parametrize("boundary", ["before-reply", "after-reply"])
def test_saved_current_reports_missing_library(monkeypatch, setup, tmp_path, boundary):
    from g6.abstraction.library import SavedLibraryCorruptError

    server, _, _ = setup
    path = state(monkeypatch, server, tmp_path)
    data = json.loads(path.read_bytes())
    del data["library"]

    def damage():
        path.write_text(json.dumps(data), encoding="utf-8")

    if boundary == "before-reply":
        damage()
    with pytest.raises(SavedLibraryCorruptError, match=f"^{MISSING}$"):
        with server._library.saved_current(str(path)):
            assert boundary == "after-reply"
            damage()
    assert json.loads(path.read_bytes()) == data
