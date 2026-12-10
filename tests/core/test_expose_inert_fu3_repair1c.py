# SPDX-License-Identifier: Apache-2.0
"""Saved-library corruption has its own observable MCP refusal code."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from tests.core.test_expose_inert_fu_repair2 import blocked, call, setup as _setup, state


@pytest.fixture
def setup(monkeypatch):
    return _setup.__wrapped__(monkeypatch)


def corrupt(reply, operation, error):
    assert reply["completion_state"] == "blocked-escalated", reply
    assert reply["warning_card"]["code"] == "G6_E_LIBRARY_CORRUPT", reply
    assert reply["warning_card"]["message"]
    assert reply["error"] == error
    assert reply["request_id"] and reply["run_id"]
    assert reply["evidence"]["entry_id"] is None
    assert reply["evidence"]["module_status"] == ""
    assert reply["verification_report"]["operation"] == operation
    assert reply["human_review_required"] is True
    assert reply["claims_ledger"] == {} and reply["grounding_quality"] == {}
    assert "loaded" not in reply
    assert reply.get("new_entry") is None


@pytest.mark.parametrize("operation", ["load_state", "leaderboard", "tighten_abstraction", "revalidate"])
def test_same_generation_change_is_library_corrupt(monkeypatch, setup, tmp_path, operation):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    live = server._library
    before = deepcopy(live.to_state(server._domains))
    generation = live._generation
    tokens, digests = dict(live._saved_generations), dict(live._saved_digests)
    data = json.loads(path.read_bytes())
    confirmed = data["generation"]
    data["library"]["entries"][0]["notes"] = "changed at the confirmed generation"
    path.write_text(json.dumps(data), encoding="utf-8")
    damaged = path.read_bytes()
    assert json.loads(damaged)["generation"] == confirmed
    args = {"load_state": {"path": str(path)}, "leaderboard": {},
            "tighten_abstraction": {"entry_id": original["entry_id"], "budget": 20},
            "revalidate": {"entry_id": original["entry_id"], "budget": 20}}[operation]

    for _ in range(2):
        reply = call(monkeypatch, server, operation, args)
        corrupt(reply, operation, "ValueError: Saved library content changed without a new generation; "
                "restore the current state file.")
        assert server._library is live
        assert live.to_state(server._domains) == before
        assert live._generation == generation
        assert live._saved_generations == tokens
        assert live._saved_digests == digests
        assert path.read_bytes() == damaged


@pytest.mark.parametrize("generation", [None, True, "0", [], -1])
def test_invalid_generation_is_library_corrupt_on_fresh_load(monkeypatch, setup, tmp_path, generation):
    from g6.abstraction import Library

    server, _, _ = setup
    path = state(monkeypatch, server, tmp_path)
    data = json.loads(path.read_bytes())
    data["generation"] = generation
    path.write_text(json.dumps(data), encoding="utf-8")
    damaged = path.read_bytes()
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {})

    reply = call(monkeypatch, server, "load_state", {"path": str(path)})
    corrupt(reply, "load_state", "ValueError: invalid saved library generation")
    assert not server._library.entries
    assert path.read_bytes() == damaged


def test_ordinary_refusal_keeps_not_tightened(monkeypatch, setup):
    server, _, _ = setup
    reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": "missing"})
    blocked(reply, "tighten_abstraction")
    assert "KeyError" in reply["error"]


@pytest.mark.parametrize("boundary", ["_verdict", "_j"])
def test_corrupt_envelope_survives_reply_builder_fault(monkeypatch, setup, tmp_path, boundary):
    from g6.abstraction import Library

    server, _, _ = setup
    path = state(monkeypatch, server, tmp_path)
    data = json.loads(path.read_bytes())
    data["generation"] = None
    path.write_text(json.dumps(data), encoding="utf-8")
    damaged = path.read_bytes()
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {})

    def fail(*args, **kwargs):
        raise RuntimeError("reply builder fault")

    monkeypatch.setattr(server, boundary, fail)
    reply = call(monkeypatch, server, "load_state", {"path": str(path)})
    corrupt(reply, "load_state", "ValueError: invalid saved library generation")
    assert not server._library.entries
    assert path.read_bytes() == damaged


# LEAD NOTE 2026-12-10 (expose-fu3 step 4): abstraction is a registry component, so its LIBRARY_CORRUPT
# ownership is counted by the component census (its declaration), not by the LAYERS layer census.
def test_library_corrupt_inventory_includes_abstraction():
    from g6.abstraction import server
    from g6.core import refusals
    from tests.core.test_refusals import written

    fix_by, layers = refusals.LAYERS["G6_E_LIBRARY_CORRUPT"]
    assert fix_by == "none"
    assert set(layers.split()) == {"workspace"}
    assert refusals.component_declarations()["abstraction"]["G6_E_LIBRARY_CORRUPT"].fix_by == "none"
    assert "G6_E_LIBRARY_CORRUPT" in written(Path(server.__file__))
