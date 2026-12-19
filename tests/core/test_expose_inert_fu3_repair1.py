# SPDX-License-Identifier: Apache-2.0
"""Disk authority and recovery through the registered abstraction MCP doors."""
import inspect
import json
import os
import sys
from contextlib import contextmanager

import pytest

from tests.core.test_expose_inert_fu_repair2 import blocked, call, setup as _setup, state


@pytest.fixture
def setup(monkeypatch):
    return _setup.__wrapped__(monkeypatch)


def key(path):
    return os.path.normcase(os.path.realpath(path))


def test_1_loaded_cache_is_miss(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    call(monkeypatch, server, "load_state", {"path": str(path)})
    reply = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps(original["spec"]), "domain": "toy", "budget": 20})
    assert reply["entry_id"] != original["entry_id"]
    assert reply["entry_id"] not in server._library.loaded_unverified
    assert original["entry_id"] in server._library.loaded_unverified


@pytest.mark.parametrize("operation", ["leaderboard", "record_evaluation"])
def test_2_same_generation_corruption_blocks(monkeypatch, setup, tmp_path, operation):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    data = json.loads(path.read_text())
    data["library"]["entries"][0]["notes"] = "changed without generation"
    path.write_text(json.dumps(data), encoding="utf-8")
    damaged = path.read_bytes()
    args = {} if operation == "leaderboard" else {
        "domain": "toy", "config_json": '{"x":0.3}', "objective": 0.}
    blocked(call(monkeypatch, server, operation, args), operation,
            cause="Saved library content changed without a new generation")
    assert path.read_bytes() == damaged
    assert server._library.get(original["entry_id"]).notes == original["notes"]
    assert server._library._disk_error


def test_2_explicit_load_cannot_adopt_same_generation_decode_race(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, _, _ = setup
    path = state(monkeypatch, server, tmp_path)
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    loading = Library.load.__func__

    def replace_after_decode(cls, source):
        result = loading(cls, source)
        data = json.loads(path.read_text())
        data["library"]["entries"][0]["notes"] = "same-generation decode race"
        path.write_text(json.dumps(data), encoding="utf-8")
        return result

    monkeypatch.setattr(Library, "load", classmethod(replace_after_decode))
    blocked(call(monkeypatch, server, "load_state", {"path": str(path)}), "load_state",
            cause="Saved library content changed without a new generation")
    assert server._library._disk_error
    damaged = path.read_bytes()
    blocked(call(monkeypatch, server, "leaderboard", {}), "leaderboard",
            cause="Saved library content changed without a new generation")
    assert path.read_bytes() == damaged


@pytest.mark.parametrize("damage", ["counter", "trace_len", "status"])
def test_3_corrupt_startup_revalidate_preserves_parent(monkeypatch, setup, tmp_path, damage):
    from g6.abstraction import Library
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    data = json.loads(path.read_text())
    if damage == "counter":
        data["library"][damage] = 0
    else:
        data["library"]["entries"][0][damage] = {"wrong": True}
    path.write_text(json.dumps(data), encoding="utf-8")
    damaged = path.read_bytes()
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    monkeypatch.setattr(server.mcp, "run", lambda: None)
    server.main()
    blocked(call(monkeypatch, server, "revalidate", {
        "entry_id": original["entry_id"], "budget": 20}), "revalidate")
    assert server._library._disk_error
    assert path.read_bytes() == damaged


HANDLERS = {
    "load_dataset": {"path": "rows.json", "objective": "score"},
    "describe_domain": {"name": "toy"}, "list_combinators": {},
    "propose_abstraction": {"spec_json": "{}"},
    "evaluate_abstraction": {"spec_json": "{}"},
    "find_counterexamples": {"entry_id": "missing"},
    "refine_abstraction": {"entry_id": "missing"}, "leaderboard": {},
    "advise_pruning": {"entry_id": "missing", "candidates_json": "[]"},
    "record_evaluation": {"domain": "toy", "config_json": "{}", "objective": 0.},
    "revalidate": {"entry_id": "missing"}, "lift_abstraction": {"entry_id": "missing"},
    "tighten_abstraction": {"entry_id": "missing"}, "self_debug": {}, "diagnose": {},
    "save_state": {"path": "state.json"}, "load_state": {"path": "state.json"},
}


@pytest.mark.parametrize("error", [OSError, AttributeError, TypeError, RuntimeError])
@pytest.mark.parametrize("operation", HANDLERS)
def test_4_every_registered_handler_envelopes_exceptions(monkeypatch, setup, operation, error):
    server, _, _ = setup
    # Inventory the SDK's actual registrations; a new handler must join this test.
    assert set(server.mcp._tool_manager._tools) == set(HANDLERS)

    def fail(*args, **kwargs):
        raise error("finite handler dependency fault")

    for name in ("_read_library", "_Operation", "_file_path", "_j"):
        monkeypatch.setattr(server, name, fail)
    blocked(call(monkeypatch, server, operation, HANDLERS[operation]), operation)


def test_5_domain_only_reload_warns(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, _, _ = setup
    path = state(monkeypatch, server, tmp_path)
    data = json.loads(path.read_text())
    data["library"].update(entries=[], counter=0, evals_per_domain={})
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    monkeypatch.setattr(server.mcp, "run", lambda: None)
    server.main()
    reply = call(monkeypatch, server, "describe_domain", {"name": "toy"})
    assert reply["n_records"] == 40
    assert reply["completion_state"] == "qualified-draft"
    assert reply["warning_card"]["code"] == server.NOT_TIGHTENED


@pytest.mark.parametrize("legacy", [False, True])
def test_6_restore_retains_per_path_rollback_tokens(monkeypatch, setup, tmp_path, legacy):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    old = json.loads(path.read_text())
    child = call(monkeypatch, server, "revalidate", {
        "entry_id": original["entry_id"], "budget": 20})["new_entry"]["entry_id"]
    backup = tmp_path / "backup.json"
    call(monkeypatch, server, "save_state", {"path": str(backup)})
    confirmed = server._library._saved_generations[key(path)]
    call(monkeypatch, server, "load_state", {"path": str(backup)})
    known = server._library._saved_generations.get(key(path))
    assert known == confirmed
    if legacy:
        old.pop("generation")
    path.write_text(json.dumps(old), encoding="utf-8")
    blocked(call(monkeypatch, server, "leaderboard", {}), "leaderboard")
    assert child in server._library.entries
    assert server._library._saved_generations[key(path)] == known


@pytest.mark.parametrize("step", ["acquire", "enter", "check-before", "check-after", "release"])
@pytest.mark.parametrize("damage", ["newer", "corrupt", "unreadable"])
@pytest.mark.parametrize("operation", ["describe_domain", "revalidate"])
def test_7_final_reply_fault_reconciles(monkeypatch, setup, tmp_path, step, damage, operation):
    import builtins
    from g6.abstraction import library
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    locking, opening = library._state_lock, builtins.open
    fired = []
    checks = []

    def fail():
        if fired:
            return
        fired.append(True)
        if damage == "newer":
            data = json.loads(path.read_text())
            data["generation"] += 1
            data["library"]["entries"][0]["notes"] = "new disk authority"
            path.write_text(json.dumps(data), encoding="utf-8")
        elif damage == "corrupt":
            path.write_text("{", encoding="utf-8")
        raise RuntimeError("final reply lock fault")

    def open_file(source, *args, **kwargs):
        if isinstance(source, (str, bytes, os.PathLike)) and key(source) == key(path):
            frame = sys._getframe(1)
            while frame is not None and frame.f_code.co_name != "saved_current":
                frame = frame.f_back
            if frame is not None and not fired:
                checks.append(True)
                if (step == "check-before" and len(checks) == 1
                        or step == "check-after" and len(checks) == 2):
                    fail()
        if (fired and damage == "unreadable" and isinstance(source, (str, bytes, os.PathLike))
                and key(source) == key(path)):
            raise OSError("authority unreadable")
        return opening(source, *args, **kwargs)

    @contextmanager
    def fault(source):
        in_reply = any(frame.function == "saved_current" for frame in inspect.stack())
        if in_reply and step == "acquire":
            fail()
        with locking(source):
            if in_reply and step == "enter":
                fail()
            yield
        if in_reply and step == "release":
            fail()

    monkeypatch.setattr(library, "_state_lock", fault)
    monkeypatch.setattr(builtins, "open", open_file)
    args = {"name": "toy"} if operation == "describe_domain" else {
        "entry_id": original["entry_id"], "budget": 20}
    blocked(call(monkeypatch, server, operation, args), operation)
    assert fired
    if damage == "newer":
        assert server._library.get(original["entry_id"]).notes == "new disk authority"
        assert server._library._saved_generations[key(path)] == json.loads(path.read_text())["generation"]
    else:
        assert server._library._disk_error
        assert original["entry_id"] in server._library.entries


@pytest.mark.parametrize("corrupt", [False, True])
def test_8_restore_is_new_durable_generation(monkeypatch, setup, tmp_path, corrupt):
    server, _, _ = setup
    active = state(monkeypatch, server, tmp_path)
    backup = tmp_path / "backup.json"
    call(monkeypatch, server, "save_state", {"path": str(backup)})
    content = json.loads(backup.read_text())
    call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.3}', "objective": 0.})
    generation = json.loads(active.read_text())["generation"]
    if corrupt:
        active.write_text("{", encoding="utf-8")
        blocked(call(monkeypatch, server, "leaderboard", {}), "leaderboard")
    loaded = call(monkeypatch, server, "load_state", {"path": str(backup)})
    assert loaded.get("loaded") == str(backup), loaded
    durable = json.loads(active.read_text())
    assert durable["generation"] == generation + 1
    assert durable["library"] == content["library"]
    assert durable["domains"] == content["domains"]
    reply = call(monkeypatch, server, "describe_domain", {"name": "toy"})
    assert reply["n_records"] == 40
    assert reply["warning_card"]["code"] == server.NOT_TIGHTENED
