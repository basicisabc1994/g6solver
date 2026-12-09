# SPDX-License-Identifier: Apache-2.0
"""Unconfirmed disk evidence stays visible, blocked, and cannot roll back live state."""
import builtins
from copy import deepcopy
import json
import os

import pytest

from tests.core.test_expose_inert_fu_repair2 import blocked, call, setup as _setup, state
from tests.core.test_expose_inert_fu2_repair3 import READ_CASES, read_args, served_warning


@pytest.fixture
def setup(monkeypatch):
    return _setup.__wrapped__(monkeypatch)


DAMAGE = [
    "unreadable", "bad-json", "missing-library", "missing-file", "rollback",
    "generation-negative", "generation-bool", "generation-string", "generation-null",
    "generation-list", "generation-missing",
]
OPERATIONS = [("tighten_abstraction", {"budget": 20}), *READ_CASES]


def make_unreadable(monkeypatch, path):
    opening = builtins.open
    key = os.path.normcase(os.path.realpath(path))

    def unreadable(file, *args, **kwargs):
        if isinstance(file, (str, bytes, os.PathLike)) and os.path.normcase(os.path.realpath(file)) == key:
            raise OSError("simulated unreadable saved evidence")
        return opening(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", unreadable)


def damage_disk(monkeypatch, path, damage):
    data = json.loads(path.read_text(encoding="utf-8"))
    if damage == "unreadable":
        make_unreadable(monkeypatch, path)
        return
    if damage == "missing-file":
        path.unlink()
        return
    if damage == "bad-json":
        path.write_text("{broken", encoding="utf-8")
        return
    if damage == "missing-library":
        del data["library"]
    elif damage == "generation-missing":
        del data["generation"]
    else:
        data["generation"] = {
            "rollback": 0, "generation-negative": -1, "generation-bool": True,
            "generation-string": "1", "generation-null": None, "generation-list": [],
        }[damage]
        # Make adoption distinguishable even if the implementation hides rollback
        # behind a monotonically increasing in-memory revision.
        data["library"]["counter"] += 100
        data["library"]["entries"][0]["notes"] = "unconfirmed rollback data"
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("damage", DAMAGE)
@pytest.mark.parametrize("operation,args", OPERATIONS)
def test_damaged_disk_keeps_visible_entries_blocked(monkeypatch, setup, tmp_path, damage, operation, args):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    live = server._library
    before = deepcopy(live.to_state(server._domains))
    generation, tokens = live._generation, dict(live._saved_generations)
    damage_disk(monkeypatch, path, damage)
    damaged = path.read_bytes() if path.exists() else None
    arguments = read_args(operation, args, original["entry_id"])
    if operation == "tighten_abstraction":
        arguments["entry_id"] = original["entry_id"]
    for _ in range(2):
        reply = call(monkeypatch, server, operation, arguments)
        blocked(reply, operation)
        assert reply["warning_card"]["message"]
        assert reply.get("new_entry") is None
        assert live.entries and original["entry_id"] in live.entries
        assert live.to_state(server._domains) == before
        assert live._generation == generation
        assert live._saved_generations == tokens
        assert live._disk_error is not None
        assert live.promotable() == []
        assert (path.read_bytes() if path.exists() else None) == damaged


@pytest.mark.parametrize("fault", [RuntimeError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize("damage", ["unreadable", "bad-json"])
def test_post_rename_damage_retains_entries_until_disk_confirms(monkeypatch, setup, tmp_path, fault, damage):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    before = deepcopy(server._library.to_state(server._domains))
    rename = os.replace
    committed = []

    def interrupted(src, dst):
        rename(src, dst)
        committed.append(path.read_bytes())
        if damage == "unreadable":
            make_unreadable(patch, path)
        else:
            path.write_text("{broken", encoding="utf-8")
        raise fault("post-rename fault with unconfirmable disk")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", interrupted)
        reply = call(patch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
        assert committed
        if not isinstance(reply, SystemExit):
            blocked(reply, "tighten_abstraction")
        assert server._library.to_state(server._domains) == before
        assert original["entry_id"] in server._library.entries
        for operation, args in READ_CASES:
            blocked(call(patch, server, operation, read_args(operation, args, original["entry_id"])), operation)
    path.write_bytes(committed[0])
    assert server._library.reconcile_from_disk(str(path))
    from g6.abstraction import Library
    disk, domains = Library.load(str(path))
    assert server._library.to_state(server._domains) == disk.to_state(domains)
    assert server._library._disk_error is None


@pytest.mark.parametrize("recover", [False, True])
def test_newer_generation_adopted_and_warned(monkeypatch, setup, tmp_path, recover):
    from g6.abstraction import Library
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    live = server._library
    generation = live._generation
    saved = path.read_bytes()
    if recover:
        path.write_text("{broken", encoding="utf-8")
        blocked(call(monkeypatch, server, "leaderboard", {}), "leaderboard")
        assert original["entry_id"] in live.entries
        path.write_bytes(saved)
    winner, domains = Library.load(str(path))
    winner.get(original["entry_id"]).notes = "another process won"
    winner.save(str(path), domains)
    durable = path.read_bytes()
    for operation, args in READ_CASES:
        reply = call(monkeypatch, server, operation, read_args(operation, args, original["entry_id"]))
        served_warning(reply, operation, original["entry_id"])
        assert live.to_state(server._domains) == winner.to_state(domains)
        assert live._generation > generation
        assert live._disk_error is None
        assert path.read_bytes() == durable


def test_reconcile_refuses_rollback_after_quarantine(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    live = server._library
    before = deepcopy(live.to_state(server._domains))
    generation, tokens = live._generation, dict(live._saved_generations)
    damage_disk(monkeypatch, path, "rollback")
    damaged = path.read_bytes()
    for _ in range(2):
        assert live.reconcile_from_disk(str(path)) is False
        assert original["entry_id"] in live.entries
        assert live.to_state(server._domains) == before
        assert live._generation == generation
        assert live._saved_generations == tokens
        assert live._disk_error is not None
        assert path.read_bytes() == damaged


def test_repaired_same_generation_serves_with_warning(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    saved = path.read_bytes()
    damage_disk(monkeypatch, path, "bad-json")
    blocked(call(monkeypatch, server, "leaderboard", {}), "leaderboard")
    assert original["entry_id"] in server._library.entries
    path.write_bytes(saved)
    for operation, args in READ_CASES:
        reply = call(monkeypatch, server, operation, read_args(operation, args, original["entry_id"]))
        served_warning(reply, operation, original["entry_id"])
        assert server._library._disk_error is None
        assert path.read_bytes() == saved


def test_durable_token_not_local_revision_defines_rollback(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    # Two local evaluations can precede the first save (durable generation 1).
    call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps({**original["spec"], "radius": .2}), "domain": "toy", "budget": 20})
    path = state(monkeypatch, server, tmp_path)
    live = server._library
    assert live._generation > json.loads(path.read_bytes())["generation"]
    publication, saved = live._publication, path.read_bytes()
    assert live.refresh_from_disk(str(path)) is False
    assert live.reconcile_from_disk(str(path)) is True
    assert live._publication is publication
    assert live._disk_error is None
    assert path.read_bytes() == saved
