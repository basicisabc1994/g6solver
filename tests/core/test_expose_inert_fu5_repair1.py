# SPDX-License-Identifier: Apache-2.0
"""MCP regressions for identity-bound evidence and spelling-bound floors."""
import ast
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import threading

import pytest

from tests.core.test_expose_inert_fu_repair2 import call, setup as setup
from tests.core.test_expose_inert_fu4_repair1 import CORRUPT, allow_files, refused
from tests.core.test_expose_inert_fu4_repair2 import own_write

NOT_TIGHTENED = "G6_E_ABSTRACTION_NOT_TIGHTENED"


def save(monkeypatch, server, name):
    reply = call(monkeypatch, server, "save_state", {"path": name})
    assert reply.get("saved") == name, reply


def test_floor_merge_preserves_publication_identity():
    from g6.abstraction import Library

    library = Library()
    publication = library._publication
    library._raise_floors({"state.json": (1, "a" * 64)})
    assert library._publication is publication
    assert library._receipt_floors["state.json"] == (1, "a" * 64)


def test_floor_copies_are_independent_and_merge_never_lowers():
    from g6.abstraction import Library

    library = Library()
    library._raise_floors({"state.json": (2, "a" * 64)})
    fork, snapshot = library.fork(), library.snapshot()
    publication = library._publication
    library._raise_floors({"state.json": (1, "b" * 64), "other.json": (1, "c" * 64)})
    assert library._publication is publication
    assert library._receipt_floors == {"state.json": (2, "a" * 64), "other.json": (1, "c" * 64)}
    for copy in (fork, snapshot):
        assert copy._receipt_floors == {"state.json": (2, "a" * 64)}
        library._raise_floors(copy._receipt_floors)
    assert library._receipt_floors["other.json"] == (1, "c" * 64)


@pytest.mark.parametrize("damage", ["missing-library", "negative", "bool", "string", "null", "list", "fork"])
def test_corruption_precedes_floor_refusal(monkeypatch, damage):
    from g6.abstraction import Library
    from g6.abstraction.library import SavedLibraryCorruptError

    library = Library()
    state = library.to_state({})
    state["generation"] = 2
    library._raise_floors({"state.json": (2, Library._state_digest(state))})
    monkeypatch.setattr(library, "_parent_identity", lambda path: None)
    if damage == "missing-library":
        state.pop("library")
        state["generation"] = 1
    elif damage == "fork":
        state["library"]["mu"] = 0.6
    else:
        state["generation"] = {"negative": -1, "bool": True, "string": "1", "null": None, "list": []}[damage]
    with pytest.raises(SavedLibraryCorruptError):
        library._check_saved_state(state, "state.json")
    if damage != "fork":
        with pytest.raises(SavedLibraryCorruptError):
            Library._from_state(state, "state.json")


def test_mcp_concurrently_superseded_save_is_still_refused(monkeypatch, setup, tmp_path):
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "state.json"))
    ready, resume = threading.Event(), threading.Event()
    guarded = server._guarded_reply

    def pause(name, build):
        reply = guarded(name, build)
        if name == "save_state" and json.loads(reply).get("saved"):
            ready.set()
            assert resume.wait(15)
        return reply

    monkeypatch.setattr(server, "_guarded_reply", pause)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(call, monkeypatch, server, "save_state", {"path": "state.json"})
        try:
            assert ready.wait(15)
            own_write(monkeypatch, server, 41)
            winner = (tmp_path / "state.json").read_bytes()
        finally:
            resume.set()
        reply = pending.result(timeout=30)
    refused(reply, "save_state", NOT_TIGHTENED)
    assert reply["superseded"] is True and "saved" not in reply
    assert reply["warning_card"]["message"] == (
        "The reply's publication was superseded; revalidate before use.")
    assert (tmp_path / "state.json").read_bytes() == winner


@pytest.mark.parametrize("door", ["save", "export", "load", "refresh"])
def test_each_receipt_raises_process_floor(monkeypatch, setup, tmp_path, door):
    from g6.abstraction import Library

    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    if door != "save":
        save(monkeypatch, server, active.name)
    if door == "refresh":
        writer, domains = Library.load(str(active))
        writer.save(str(active), domains)
    issued = []
    advance = Library._advance_receipts

    def inspect(library, paths):
        for named in paths:
            record = library._receipt_floors[named]
            state = json.loads(Path(named).read_bytes())
            assert set(state) == {"version", "generation", "library", "domains"}
            assert record == (state["generation"], Library._state_digest(state))
            issued.append(named)
        return advance(library, paths)

    monkeypatch.setattr(Library, "_advance_receipts", inspect)
    if door == "load":
        reply = call(monkeypatch, server, "load_state", {"path": active.name})
        assert reply.get("loaded"), reply
    elif door == "refresh":
        call(monkeypatch, server, "describe_domain", {"name": "toy"})
    else:
        save(monkeypatch, server, "copy.json" if door == "export" else active.name)
    assert issued


@pytest.mark.parametrize("door", ["save", "export"])
@pytest.mark.parametrize("fault", ["write", "fsync"])
def test_state_write_failure_issues_no_receipt_and_preserves_bytes(monkeypatch, setup, tmp_path, door, fault):
    from g6.abstraction import Library
    from g6.abstraction import library as module

    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    save(monkeypatch, server, active.name)
    before = active.read_bytes()
    tokens = dict(server._library._saved_generations)
    issued = []
    advance = Library._advance_receipts

    def fail_write(*args, **kwargs):
        raise OSError("state storage unavailable")

    def inspect(library, paths):
        issued.extend(named for named in paths
                      if library._receipt_floors[named][0] != tokens.get(named))
        return advance(library, paths)

    target = tmp_path / "copy.json"
    monkeypatch.setattr(module.os if fault == "fsync" else module.json,
                        "fsync" if fault == "fsync" else "dump", fail_write)
    monkeypatch.setattr(Library, "_advance_receipts", inspect)
    operation = "save_state"
    reply = call(monkeypatch, server, operation,
                 {"path": active.name if door == "save" else target.name})
    refused(reply, operation, NOT_TIGHTENED)
    assert "superseded" not in reply
    assert issued == []
    assert server._library._saved_generations == tokens
    assert active.read_bytes() == before
    assert not target.exists()


@pytest.mark.parametrize("record", ["rollback", "fork", "export"])
def test_mcp_replaced_folder_keeps_floor(monkeypatch, setup, tmp_path, record):
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    folder = tmp_path / "active"
    folder.mkdir()
    active = folder / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    save(monkeypatch, server, "active/state.json")
    first = active.read_bytes()
    own_write(monkeypatch, server, 41)
    key = server._library._state_key(str(active))
    receipt = (server._library._saved_generations[key], server._library._saved_digests[key])
    if record == "export":
        folder = tmp_path / "backup"
        folder.mkdir()
        target = folder / "copy.json"
        save(monkeypatch, server, "backup/copy.json")
        first = target.read_bytes()
        save(monkeypatch, server, "backup/copy.json")
        key = server._library._state_key(str(target))
        receipt = (server._library._saved_generations[key], server._library._saved_digests[key])
    else:
        target = active
    newer = target.read_bytes()
    folder.rename(folder.with_name(folder.name + "_old"))
    folder.mkdir()
    if record == "fork":
        changed = json.loads(newer)
        changed["library"]["mu"] = 0.6
        target.write_text(json.dumps(changed), encoding="utf-8")
    else:
        target.write_bytes(first)
    before = target.read_bytes()
    door = "load_state" if record == "export" else "describe_domain"
    args = {"path": "backup/copy.json"} if record == "export" else {"name": "toy"}
    for _ in range(2):
        refused(call(monkeypatch, server, door, args), door,
                CORRUPT if record == "fork" else NOT_TIGHTENED)
    assert key not in server._library._saved_generations
    assert server._library._receipt_floors[key] == receipt
    assert target.read_bytes() == before


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions are required")
def test_mcp_retired_name_returns_as_active_save(monkeypatch, setup, tmp_path):
    import _winapi

    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    real, other, alias = (tmp_path / name for name in ("real", "other", "junction"))
    real.mkdir()
    other.mkdir()
    active = real / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    try:
        _winapi.CreateJunction(str(real), str(alias))
        save(monkeypatch, server, "real/state.json")
        assert call(monkeypatch, server, "load_state", {"path": "junction/state.json"}).get("loaded")
        own_write(monkeypatch, server, 41)
        key = server._library._state_key(str(alias / "state.json"))
        floor = server._library._receipt_floors[key]
        alias.rmdir()
        _winapi.CreateJunction(str(other), str(alias))
        assert call(monkeypatch, server, "describe_domain", {"name": "toy"}).get("n_records") == 41
        assert key not in server._library._saved_generations
        assert server._library._receipt_floors[key] == floor
        alias.rmdir()
        _winapi.CreateJunction(str(real), str(alias))
        before = json.loads(active.read_bytes())["generation"]
        save(monkeypatch, server, "junction/state.json")
        assert json.loads(active.read_bytes())["generation"] == before + 1
        assert server._library._receipt_floors[key][0] == before + 1
        assert server._library._saved_generations[key] == before + 1
    finally:
        if alias.is_junction():
            alias.rmdir()


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions are required")
@pytest.mark.parametrize("use_acl", [False, True])
def test_mcp_unknown_provenance_never_joins(monkeypatch, setup, tmp_path, use_acl):
    import _winapi
    from g6.abstraction import Library
    from tests._review_expose4fu3.acl_fixture import control_rights, deny, restore

    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    sub, other, alias = (tmp_path / name for name in ("sub", "other", "junction"))
    real = sub / "real"
    real.mkdir(parents=True)
    other.mkdir()
    control = control_rights() if use_acl else None
    try:
        _winapi.CreateJunction(str(real), str(alias))
        save(monkeypatch, server, "other/state.json")
        save(monkeypatch, server, "sub/real/state.json")
        save(monkeypatch, server, "sub/real/state.json")
        key = server._library._state_key(str(alias / "state.json"))
        identity = Library._parent_identity
        with monkeypatch.context() as patch:
            if use_acl:
                deny(real, "(RA)", control)
                deny(sub, "(RD)", control)
                with pytest.raises(OSError):
                    os.stat(alias)
            else:
                patch.setattr(Library, "_parent_identity", staticmethod(
                    lambda path: None if path == key else identity(path)))
            loaded = call(monkeypatch, server, "load_state", {"path": "junction/state.json"})
            assert loaded.get("loaded"), loaded
            lib = server._library
            assert lib._receipt_entries[key] is None
            assert lib._receipt_floors[key][0] == 2
            # Unknown evidence cannot donate a receipt or receive an alias refresh.
            assert lib._entry_aliases(key) == {key}
            assert key not in lib._entry_aliases(lib._state_key(str(real / "state.json")))
        if use_acl:
            restore([sub, real], control)
        alias.rmdir()
        _winapi.CreateJunction(str(other), str(alias))
        reply = call(monkeypatch, server, "load_state", {"path": "other/state.json"})
        assert reply.get("loaded") == "other/state.json", reply
        assert key not in lib._saved_generations and key not in lib._receipt_entries
        assert lib._receipt_floors[key][0] == 2
    finally:
        try:
            if use_acl:
                restore([sub, real], control)  # also asserts no DENY ACE remains
        finally:
            if alias.is_junction():
                alias.rmdir()


def test_mcp_restart_accepts_rolled_back_copy(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library

    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    folder = tmp_path / "backup"
    folder.mkdir()
    active = tmp_path / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    save(monkeypatch, server, active.name)
    save(monkeypatch, server, "backup/copy.json")
    target = folder / "copy.json"
    older = target.read_bytes()
    save(monkeypatch, server, "backup/copy.json")
    key = server._library._state_key(str(target))
    folder.rename(folder.with_name("backup_old"))
    folder.mkdir()
    target.write_bytes(older)
    refused(call(monkeypatch, server, "load_state", {"path": "backup/copy.json"}), "load_state", NOT_TIGHTENED)
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    monkeypatch.setattr(server.mcp, "run", lambda: None)
    server.main()
    assert key not in server._library._receipt_floors
    loaded = call(monkeypatch, server, "load_state", {"path": "backup/copy.json"})
    assert loaded.get("loaded") == "backup/copy.json", loaded
    assert target.read_bytes() == older


def test_mcp_identical_folder_replacement_keeps_trust(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    folder = tmp_path / "active"
    folder.mkdir()
    active = folder / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    save(monkeypatch, server, "active/state.json")
    before = active.read_bytes()
    key = server._library._state_key(str(active))
    floor = server._library._receipt_floors[key]
    folder.rename(folder.with_name("active_old"))
    folder.mkdir()
    active.write_bytes(before)
    reply = call(monkeypatch, server, "describe_domain", {"name": "toy"})
    assert reply.get("n_records") == 40, reply
    assert original["entry_id"] not in server._library.loaded_unverified
    assert server._library._receipt_floors[key] == floor
    assert server._library._receipt_entries[key] == server._library._parent_identity(key)
    assert active.read_bytes() == before


def test_mcp_stale_candidate_cannot_lower_retired_floor(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    save(monkeypatch, server, active.name)
    folder = tmp_path / "backup"
    folder.mkdir()
    target = folder / "copy.json"
    save(monkeypatch, server, "backup/copy.json")
    older = target.read_bytes()
    save(monkeypatch, server, "backup/copy.json")
    key = server._library._state_key(str(target))
    floor = server._library._receipt_floors[key]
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
            folder.rename(folder.with_name("backup_old"))
            folder.mkdir()
            target.write_bytes(older)
            refused(call(monkeypatch, server, "load_state", {"path": "backup/copy.json"}),
                    "load_state", NOT_TIGHTENED)
        finally:
            resume.set()
        committed = pending.result(timeout=30)
    assert committed.get("completion_state") == "qualified-draft", committed
    assert server._library._receipt_floors[key] == floor
    assert key not in server._library._saved_generations
    refused(call(monkeypatch, server, "load_state", {"path": "backup/copy.json"}), "load_state", NOT_TIGHTENED)
    assert target.read_bytes() == older


def test_mcp_same_generation_disk_change_is_corrupt(monkeypatch, setup, tmp_path):
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    save(monkeypatch, server, active.name)
    state = json.loads(active.read_bytes())
    state["library"]["mu"] = 0.6
    active.write_text(json.dumps(state), encoding="utf-8")
    before = active.read_bytes()
    refused(call(monkeypatch, server, "save_state", {"path": "export.json"}), "save_state", CORRUPT)
    assert active.read_bytes() == before and not (tmp_path / "export.json").exists()
    assert not (tmp_path / "export.json.lock").exists()


def test_receipt_write_site_inventory():
    """All six issue sites use one floor-raising helper; new raw writes fail."""
    from g6.abstraction import library, server

    calls = []
    writes = []
    transfers = []
    for module in (library, server):
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        for function in (node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))):
            for node in ast.walk(function):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if node.func.attr == "_issue_receipts":
                        calls.append((module.__name__.rsplit(".", 1)[-1], function.name))
                    if (node.func.attr in {"update", "setdefault", "__setitem__"}
                            and isinstance(node.func.value, ast.Attribute)
                            and node.func.value.attr in {"_saved_generations", "_saved_digests"}):
                        writes.append((function.name, ast.unparse(node)))
                if (isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store)
                        and isinstance(node.value, ast.Attribute)
                        and node.value.attr in {"_saved_generations", "_saved_digests"}):
                    writes.append((function.name, ast.unparse(node)))
                if isinstance(node, ast.keyword) and node.arg in {"_saved_generations", "_saved_digests"}:
                    transfers.append((function.name, node.arg))
                if (isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
                        and node.attr in {"_saved_generations", "_saved_digests"}):
                    transfers.append((function.name, node.attr))
    assert sorted(calls) == sorted([
        ("library", "_refreshed_receipts"), ("library", "save"), ("library", "save"),
        ("library", "_from_state"), ("server", "_commit_locked"), ("server", "_commit_locked")])
    assert sorted(writes) == sorted([
        ("_issue_receipts", "self._saved_digests[named]"),
        ("_issue_receipts", "self._saved_generations[named]"),
        # Existing fault-injection pins remain in save, after the helper issued
        # the same receipt and floor. These are deliberate reaffirmations.
        ("save", "self._saved_generations[path]"),
        ("save", "self._saved_generations.update(dict.fromkeys(aliases, generation))"),
    ]), writes
    expected_transfers = [("__init__", "_saved_generations")]
    for name in ("_advance_receipts", "_discard_retargeted_receipts", "_merge_evidence",
                 "_refresh_from_disk", "reconcile_from_disk", "_commit_locked"):
        expected_transfers.extend((name, attr) for attr in ("_saved_generations", "_saved_digests"))
    assert Counter(transfers) == Counter(expected_transfers), transfers
    helper = ast.parse(Path(library.__file__).read_text(encoding="utf-8"))
    issue = next(node for node in ast.walk(helper) if isinstance(node, ast.FunctionDef) and node.name == "_issue_receipts")
    assert any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
               and node.func.attr == "_raise_floors" for node in ast.walk(issue))
    # Check control flow around the two retained fault pins: each is preceded
    # in its own branch by the common issue, with exactly the same generation.
    save_node = next(node for node in ast.walk(helper) if isinstance(node, ast.FunctionDef) and node.name == "save")
    pinned = 0
    for block in ast.walk(save_node):
        for statements in (value for _, value in ast.iter_fields(block) if isinstance(value, list)):
            for index, statement in enumerate(statements):
                if not isinstance(statement, (ast.Assign, ast.Expr)):
                    continue
                source = ast.unparse(statement)
                if source not in {"self._saved_generations[path] = generation",
                                  "self._saved_generations.update(dict.fromkeys(aliases, generation))"}:
                    continue
                assert any(ast.unparse(previous) ==
                           "self._issue_receipts(aliases, generation, self._state_digest(state))"
                           for previous in statements[:index])
                pinned += 1
    assert pinned == 2


# LEAD NOTE 2026-12-11 (exfu5 doubles): save() called without named_paths behaves exactly as it did
# before the keyword existed. This node runs unchanged at 3c44af7d, where save() had no named_paths.
def test_save_without_named_paths_behaves_as_before(tmp_path):
    from g6.abstraction import Library

    path = str(tmp_path / "state.json")
    library = Library()
    for generation in (1, 2):
        library.save(path, {})
        expected = {**library.to_state({}), "generation": generation}
        assert Path(path).read_bytes() == json.dumps(expected).encode("utf-8")
    reloaded, domains = Library.load(path)
    assert reloaded.to_state(domains) == library.to_state({})
    assert library._saved_generations[library._state_key(path)] == 2
