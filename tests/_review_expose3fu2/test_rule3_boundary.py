"""(b)/(c): rule 3's startup/in-session boundary.

In session a missing saved library is LIBRARY_CORRUPT ("Saved library missing").
The product decides "startup" by "this facade holds no durable token yet"
(library.py _check_saved_state). These nodes are in session but hold no token.
"""
import json

from support_r2 import CORRUPT, allow_files, call, envelope, setup  # noqa: F401


def libraryless(server, generation=3):
    state = server._library.to_state(server._domains)
    del state["library"]
    state["generation"] = generation
    return json.dumps(state)


def test_in_session_explicit_load_of_libraryless_file_is_corrupt(monkeypatch, setup, tmp_path):
    """Autosave off, unsaved evaluated work, then an explicit load_state."""
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    (tmp_path / "src.json").write_text(libraryless(server), encoding="utf-8")
    assert not server._library._saved_generations
    reply = call(monkeypatch, server, "load_state", {"path": "src.json"})
    envelope(reply, "load_state", codes=(CORRUPT,))
    assert "Saved library missing" in reply.get("error", ""), reply
    assert original["entry_id"] in server._library.entries


def test_in_session_libraryless_active_file_after_empty_first_run_is_corrupt(monkeypatch, tmp_path):
    """Autosave on, first run without a file, then a library-less record appears in session."""
    from g6.abstraction import Library, server
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "state.json"))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    monkeypatch.setattr(server.mcp, "run", lambda: None)
    server.main()
    (tmp_path / "state.json").write_text(json.dumps({"version": 1, "generation": 2, "domains": {}}),
                                         encoding="utf-8")
    reply = call(monkeypatch, server, "leaderboard", {})
    envelope(reply, "leaderboard", codes=(CORRUPT,))
    assert "Saved library missing" in reply.get("error", ""), reply


def test_control_explicit_load_with_prior_save_is_corrupt(monkeypatch, setup, tmp_path):
    """Control: the same load after one confirmed save is refused as corrupt."""
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    saved = call(monkeypatch, server, "save_state", {"path": "backup.json"})
    assert saved.get("saved") == "backup.json", saved
    (tmp_path / "src.json").write_text(libraryless(server), encoding="utf-8")
    reply = call(monkeypatch, server, "load_state", {"path": "src.json"})
    envelope(reply, "load_state", codes=(CORRUPT,))
    assert "Saved library missing" in reply.get("error", ""), reply
    assert original["entry_id"] in server._library.entries
