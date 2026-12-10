"""(a)/(b): one file reached through several named spellings keeps ONE lineage.

Ruling 4: every held spelling carries the same generation and digest. The
repair refreshes held spellings when a reload follows ANOTHER writer. These
nodes check the server's OWN writes through one spelling while another
spelling of the same file is held.
"""
import json
import os

import pytest

from support_x4 import allow_files, call, setup  # noqa: F401


@pytest.fixture
def held_junction(monkeypatch, setup, tmp_path):
    if os.name != "nt":
        pytest.skip("Windows junctions are required")
    import _winapi
    server, original, _ = setup
    folder = tmp_path / "real"
    folder.mkdir()
    alias = tmp_path / "junction"
    _winapi.CreateJunction(str(folder), str(alias))
    try:
        allow_files(monkeypatch, server, tmp_path)
        path = folder / "state.json"
        via_alias = alias / path.name
        monkeypatch.setenv(server.STATE_ENV, str(path))
        saved = call(monkeypatch, server, "save_state", {"path": "real/state.json"})
        assert saved.get("saved") == "real/state.json", saved
        loaded = call(monkeypatch, server, "load_state", {"path": "junction/state.json"})
        assert loaded.get("loaded") == "junction/state.json", loaded
        library = server._library
        keys = [state_key(library, path), state_key(library, via_alias)]
        # Precondition: both spellings held (one key before fu4), one lineage.
        assert {library._saved_generations.get(k) for k in keys} == {1}, library._saved_generations
        yield server, original, path, via_alias, keys
    finally:
        alias.rmdir()


def state_key(library, path):
    if hasattr(type(library), "_state_key"):
        return library._state_key(str(path))
    return os.path.normcase(os.path.realpath(str(path)))


def own_write(monkeypatch, server, n):
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": json.dumps({"x": 0.3 + n / 100}), "objective": -0.0001})
    assert reply.get("n_records") == 40 + n, reply


def test_own_autosave_keeps_every_held_spelling_in_one_lineage(monkeypatch, held_junction):
    server, _, path, _, keys = held_junction
    own_write(monkeypatch, server, 1)
    assert json.loads(path.read_bytes())["generation"] == 2
    library = server._library
    generations = {k: library._saved_generations.get(k) for k in keys}
    digests = {library._saved_digests.get(k) for k in keys}
    assert len(set(generations.values())) == 1, generations
    assert len(digests) == 1, digests


def test_selecting_held_spelling_after_own_save_is_no_false_reload(monkeypatch, held_junction):
    """The server wrote generation 2 itself; nobody else wrote. Selecting the held
    junction spelling must neither refuse as a reload nor demote the server's own entry."""
    server, original, path, via_alias, _ = held_junction
    own_write(monkeypatch, server, 1)
    assert json.loads(path.read_bytes())["generation"] == 2
    monkeypatch.setenv(server.STATE_ENV, str(via_alias))
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.52}', "objective": -0.0001})
    assert "error" not in reply and reply.get("n_records") == 42, reply
    assert json.loads(path.read_bytes())["generation"] == 3


def test_control_selecting_held_spelling_without_own_save(monkeypatch, held_junction):
    """Control: with no own write in between, switching spellings is clean."""
    server, original, path, via_alias, _ = held_junction
    monkeypatch.setenv(server.STATE_ENV, str(via_alias))
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.52}', "objective": -0.0001})
    assert "error" not in reply and reply.get("n_records") == 41, reply
    assert json.loads(path.read_bytes())["generation"] == 2


@pytest.mark.parametrize("spelling", ["junction/state.json", "real/state.json"])
def test_first_run_export_through_a_spelling_of_the_active_file_then_own_write(
        monkeypatch, setup, tmp_path, spelling):
    """True first run: the active file does not exist yet. The server exports to it
    through one of its spellings, then makes its own next write. Nobody else wrote."""
    if os.name != "nt":
        pytest.skip("Windows junctions are required")
    import _winapi
    server, original, _ = setup
    folder = tmp_path / "real"
    folder.mkdir()
    alias = tmp_path / "junction"
    _winapi.CreateJunction(str(folder), str(alias))
    try:
        allow_files(monkeypatch, server, tmp_path)
        path = folder / "state.json"
        monkeypatch.setenv(server.STATE_ENV, str(path))
        saved = call(monkeypatch, server, "save_state", {"path": spelling})
        assert saved.get("saved") == spelling, {
            "message": (saved.get("warning_card") or {}).get("message"), "error": saved.get("error"),
            "written_generation": json.loads(path.read_bytes())["generation"] if path.exists() else None,
            "entry_demoted": original["entry_id"] in server._library.loaded_unverified}
        assert json.loads(path.read_bytes())["generation"] == 1
        reply = call(monkeypatch, server, "record_evaluation", {
            "domain": "toy", "config_json": '{"x":0.52}', "objective": -0.0001})
        assert "error" not in reply and reply.get("n_records") == 41, {
            "error": reply.get("error"), "generation": json.loads(path.read_bytes())["generation"]}
        assert original["entry_id"] not in server._library.loaded_unverified
    finally:
        alias.rmdir()
