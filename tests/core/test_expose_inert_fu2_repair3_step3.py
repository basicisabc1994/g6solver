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
        # LEAD NOTE 2026-12-10 (expose-fu3 r2c): a missing saved library under a confirmed generation is LIBRARY_CORRUPT with its own text
        blocked(reply, operation, cause="invalid saved library generation" if damage in {
            "generation-negative", "generation-bool", "generation-string", "generation-null", "generation-list"
        # LEAD NOTE 2026-12-10 (expose-fu3 r3, one evidence rule): a deleted file after this session's own save is
        # in-session evidence of a library, so missing-file is LIBRARY_CORRUPT with the same text.
        } else "Saved library missing" if damage in {"missing-library", "missing-file"} else None)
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


def legacy_file(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["generation"]
    for entry in data["library"]["entries"]:
        entry.pop("evidence_key", None)
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("autosave", [False, True])
def test_fresh_server_loads_legacy_generation_zero_then_saves_one(monkeypatch, setup, tmp_path, autosave):
    """A refresh during explicit load must not turn a valid legacy load into a refusal."""
    from g6.abstraction import Library

    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    legacy_file(path)
    saved = path.read_bytes()
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {})
    if not autosave:
        monkeypatch.delenv(server.STATE_ENV)

    loaded = call(monkeypatch, server, "load_state", {"path": str(path)})
    assert loaded["loaded"] == str(path), loaded
    assert loaded["generation_used"] == 0
    assert loaded["completion_state"] == "qualified-draft"
    assert loaded["warning_card"]["message"]
    assert server._library._saved_generations[os.path.normcase(os.path.realpath(path))] == 0
    assert server._library.get(original["entry_id"]).evidence_key == ""
    assert path.read_bytes() == saved
    assert server._library.promotable() == []

    result = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps(original["spec"]), "domain": "toy", "budget": 20})
    assert result["entry_id"] != original["entry_id"], result
    assert result["evidence_key"]
    if not autosave:
        reply = call(monkeypatch, server, "save_state", {"path": str(path)})
        assert reply["saved"] == str(path), reply
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["generation"] == 1
    assert next(entry for entry in data["library"]["entries"]
                if entry["entry_id"] == result["entry_id"])["evidence_key"] == result["evidence_key"]


@pytest.mark.parametrize("operation", ["load_state", "leaderboard", "tighten_abstraction"])
@pytest.mark.parametrize("generation", [1, 2])
def test_legacy_generation_zero_cannot_replace_higher_live_state(monkeypatch, setup, tmp_path, operation, generation):
    """Treating an absent generation as an unconditional import would permit rollback."""
    # LEAD NOTE 2026-12-10 (expose fu3 GREEN): reach generation 1/2 through the product (save, then revalidate's autosave) instead of rewriting content at a confirmed generation, which fu3 repair 1 rightly refuses; then write the legacy file.
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    if generation == 2:
        reply = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
        assert reply["new_entry"], reply
    assert json.loads(path.read_bytes())["generation"] == generation
    live = server._library
    before = deepcopy(live.to_state(server._domains))
    tokens, revision = dict(live._saved_generations), live._generation
    legacy_file(path)
    legacy = path.read_bytes()
    args = {"load_state": {"path": str(path)}, "leaderboard": {},
            "tighten_abstraction": {"entry_id": original["entry_id"], "budget": 20}}[operation]

    reply = call(monkeypatch, server, operation, args)
    blocked(reply, operation)
    assert reply["warning_card"]["message"]
    assert "loaded" not in reply
    assert reply.get("new_entry") is None
    assert server._library is live
    assert live.to_state(server._domains) == before
    assert original["entry_id"] in live.entries
    assert live._saved_generations == tokens
    assert live._generation == revision
    assert live._disk_error is not None
    assert live.promotable() == []
    blocked(call(monkeypatch, server, "find_counterexamples", {
        "entry_id": original["entry_id"], "budget": 20}), "find_counterexamples")
    assert path.read_bytes() == legacy


@pytest.mark.parametrize("generation", [None, True, "0", [], -1])
def test_present_invalid_generation_is_corrupt_on_fresh_load(monkeypatch, setup, tmp_path, generation):
    """Only an absent key has the legacy default; null and other invalid values must fail closed."""
    from g6.abstraction import Library

    server, _, _ = setup
    path = state(monkeypatch, server, tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["generation"] = generation
    path.write_text(json.dumps(data), encoding="utf-8")
    saved = path.read_bytes()
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {})
    with pytest.raises(ValueError, match="invalid saved library generation"):
        Library.load(str(path))
    reply = call(monkeypatch, server, "load_state", {"path": str(path)})
    # LEAD NOTE 2026-12-10 (expose fu3 completion): observable corrupt outcome instead of the private _disk_error.
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["warning_card"]["code"] == "G6_E_LIBRARY_CORRUPT"
    assert reply["warning_card"]["message"]
    assert "loaded" not in reply
    assert not server._library.entries
    assert path.read_bytes() == saved
