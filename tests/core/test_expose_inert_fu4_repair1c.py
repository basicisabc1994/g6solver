# SPDX-License-Identifier: Apache-2.0
"""Following a writer refreshes receipts for every held spelling through MCP."""
import importlib.util
import json
import os

import pytest

from tests.core.test_expose_inert_fu_repair2 import call, setup as setup


@pytest.fixture
def followed_junction(monkeypatch, setup, tmp_path):
    if os.name != "nt":
        pytest.skip("Windows junctions are required")
    import _winapi
    from g6.abstraction import Library

    server, original, _ = setup
    folder = tmp_path / "real"
    folder.mkdir()
    alias = tmp_path / "junction"
    try:
        _winapi.CreateJunction(str(folder), str(alias))
    except OSError:
        if alias.is_junction():
            alias.rmdir()
        pytest.skip("A Windows junction cannot be made in this fixture")
    try:
        monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
        monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
        path = folder / "state.json"
        via_alias = alias / path.name
        monkeypatch.setenv(server.STATE_ENV, str(path))
        saved = call(monkeypatch, server, "save_state", {"path": "real/state.json"})
        assert saved.get("saved") == "real/state.json", saved
        loaded = call(monkeypatch, server, "load_state", {"path": "junction/state.json"})
        assert loaded.get("loaded") == "junction/state.json", loaded

        spec = importlib.util.spec_from_file_location("g6.abstraction.receipt_writer", server.__file__)
        writer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(writer)
        writer._library, writer._domains = Library.load(str(path))
        reply = call(monkeypatch, writer, "record_evaluation", {
            "domain": "toy", "config_json": '{"x":0.31}', "objective": -0.0001})
        assert reply.get("n_records") == 41, reply
        reply = call(monkeypatch, server, "describe_domain", {"name": "toy"})
        assert reply.get("n_records") == 41, reply
        assert reply.get("completion_state") == "qualified-draft", reply
        assert original["entry_id"] in server._library.loaded_unverified
        yield server, path, via_alias
    finally:
        alias.rmdir()


def test_mcp_follow_writer_refreshes_every_named_receipt(followed_junction):
    server, path, via_alias = followed_junction
    library = server._library
    keys = {library._state_key(str(path)), library._state_key(str(via_alias))}
    assert len(keys) == 2
    assert set(library._saved_generations) == keys
    assert {library._saved_generations[key] for key in keys} == {2}
    assert set(library._saved_digests) == keys
    assert len({library._saved_digests[key] for key in keys}) == 1
    assert all(library._saved_digests[key] for key in keys)


def test_mcp_save_junction_after_following_writer_keeps_lineage(monkeypatch, followed_junction):
    server, path, via_alias = followed_junction
    # Selecting the spelling already loaded must not manufacture a new reload
    # refusal or require a retry before saving the followed writer's evidence.
    monkeypatch.setenv(server.STATE_ENV, str(via_alias))
    saved = call(monkeypatch, server, "save_state", {"path": "junction/state.json"})
    assert saved.get("saved") == "junction/state.json", saved
    assert "error" not in saved, saved
    durable = path.read_bytes()
    assert json.loads(durable)["generation"] == 3
    loaded = call(monkeypatch, server, "load_state", {"path": "real/state.json"})
    assert loaded.get("loaded") == "real/state.json", loaded
    assert path.read_bytes() == durable
    reply = call(monkeypatch, server, "describe_domain", {"name": "toy"})
    assert reply.get("n_records") == 41, reply
    library = server._library
    keys = {library._state_key(str(path)), library._state_key(str(via_alias))}
    assert set(library._saved_generations) == keys
    assert {library._saved_generations[key] for key in keys} == {3}
    assert len({library._saved_digests[key] for key in keys}) == 1
