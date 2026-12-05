"""Unconfirmed scope/graph candidates and controls, for the lead's outside run."""
from __future__ import annotations

import asyncio
import json

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core import cloud_consent as cloud
from g6._context_engine import _engine as engine, _graph, _support
from g6._context_engine._envelope import SearchRequest
from g6._context_engine._registry import ProjectStore
from tests.knowledge.corpus.rig import NOW, serve
from tests.limits.test_context_engine import PROVIDER, grant, project


@pytest.mark.parametrize("stop_at", ["none", "last_read", "put_graph"])
def test_graph_storage_serializes_with_revocation(tmp_path, monkeypatch, stop_at):
    rig, _, source, store = project(tmp_path, monkeypatch)
    real_read, real_put = engine._reread, ProjectStore.put_graph
    stopped = []

    def revoke():
        engine.revoke(rig.local("revoke"), source)
        stopped.append(True)

    def reread(*args, **kwargs):
        result = real_read(*args, **kwargs)
        if stop_at == "last_read":
            revoke()
        return result

    def put(self, *args, **kwargs):
        if stop_at == "put_graph":
            # The same unlocked interval as publish: between the last source
            # check and acquisition of the registry write transaction.
            revoke()
        return real_put(self, *args, **kwargs)

    monkeypatch.setattr(engine, "_reread", reread)
    monkeypatch.setattr(ProjectStore, "put_graph", put)
    generation = store.published().number
    _graph.build(store, generation, clock=lambda: NOW)
    nodes, edges = store.graph(generation)
    if stop_at == "none":
        assert nodes and edges
    else:
        assert stopped == [True]
        assert not nodes and not edges, "revoked source nodes/edges were stored after the final check"


@pytest.mark.parametrize("operation", ["fetch", "search", "graph", "support"])
@pytest.mark.parametrize("stop", [False, True])
def test_late_sharing_withdrawal_hides_inprocess_content(tmp_path, monkeypatch, operation, stop):
    rig, _, source, store = project(tmp_path, monkeypatch)
    passage = rig.items("zyzzyva")[0]["passage_id"]
    scope = grant(source)
    if operation == "graph":
        _graph.build(store, store.published().number, clock=lambda: NOW)
    stopped = []

    def revoke():
        if stop and not stopped:
            cloud.revoke(scope, PROVIDER)
            assert not cloud.is_granted(scope, PROVIDER)
            stopped.append(True)

    def checkpoint(point):
        if point in {"fetch:checked", "search:checked"}:
            revoke()

    real_read = engine._reread

    def reread(*args, **kwargs):
        result = real_read(*args, **kwargs)
        if operation == "graph":
            revoke()
        return result

    monkeypatch.setattr(engine, "checkpoint", checkpoint)
    monkeypatch.setattr(engine, "_reread", reread)
    if operation == "fetch":
        found, refs = engine.fetch(rig.to(PROVIDER, "fetch"), passage, raw=True, clock=lambda: NOW)
        visible = found["passage"]
        if stop:
            guessed, guessed_refs = engine.fetch(rig.to(PROVIDER, "fetch"), "f" * 64, raw=True, clock=lambda: NOW)
            assert found == {**guessed, "denied": [{**guessed["denied"][0], "passage_id": passage}]}
            assert refs == guessed_refs == ()
    elif operation == "search":
        found, refs = engine.search(rig.to(PROVIDER), SearchRequest(query="zyzzyva"), clock=lambda: NOW)
        visible = found.payload["items"]
    elif operation == "graph":
        found, refs = _graph.traverse(rig.to(PROVIDER, "traverse"), "ledger.md", "contains", clock=lambda: NOW)
        visible = found.payload["paths"]
    else:
        visible = _support.support_for(rig.to(PROVIDER), {"function": "zyzzyva", "cited": "zyzzyva"},
                                       clock=lambda: NOW)
    if stop:
        assert stopped == [True]
        assert not visible, f"{operation} returns source content after sharing withdrawal (in-process API)"
    else:
        assert visible


@pytest.mark.parametrize("stop", [False, True])
def test_empty_search_keeps_original_source_binding_until_egress(tmp_path, monkeypatch, stop):
    from g6.mcp import build_server

    rig, _, source, _ = project(tmp_path, monkeypatch)
    scope = grant(source)
    serve(rig, monkeypatch)
    real = engine.search
    observed = []

    def search(*args, **kwargs):
        response, refs = real(*args, **kwargs)
        assert response.payload["items"] == [] and refs == ()
        assert response.backends[0].searched == 1
        if stop:
            cloud.revoke(scope, PROVIDER)
            assert not cloud.is_granted(scope, PROVIDER)
        observed.append(True)
        return response, refs

    monkeypatch.setattr(engine, "search", search)

    async def run():
        async with Client(build_server(), client_info=Implementation(name="claude-code", version="test")) as client:
            return (await client.call_tool("g6_knowledge_search", {"query": "unmatchedxylophonist"},
                                           raise_on_error=False)).data

    reply = asyncio.run(run())
    assert observed == [True]
    if stop:
        result = reply.get("result", {})
        assert not reply.get("ok") or not any(b.get("searched", 0) for b in result.get("backends", [])), (
            "empty search lost its source binding after revoke and disclosed the original passage count")
    else:
        assert reply["ok"] and reply["result"]["backends"][0]["searched"] == 1
        assert any(s["source"] == scope for row in cloud.disclosures() for s in row["sources"])


@pytest.mark.parametrize("shared", [False, True])
def test_control_registration_metadata_is_public_but_content_is_scoped(tmp_path, monkeypatch, shared):
    # This records the explicit existing metadata policy. Registration ids in
    # withheld/source lists are not a confirmation of a guessed file/passage.
    rig, _, source, _ = project(tmp_path, monkeypatch)
    if shared:
        grant(source)
    rows = engine.sources(rig.to(PROVIDER, "list"), clock=lambda: NOW)
    assert rows[0]["source"] == source
    found, _ = engine.search(rig.to(PROVIDER), SearchRequest(query="zyzzyva"), clock=lambda: NOW)
    if shared:
        assert "ledger.md" in found.model_dump_json() and rows[0]["label"]
    else:
        assert found.payload["items"] == [] and found.withheld[0]["source"] == source
        assert "label" not in rows[0] and "ledger.md" not in json.dumps(rows)
