# SPDX-License-Identifier: Apache-2.0
"""Directory-entry lineage and concurrent refused observations through MCP."""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
import subprocess
import threading

import pytest

from tests.core.test_expose_inert_fu_repair2 import call, setup as setup
from tests.core.test_expose_inert_fu4_repair1 import CORRUPT, allow_files, refused


def own_write(monkeypatch, server, count):
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.31}', "objective": -0.0001})
    assert reply.get("n_records") == count, reply


def writer(monkeypatch, server, path, count):
    from g6.abstraction import Library

    spec = importlib.util.spec_from_file_location("g6.abstraction.entry_writer", server.__file__)
    other = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(other)
    other._library, other._domains = Library.load(str(path))
    own_write(monkeypatch, other, count)


def generation(path):
    return json.loads(path.read_bytes())["generation"]


def junction(target, alias):
    if os.name != "nt":
        pytest.skip("Windows junctions are required")
    import _winapi

    try:
        _winapi.CreateJunction(str(target), str(alias))
    except OSError:
        if alias.is_junction():
            alias.rmdir()
        pytest.skip("A junction cannot be made in this fixture")


@pytest.fixture
def held(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    folder = tmp_path / "real"
    folder.mkdir()
    alias = tmp_path / "junction"
    junction(folder, alias)
    try:
        allow_files(monkeypatch, server, tmp_path)
        path = folder / "state.json"
        via_alias = alias / path.name
        monkeypatch.setenv(server.STATE_ENV, str(path))
        saved = call(monkeypatch, server, "save_state", {"path": "real/state.json"})
        assert saved.get("saved") == "real/state.json", saved
        loaded = call(monkeypatch, server, "load_state", {"path": "junction/state.json"})
        assert loaded.get("loaded") == "junction/state.json", loaded
        keys = {server._library._state_key(str(p)) for p in (path, via_alias)}
        assert len(keys) == 2
        assert {server._library._saved_generations[k] for k in keys} == {1}
        yield server, original, path, via_alias, keys
    finally:
        if alias.is_junction():
            alias.rmdir()


@pytest.mark.parametrize("select_alias", [False, True])
def test_mcp_own_save_refreshes_held_spellings(monkeypatch, held, select_alias):
    server, original, path, via_alias, keys = held
    own_write(monkeypatch, server, 41)
    assert generation(path) == 2
    expected = 2
    if select_alias:
        monkeypatch.setenv(server.STATE_ENV, str(via_alias))
        own_write(monkeypatch, server, 42)
        assert generation(path) == 3
        expected = 3
        assert original["entry_id"] not in server._library.loaded_unverified
    assert {server._library._saved_generations[k] for k in keys} == {expected}
    assert len({server._library._saved_digests[k] for k in keys}) == 1
    assert all(server._library._saved_digests[k] for k in keys)


def test_mcp_first_run_export_through_junction(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    folder = tmp_path / "real"
    folder.mkdir()
    alias = tmp_path / "junction"
    junction(folder, alias)
    try:
        allow_files(monkeypatch, server, tmp_path)
        path = folder / "state.json"
        monkeypatch.setenv(server.STATE_ENV, str(path))
        saved = call(monkeypatch, server, "save_state", {"path": "junction/state.json"})
        assert saved.get("saved") == "junction/state.json", saved
        assert generation(path) == 1
        own_write(monkeypatch, server, 41)
        assert generation(path) == 2
        assert original["entry_id"] not in server._library.loaded_unverified
        keys = {server._library._state_key(str(p)) for p in (path, alias / path.name)}
        assert {server._library._saved_generations[k] for k in keys} == {2}
    finally:
        alias.rmdir()


@pytest.mark.skipif(os.name != "nt", reason="Windows hard links are required")
@pytest.mark.parametrize("follow_writer", [False, True])
def test_mcp_hard_link_export_keeps_independent_receipts(monkeypatch, setup, tmp_path, follow_writer):
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    path = tmp_path / "state.json"
    backup = tmp_path / "backup.json"
    monkeypatch.setenv(server.STATE_ENV, str(path))
    own_write(monkeypatch, server, 41)
    try:
        os.link(path, backup)
    except OSError:
        pytest.skip("A hard link cannot be made in this fixture")
    try:
        library = server._library
        key, backup_key = (library._state_key(str(p)) for p in (path, backup))
        before = path.read_bytes()
        receipt = (library._saved_generations[key], library._saved_digests[key])
        saved = call(monkeypatch, server, "save_state", {"path": backup.name})
        assert saved.get("saved") == backup.name, saved
        assert path.read_bytes() == before
        assert (library._saved_generations[key], library._saved_digests[key]) == receipt
        assert generation(backup) == library._saved_generations[backup_key] == 2
        assert library._saved_digests[backup_key] == library._state_digest(json.loads(backup.read_bytes()))
        backup_bytes = backup.read_bytes()
        backup_receipt = (library._saved_generations[backup_key], library._saved_digests[backup_key])
        if follow_writer:
            # Bring the active file to generation 3, distinct from backup's 2.
            writer(monkeypatch, server, path, 42)
            writer(monkeypatch, server, path, 43)
            reply = call(monkeypatch, server, "describe_domain", {"name": "toy"})
            assert reply.get("n_records") == 43, reply
            assert library._saved_generations[key] == 3
            assert backup.read_bytes() == backup_bytes
            assert (library._saved_generations[backup_key], library._saved_digests[backup_key]) == backup_receipt
        else:
            loaded = call(monkeypatch, server, "load_state", {"path": backup.name})
            assert loaded.get("loaded") == backup.name, loaded
    finally:
        backup.unlink(missing_ok=True)


def test_mcp_junction_retarget_after_own_save_keeps_named_evidence(monkeypatch, held, tmp_path):
    server, _, path, via_alias, keys = held
    own_write(monkeypatch, server, 41)
    before = path.read_bytes()
    receipts = {k: server._library._saved_generations[k] for k in keys}
    other = tmp_path / "other"
    other.mkdir()
    via_alias.parent.rmdir()
    junction(other, via_alias.parent)
    monkeypatch.setenv(server.STATE_ENV, str(via_alias))
    reply = call(monkeypatch, server, "describe_domain", {"name": "toy"})
    refused(reply, "describe_domain", CORRUPT)
    assert "Saved library missing" in reply["error"]
    assert not (other / path.name).exists()
    assert list(other.iterdir()) == []
    assert path.read_bytes() == before
    assert {k: server._library._saved_generations[k] for k in keys} == receipts


def test_mcp_own_save_exceeds_higher_joined_receipt(monkeypatch, held):
    from g6.abstraction import Library

    server, _, path, via_alias, keys = held
    real_save = Library.save
    alias_key = server._library._state_key(str(via_alias))
    injected = []

    def higher_receipt(candidate, target, domains, **kwargs):
        # Inject a held high-water mark at the persistence boundary, after the
        # operation's normal active-file refresh and before the locked join.
        candidate._saved_generations[alias_key] = 7
        injected.append(True)
        return real_save(candidate, target, domains, **kwargs)

    monkeypatch.setattr(Library, "save", higher_receipt)
    saved = call(monkeypatch, server, "save_state", {"path": "real/state.json"})
    assert injected
    assert saved.get("saved") == "real/state.json", saved
    assert generation(path) == 8
    assert {server._library._saved_generations[k] for k in keys} == {8}


def icacls(*args):
    return subprocess.run(["icacls", *map(str, args)], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=30).returncode


@pytest.mark.skipif(os.name != "nt", reason="Windows fixture ACLs are required")
@pytest.mark.parametrize("deny_parent", [False, True])
@pytest.mark.parametrize("door", ["describe_domain", "load_state"])
def test_mcp_unreadable_held_a_never_blocks_b(monkeypatch, setup, tmp_path, deny_parent, door):
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    own_write(monkeypatch, server, 41)
    folder = tmp_path / "held"
    folder.mkdir()
    held_path = folder / ("state.json" if deny_parent else "a.json")
    saved = call(monkeypatch, server, "save_state", {"path": "held/" + held_path.name})
    assert saved.get("saved") == "held/" + held_path.name, saved
    key = server._library._state_key(str(held_path))
    receipt = (server._library._saved_generations[key], server._library._saved_digests[key])
    try:
        rights = "*S-1-1-0:(RD,RA,REA)" if deny_parent else "*S-1-1-0:(RD)"
        if icacls(held_path, "/deny", "*S-1-1-0:(R,RA,REA)") or icacls(folder, "/deny", rights):
            pytest.skip("A deny ACE cannot be set on this test-owned fixture")
        try:
            os.stat(folder if deny_parent else held_path)
        except PermissionError:
            pass
        else:
            pytest.skip("The fixture remains readable under its deny ACE")
        writer(monkeypatch, server, active, 42)
        args = {"name": "toy"} if door == "describe_domain" else {"path": active.name}
        reply = call(monkeypatch, server, door, args)
        assert reply.get("completion_state") != "blocked-escalated", reply
        if door == "describe_domain":
            assert reply.get("n_records") == 42, reply
        else:
            assert reply.get("loaded") == active.name, reply
        assert (server._library._saved_generations[key], server._library._saved_digests[key]) == receipt
    finally:
        try:
            assert icacls(folder, "/remove:d", "*S-1-1-0") == 0
        finally:
            assert icacls(held_path, "/remove:d", "*S-1-1-0") == 0


@pytest.mark.parametrize("record", ["unreadable", "libraryless"])
def test_mcp_refused_observation_survives_earlier_candidate(monkeypatch, setup, tmp_path, record):
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    target = tmp_path / "observed.json"
    target.write_text('{"version":1,' if record == "unreadable"
                      else '{"version":1,"generation":2,"domains":{}}', encoding="utf-8")
    ready, resume = threading.Event(), threading.Event()
    evaluate = server._library.evaluate

    def pause(*args, **kwargs):
        result = evaluate(*args, **kwargs)
        if kwargs.get("notes") == "revalidation":
            ready.set()
            assert resume.wait(15)
        return result

    monkeypatch.setattr(server._library, "evaluate", pause)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(call, monkeypatch, server, "revalidate",
                              {"entry_id": original["entry_id"], "budget": 10})
        try:
            assert ready.wait(15)
            first = call(monkeypatch, server, "load_state", {"path": target.name})
            assert first.get("completion_state") == "blocked-escalated", first
            assert first.get("loaded") is None, first
        finally:
            resume.set()
        committed = pending.result(timeout=30)
    assert committed.get("completion_state") == "qualified-draft", committed
    target.unlink()
    reply = call(monkeypatch, server, "load_state", {"path": target.name})
    refused(reply, "load_state", CORRUPT)
    assert "Saved library missing" in reply["error"]
