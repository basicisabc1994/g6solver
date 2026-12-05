"""Repair 2 lane: producer provenance and late sharing/window refusals, offline."""
from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core import cloud_consent as cloud
from g6._context_engine import _engine as engine, _graph, _planner
from g6._context_engine._envelope import SearchRequest
from g6._context_engine._registry import ProjectStore, Refused
from g6.knowledge.ctx_elastic import elastic, managed
from tests.knowledge.corpus.rig import NOW, serve
from tests.limits.test_context_engine import PROVIDER, grant, project


def call(tool, arguments):
    from g6.mcp import build_server

    async def run():
        async with Client(build_server(), client_info=Implementation(name="claude-code", version="test")) as client:
            return (await client.call_tool(tool, arguments, raise_on_error=False)).data
    return asyncio.run(run())


def logged(scope):
    return any(s["source"] == scope for row in cloud.disclosures() for s in row["sources"])


@pytest.mark.parametrize("producer", ["search", "context", "plan"])
@pytest.mark.parametrize("stop", [False, True])
def test_empty_producer_carries_late_admitted_origins(tmp_path, monkeypatch, producer, stop):
    rig, _, source, _ = project(tmp_path, monkeypatch)
    serve(rig, monkeypatch)
    module, name = (_planner, "run") if producer == "plan" else (engine, producer)
    real = getattr(module, name)
    observed = []

    def produce(*args, **kwargs):
        scope = grant(source)
        result = real(*args, **kwargs)
        refs = result[-1]
        assert refs == ()
        assert source in refs.origins
        observed.append(scope)
        if stop:
            cloud.revoke(scope, PROVIDER)
        return result

    monkeypatch.setattr(module, name, produce)
    tool = "g6_knowledge_context" if producer == "context" else "g6_knowledge_search"
    args = {"task" if producer == "context" else "query": "unmatchedxylophonist"}
    if producer == "plan":
        args["plan"] = True
    reply = call(tool, args)
    assert observed
    if stop:
        assert reply.get("ok") is not True
    else:
        assert reply["ok"] and logged(observed[0])


@pytest.mark.parametrize("producer", ["search", "context", "plan"])
@pytest.mark.parametrize("stop", [False, True])
def test_expiry_denial_carries_its_origin(tmp_path, monkeypatch, producer, stop):
    rig, _, source, _ = project(tmp_path, monkeypatch, expires_days=1)
    scope = grant(source)
    serve(rig, monkeypatch)
    module, name = (_planner, "run") if producer == "plan" else (engine, producer)
    real = getattr(module, name)
    observed = []

    def produce(*args, **kwargs):
        result = real(*args, **{**kwargs, "clock": lambda: NOW + timedelta(days=2)})
        response, refs = result[0], result[-1]
        denied = response["denied"] if producer == "context" else [d.model_dump() for d in response.denied]
        assert any(d["registration_id"] == source and d["why"] == "expired" for d in denied)
        assert refs == () and source in refs.origins
        observed.append(True)
        if stop:
            cloud.revoke(scope, PROVIDER)
        return result

    monkeypatch.setattr(module, name, produce)
    tool = "g6_knowledge_context" if producer == "context" else "g6_knowledge_search"
    args = {"task" if producer == "context" else "query": "unmatchedxylophonist"}
    if producer == "plan":
        args["plan"] = True
    reply = call(tool, args)
    assert observed
    if stop:
        assert reply.get("ok") is not True
    else:
        assert reply["ok"] and logged(scope)


@pytest.mark.parametrize("stop", [False, True])
def test_changed_fetch_rechecks_sharing(tmp_path, monkeypatch, stop):
    rig, folder, source, _ = project(tmp_path, monkeypatch)
    pid = rig.items("zyzzyva")[0]["passage_id"]
    scope = grant(source)
    (folder / "ledger.md").write_text("Rewritten\n", encoding="utf-8")
    serve(rig, monkeypatch)
    real = engine._reread

    def reread(*args, **kwargs):
        result = real(*args, **kwargs)
        assert result[0] is None
        if stop:
            cloud.revoke(scope, PROVIDER)
        return result

    monkeypatch.setattr(engine, "_reread", reread)
    reply = call("g6_knowledge_passage", {"passage_id": pid, "raw": True})
    if stop and reply.get("ok"):
        guessed = call("g6_knowledge_passage", {"passage_id": "f" * 64, "raw": True})
        assert reply["result"] == {**guessed["result"], "denied": [
            {**guessed["result"]["denied"][0], "passage_id": pid}]}
    elif not stop:
        assert reply["ok"] and reply["result"]["denied"] == [
            {"passage_id": pid, "registration_id": source, "why": "changed"}]


@pytest.mark.parametrize("stop", [False, True])
@pytest.mark.parametrize("withdraw_at", ["read", "path"])
def test_graph_metadata_recomputed_after_withdrawal(tmp_path, monkeypatch, stop, withdraw_at):
    rig, _, source, store = project(tmp_path, monkeypatch)
    scope = grant(source)
    _graph.build(store, store.published().number, clock=lambda: NOW)
    real, real_path = engine._reread, _graph.Path

    def reread(*args, **kwargs):
        result = real(*args, **kwargs)
        if stop and withdraw_at == "read":
            cloud.revoke(scope, PROVIDER)
        return result

    def path(*args, **kwargs):
        result = real_path(*args, **kwargs)
        if stop and withdraw_at == "path":
            cloud.revoke(scope, PROVIDER)
        return result

    monkeypatch.setattr(engine, "_reread", reread)
    monkeypatch.setattr(_graph, "Path", path)
    acc = rig.to(PROVIDER, "traverse")
    response, refs = _graph.traverse(acc, "ledger.md", "contains", clock=lambda: NOW)
    if stop:
        again, again_refs = _graph.traverse(acc, "ledger.md", "contains", clock=lambda: NOW)
        assert refs == again_refs == ()
        assert response.model_dump() == again.model_dump()
        assert response.backends[0].searched == 0 and not response.payload["start_found"]
    else:
        assert refs and response.payload["paths"] and response.payload["start_found"]


@pytest.mark.parametrize("stop_at", ["none", "read", "transaction"])
def test_destination_graph_build_checks_reads_and_transaction(tmp_path, monkeypatch, stop_at):
    rig, _, source, store = project(tmp_path, monkeypatch, files={
        "a.md": "# Zyzzyva alpha\n\nThe reserve is 40.\n", "b.md": "# Zyzzyva beta\n\nThe vote passed.\n"})
    scope = grant(source)
    real_read, real_put = engine._reread, ProjectStore.put_graph
    opened = []

    def reread(*args, **kwargs):
        assert cloud.is_granted(scope, PROVIDER), "read after destination withdrawal"
        result = real_read(*args, **kwargs)
        opened.append(args[-1].relative)
        if stop_at == "read":
            cloud.revoke(scope, PROVIDER)
        return result

    def put(self, *args, **kwargs):
        if stop_at == "transaction":
            cloud.revoke(scope, PROVIDER)
        return real_put(self, *args, **kwargs)

    monkeypatch.setattr(engine, "_reread", reread)
    monkeypatch.setattr(ProjectStore, "put_graph", put)
    if stop_at == "none":
        _graph.build(store, store.published().number, acc=rig.to(PROVIDER, "traverse"), clock=lambda: NOW)
        assert len(opened) == 2 and all(store.graph(store.published().number))
    else:
        with pytest.raises(Refused):
            _graph.build(store, store.published().number, acc=rig.to(PROVIDER, "traverse"), clock=lambda: NOW)
        assert len(opened) == (1 if stop_at == "read" else 2)
        assert not any(store.graph(store.published().number))


@pytest.mark.parametrize("changed", [False, True])
@pytest.mark.parametrize("top_k", [1, 20])
def test_managed_denied_window_reports_incomplete(tmp_path, monkeypatch, changed, top_k):
    files = {f"draft{n}.md": "marimba marimba marimba\n" for n in range(5)}
    files["decision.md"] = "The marimba vote stands. " + "other words " * 150
    rig, folder, source, store = project(tmp_path, monkeypatch, files=files)
    generation = store.published().number
    hits = engine._lexical(store, generation).find("marimba", 20).hits
    records = [managed.encode(h.passage, source, generation) for h in hits]
    records.sort(key=lambda r: ("decision.md" in r["source"]["uri"], r["source"]["uri"]))
    assert len(records) == 6 and "decision.md" in records[-1]["source"]["uri"]

    def offline(method, path, body, caller):
        assert method == "POST" and path.endswith("/_search")
        return {"_shards": {"total": 1, "successful": 1, "failed": 0}, "hits": {
            "total": {"value": len(records), "relation": "eq"}, "hits": [
                {"_id": r["passage_id"], "_score": float(10 - n), "_source": r}
                for n, r in enumerate(records[:body["size"]])]}}

    monkeypatch.setattr(elastic, "_call", offline)
    store.backend_state(generation, "elastic_managed", "answered", {"written": 6, "read_back": 6},
                        registration_id=source)
    if changed:
        for n in range(5):
            (folder / f"draft{n}.md").write_text("Rewritten\n", encoding="utf-8")
    response, _ = engine.search(rig.local(), SearchRequest(query="marimba", top_k=top_k, routes=("structure",)),
                               clock=lambda: NOW)
    if changed:
        assert all(b.state == "partial" for b in response.backends)
        wide, _ = engine.search(rig.local(), SearchRequest(query="marimba", top_k=20, routes=("structure",)),
                               clock=lambda: NOW)
        assert [i["path"] for i in wide.payload["items"]] == ["decision.md"]
    else:
        assert response.payload["items"] and all(b.state == "answered" for b in response.backends)
