# SPDX-License-Identifier: Apache-2.0
"""MCP exports supersede target generations without importing target evidence."""
import builtins
from copy import deepcopy
import json
import os

import pytest

from tests.core.test_expose_inert_fu_repair2 import blocked, call, setup as _setup


@pytest.fixture
def setup(monkeypatch):
    return _setup.__wrapped__(monkeypatch)


def prepare(monkeypatch, setup, tmp_path, autosave):
    server, original, _ = setup
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    active = tmp_path / "active.json"
    reply = call(monkeypatch, server, "save_state", {"path": active.name})
    assert reply.get("saved") == active.name, reply
    seed = json.loads(active.read_bytes())
    if autosave:
        monkeypatch.setenv(server.STATE_ENV, str(active))
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.31}', "objective": -0.0001})
    assert reply.get("n_records") == 41, reply
    work = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": '{"kind":"quotient","radius":0.2,"lipschitz":3}',
        "domain": "toy", "budget": 20})
    assert work.get("entry_id") and work["entry_id"] != original["entry_id"], work
    return server, active, seed


def assert_retained(monkeypatch, server, before, active, active_bytes):
    assert server._library.to_state(server._domains) == before
    assert active.read_bytes() == active_bytes
    reply = call(monkeypatch, server, "describe_domain", {"name": "toy"})
    assert reply.get("n_records") == 41, reply
    board = call(monkeypatch, server, "leaderboard", {"include_superseded": True})
    assert {e["entry_id"] for e in board["leaderboard"]} == {
        e["entry_id"] for e in before["library"]["entries"]}


@pytest.mark.parametrize("autosave", [False, True])
@pytest.mark.parametrize("target_kind", [
    "older", "equal", "newer", "known-newer", "unreadable", "invalid-generation",
    "same-generation-change", "corrupt-json", "corrupt-fields", "rollback",
])
def test_export_keeps_live_and_active_authority(monkeypatch, setup, tmp_path, autosave, target_kind):
    """Adopting a target on commit, recovery or reply loses the live record/entry."""
    server, active, seed = prepare(monkeypatch, setup, tmp_path, autosave)
    target = tmp_path / "export.json"
    if target_kind in {"known-newer", "same-generation-change", "rollback"}:
        reply = call(monkeypatch, server, "save_state", {"path": target.name})
        assert reply.get("saved") == target.name, reply
        seed = json.loads(target.read_bytes())
    data = deepcopy(seed)
    data["domains"]["toy"]["records"] = [{"config": {"x": 0.91}, "objective": -91.}]
    active_generation = json.loads(active.read_bytes())["generation"]
    data["generation"] = {
        "older": 0, "equal": active_generation, "newer": active_generation + 50,
        "known-newer": seed["generation"] + 50, "invalid-generation": None,
        "rollback": 0,
    }.get(target_kind, seed["generation"])
    if target_kind == "corrupt-fields":
        data["library"]["counter"] = -1
    target.write_text("{" if target_kind == "corrupt-json" else json.dumps(data), encoding="utf-8")
    before = deepcopy(server._library.to_state(server._domains))
    trust = set(server._library.loaded_unverified)
    active_bytes, target_bytes = active.read_bytes(), target.read_bytes()
    opening = builtins.open

    def unreadable(source, *args, **kwargs):
        if (isinstance(source, (str, bytes, os.PathLike))
                and os.path.normcase(os.path.realpath(source)) == os.path.normcase(str(target))):
            raise OSError("export target unreadable")
        return opening(source, *args, **kwargs)

    with monkeypatch.context() as patch:
        if target_kind == "unreadable":
            patch.setattr(builtins, "open", unreadable)
        reply = call(patch, server, "save_state", {"path": target.name})
    refused = target_kind in {
        "unreadable", "invalid-generation", "same-generation-change", "corrupt-json", "corrupt-fields", "rollback"}
    if refused:
        cause = {
            "invalid-generation": "invalid saved library generation",
            "same-generation-change": "Saved library content changed without a new generation",
        }.get(target_kind)
        blocked(reply, "save_state", cause=cause)
        assert target.read_bytes() == target_bytes
        assert "saved" not in reply
    else:
        assert reply.get("saved") == target.name, reply
        exported = json.loads(target.read_bytes())
        assert exported["generation"] > data["generation"]
        assert exported["library"] == before["library"]
        assert exported["domains"] == before["domains"]
        again = call(monkeypatch, server, "save_state", {"path": target.name})
        assert again.get("saved") == target.name, again
        assert json.loads(target.read_bytes())["generation"] > exported["generation"]
    assert_retained(monkeypatch, server, before, active, active_bytes)
    assert server._library.loaded_unverified == trust
    assert server._library._disk_error is None
    following = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.77}', "objective": -0.2})
    assert following.get("n_records") == 42, following
    records = server._library.to_state(server._domains)["domains"]["toy"]["records"]
    assert records[:-1] == before["domains"]["toy"]["records"]
    if autosave:
        durable = json.loads(active.read_bytes())
        assert durable["domains"]["toy"]["records"] == records
        assert durable["library"] == before["library"]
    else:
        assert active.read_bytes() == active_bytes


@pytest.mark.parametrize("autosave", [False, True])
@pytest.mark.parametrize("boundary", ["before-replace", "after-replace", "reply"])
def test_export_fault_never_reconciles_target_into_live(monkeypatch, setup, tmp_path, autosave, boundary):
    """Even a completed export or a reply-time target successor has no live authority."""
    from g6.abstraction import library

    server, active, seed = prepare(monkeypatch, setup, tmp_path, autosave)
    target = tmp_path / "export.json"
    target.write_text(json.dumps(seed), encoding="utf-8")
    target_bytes = target.read_bytes()
    before = deepcopy(server._library.to_state(server._domains))
    active_bytes = active.read_bytes()
    replacing, serializing = library.os.replace, server._j
    fired = []

    def replace(source, destination):
        if os.path.normcase(os.path.realpath(destination)) == os.path.normcase(str(target)):
            fired.append(True)
            if boundary == "after-replace":
                replacing(source, destination)
            raise OSError("export replace fault")
        return replacing(source, destination)

    def serialize(payload):
        if payload.get("saved") == target.name and not fired:
            fired.append(True)
            seed["generation"] = json.loads(target.read_bytes())["generation"] + 1
            target.write_text(json.dumps(seed), encoding="utf-8")
        return serializing(payload)

    with monkeypatch.context() as patch:
        if boundary == "reply":
            patch.setattr(server, "_j", serialize)
        else:
            patch.setattr(library.os, "replace", replace)
        reply = call(patch, server, "save_state", {"path": target.name})
    assert fired
    blocked(reply, "save_state")
    if boundary == "before-replace":
        assert target.read_bytes() == target_bytes
    assert_retained(monkeypatch, server, before, active, active_bytes)
    following = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.77}', "objective": -0.2})
    assert following.get("n_records") == 42, following


@pytest.mark.parametrize("autosave", [False, True])
@pytest.mark.parametrize("spelling", ["relative", "absolute", pytest.param(
    "case-alias", marks=pytest.mark.skipif(os.name != "nt", reason="Windows path alias"))])
def test_export_to_active_path_uses_one_durable_authority(monkeypatch, setup, tmp_path, autosave, spelling):
    """An active-path export must advance its receipt without recursively locking it."""
    server, active, _ = prepare(monkeypatch, setup, tmp_path, autosave)
    before = deepcopy(server._library.to_state(server._domains))
    generation = json.loads(active.read_bytes())["generation"]
    target = {"relative": active.name, "absolute": str(active), "case-alias": active.name.upper()}[spelling]
    reply = call(monkeypatch, server, "save_state", {"path": target})
    assert reply.get("saved") == target, reply
    durable = json.loads(active.read_bytes())
    assert durable["generation"] > generation
    assert durable["library"] == before["library"]
    assert durable["domains"] == before["domains"]
    assert server._library.to_state(server._domains) == before
    following = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.77}', "objective": -0.2})
    assert following.get("n_records") == 42, following
    records = server._library.to_state(server._domains)["domains"]["toy"]["records"]
    assert records[:-1] == before["domains"]["toy"]["records"]


@pytest.mark.parametrize("cause,code", [
    (None, "G6_E_ABSTRACTION_NOT_TIGHTENED"),
    ("Saved library content changed without a new generation", "G6_E_LIBRARY_CORRUPT"),
    ("invalid saved library generation", "G6_E_LIBRARY_CORRUPT"),
])
def test_blocked_helper_does_not_derive_cause_from_reply(setup, cause, code):
    """A refusal with a wrong code must fail even when its text suggests that code."""
    server, _, _ = setup
    reply = deepcopy(server._MINIMAL_BLOCKED["save_state"])
    reply["warning_card"]["code"] = code
    reply["error"] = "unrelated diagnostic"
    blocked(reply, "save_state", cause=cause)
    reply["warning_card"]["code"] = (
        "G6_E_LIBRARY_CORRUPT" if code == "G6_E_ABSTRACTION_NOT_TIGHTENED"
        else "G6_E_ABSTRACTION_NOT_TIGHTENED")
    reply["error"] = (
        "ValueError: invalid saved library generation" if cause is None else "unrelated diagnostic")
    with pytest.raises(AssertionError):
        blocked(reply, "save_state", cause=cause)
