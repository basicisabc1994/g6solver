# SPDX-License-Identifier: Apache-2.0
"""Initial absence is normal; evidence of a lost library fails closed."""
import json
import os

import pytest

from tests.core.test_expose_inert_fu_repair2 import blocked, call


@pytest.fixture
def fresh(monkeypatch, tmp_path):
    from g6.abstraction import Library, server

    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "active.json"))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    monkeypatch.setattr(server.mcp, "run", lambda: None)
    return server


def invoke(monkeypatch, server, door, operation, arguments):
    if door == "mcp":
        return call(monkeypatch, server, operation, arguments)
    handler = getattr(server, operation)
    return json.loads(getattr(handler, "fn", handler)(**arguments))


@pytest.mark.parametrize("door", ["handler", "mcp"])
def test_no_evidence_reads_empty_and_exports_without_quarantine(monkeypatch, fresh, tmp_path, door):
    server = fresh
    server.main()
    board = invoke(monkeypatch, server, door, "leaderboard", {})
    assert "error" not in board and board["leaderboard"] == [], board
    reply = invoke(monkeypatch, server, door, "save_state", {"path": "backup.json"})
    assert reply.get("saved") == "backup.json", reply
    assert json.loads((tmp_path / "backup.json").read_bytes())["library"]["entries"] == []
    assert not (tmp_path / "active.json").exists()
    assert server._library._disk_error is None
    board = invoke(monkeypatch, server, door, "leaderboard", {})
    assert "error" not in board and board["leaderboard"] == [], board
    (tmp_path / "rows.json").write_text(json.dumps([
        {"x": i / 19, "score": -(i / 19 - .3) ** 2} for i in range(20)
    ]), encoding="utf-8")
    loaded = invoke(monkeypatch, server, door, "load_dataset", {
        "path": "rows.json", "objective": "score", "name": "toy"})
    assert loaded.get("loaded") == "toy", loaded
    assert (tmp_path / "active.json").exists()


@pytest.mark.parametrize("door", ["handler", "mcp"])
@pytest.mark.parametrize("evidence", ["generation", "token", "state-file", "record", "write"])
@pytest.mark.parametrize("missing", ["file", "member"])
def test_each_evidence_kind_refuses_missing_library(monkeypatch, fresh, tmp_path, door, evidence, missing):
    from g6.abstraction import ConcreteDomain

    server = fresh
    lib = server._library
    path = tmp_path / "active.json"
    key = os.path.normcase(os.path.realpath(path))
    # LEAD NOTE 2026-12-10 (exfu3 fu3 repair 3 correction, per-path evidence): each evidence kind now concerns
    # THE path being loaded (a generation seen at that path, a record naming that path, a write to that path),
    # so each kind still refuses; global or other-path evidence is a first run in
    # test_evidence_for_another_path_or_global_only_is_a_first_run below.
    if evidence == "generation":
        lib._generation = 1
        lib._observed_state_paths = {key}
    elif evidence == "token":
        lib._saved_generations[key] = 1
    elif evidence == "state-file":
        lib.save(str(path), {})
        server.main()
        path.unlink()
    elif evidence == "record":
        lib.domains = {"toy": ConcreteDomain.from_rows(
            [{"x": .2, "score": 1.}], objective="score", name="toy")}
        lib._saved_digests[key] = "0" * 64
    else:
        monkeypatch.delenv(server.STATE_ENV)
        saved = invoke(monkeypatch, server, door, "save_state", {"path": "active.json"})
        assert saved.get("saved") == "active.json", saved
        monkeypatch.setenv(server.STATE_ENV, str(path))
        path.unlink()
    if missing == "member":
        path.write_text(json.dumps({"version": 1, "generation": 2, "domains": {}}), encoding="utf-8")
    before = lib.to_state(lib.domains)
    damaged = path.read_bytes() if path.exists() else None
    for _ in range(2):
        reply = invoke(monkeypatch, server, door, "leaderboard", {})
        blocked(reply, "leaderboard", cause="Saved library missing")
        assert "Saved library missing" in reply["error"], reply
        assert lib.to_state(lib.domains) == before
        assert (path.read_bytes() if path.exists() else None) == damaged


@pytest.mark.parametrize("door", ["handler", "mcp"])
@pytest.mark.parametrize("evidence", ["generation", "record", "write"])
def test_evidence_for_another_path_or_global_only_is_a_first_run(monkeypatch, fresh, tmp_path, door, evidence):
    """LEAD NOTE 2026-12-10 (exfu3 per-path evidence): the twins of the kinds above, global or for another path."""
    from g6.abstraction import ConcreteDomain

    server = fresh
    lib = server._library
    path = tmp_path / "active.json"
    if evidence == "generation":
        lib._generation = 1
    elif evidence == "record":
        lib.domains = {"toy": ConcreteDomain.from_rows(
            [{"x": .2, "score": 1.}], objective="score", name="toy")}
    else:
        monkeypatch.delenv(server.STATE_ENV)
        saved = invoke(monkeypatch, server, door, "save_state", {"path": "receipt.json"})
        assert saved.get("saved") == "receipt.json", saved
        monkeypatch.setenv(server.STATE_ENV, str(path))
    for _ in range(2):
        reply = invoke(monkeypatch, server, door, "leaderboard", {})
        assert "error" not in reply, reply
        if evidence == "record":
            assert len(lib.domains["toy"].records) == 1


@pytest.mark.parametrize("door", ["handler", "mcp"])
def test_libraryless_record_appearing_after_startup_is_corrupt(monkeypatch, fresh, tmp_path, door):
    server = fresh
    server.main()
    (tmp_path / "active.json").write_text(
        '{"version":1,"generation":2,"domains":{}}', encoding="utf-8")
    reply = invoke(monkeypatch, server, door, "leaderboard", {})
    blocked(reply, "leaderboard", cause="Saved library missing")
    assert "Saved library missing" in reply["error"], reply
    assert not server._library.entries


@pytest.mark.parametrize("door", ["handler", "mcp"])
def test_existing_state_file_is_evidence_at_startup(monkeypatch, fresh, tmp_path, door):
    server = fresh
    (tmp_path / "active.json").write_text(
        '{"version":1,"generation":0,"domains":{}}', encoding="utf-8")
    server.main()
    reply = invoke(monkeypatch, server, door, "leaderboard", {})
    blocked(reply, "leaderboard", cause="Saved library missing")
    assert "Saved library missing" in reply["error"], reply


@pytest.mark.parametrize("door", ["handler", "mcp"])
def test_explicit_libraryless_load_without_token_preserves_records(monkeypatch, fresh, tmp_path, door):
    from g6.abstraction import ConcreteDomain

    server = fresh
    monkeypatch.delenv(server.STATE_ENV)
    server._library.domains = {"toy": ConcreteDomain.from_rows(
        [{"x": .2, "score": 1.}], objective="score", name="toy")}
    before = server._library.to_state(server._library.domains)
    assert not server._library._saved_generations
    (tmp_path / "source.json").write_text('{"version":1,"domains":{}}', encoding="utf-8")
    reply = invoke(monkeypatch, server, door, "load_state", {"path": "source.json"})
    blocked(reply, "load_state", cause="Saved library missing")
    assert server._library.to_state(server._library.domains) == before


@pytest.mark.parametrize("door", ["handler", "mcp"])
def test_initial_absence_does_not_hide_unsaved_records(monkeypatch, fresh, door):
    from g6.abstraction import ConcreteDomain

    server = fresh
    server.main()
    server._library.domains = {"toy": ConcreteDomain.from_rows(
        [{"x": .2, "score": 1.}], objective="score", name="toy")}
    assert not server._library._saved_generations
    # LEAD NOTE 2026-12-10 (exfu3 per-path evidence): unsaved in-session records are not evidence about the unseen
    # active path, so this is a first run; the records must survive it (never dropped or overwritten).
    for _ in range(2):
        reply = invoke(monkeypatch, server, door, "leaderboard", {})
        assert "error" not in reply, reply
        assert len(server._library.domains["toy"].records) == 1


@pytest.mark.parametrize("door", ["handler", "mcp"])
def test_first_active_save_retires_initial_absence(monkeypatch, fresh, tmp_path, door):
    server = fresh
    server.main()
    saved = invoke(monkeypatch, server, door, "save_state", {"path": "active.json"})
    assert saved.get("saved") == "active.json", saved
    (tmp_path / "active.json").unlink()
    reply = invoke(monkeypatch, server, door, "leaderboard", {})
    blocked(reply, "leaderboard", cause="Saved library missing")
    assert not (tmp_path / "active.json").exists()


@pytest.mark.parametrize("door", ["handler", "mcp"])
def test_export_receipt_refusal_names_receipt_and_retirement(monkeypatch, fresh, tmp_path, door):
    from g6.abstraction import Library

    server = fresh
    monkeypatch.delenv(server.STATE_ENV)
    for attempt in range(2):
        saved = invoke(monkeypatch, server, door, "save_state", {"path": "backup.json"})
        assert saved.get("saved") == "backup.json", saved
        if not attempt:
            older = (tmp_path / "backup.json").read_bytes()
    (tmp_path / "backup.json").write_bytes(older)
    reply = invoke(monkeypatch, server, door, "load_state", {"path": "backup.json"})
    blocked(reply, "load_state")
    assert "export receipt" in reply["error"].lower(), reply
    assert "backup.json" in reply["error"], reply
    assert "restart" in reply["error"].lower() and "retire" in reply["error"].lower(), reply
    assert "restore the current state file" not in reply["error"], reply
    assert (tmp_path / "backup.json").read_bytes() == older
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    server.main()
    loaded = invoke(monkeypatch, server, door, "load_state", {"path": "backup.json"})
    assert loaded.get("loaded") == "backup.json", loaded
