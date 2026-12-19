# SPDX-License-Identifier: Apache-2.0
"""0.5.0 Context Engine lane: the late-withdrawal and incomplete-search classes review 3 left unrun (P1-P6).

Each case has its undisturbed control. Synthetic files, explicit clocks and an offline Elasticsearch stand-in only;
no case needs a provider, service, link or host program.
"""
from __future__ import annotations

import asyncio

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core import cloud_consent as cloud
from g6._context_engine import _engine as engine, _graph, _planner
from g6._context_engine._envelope import SearchRequest
from g6.knowledge.ctx_elastic import elastic, managed
from tests.knowledge.corpus.rig import NOW, serve
from tests.limits.test_context_engine import PROVIDER, grant, project


def call(tool, arguments):
    from g6.mcp import build_server

    async def exchange():
        async with Client(build_server(), client_info=Implementation(name="claude-code", version="test")) as client:
            return (await client.call_tool(tool, arguments, raise_on_error=False)).data
    return asyncio.run(exchange())


@pytest.mark.parametrize("producer", ["search", "context"])
@pytest.mark.parametrize("kind", ["count", "denial"])
@pytest.mark.parametrize("stop", [False, True])
def test_p1_p2_final_use_rechecks_counts_and_denials(tmp_path, monkeypatch, producer, kind, stop):
    """A sharing withdrawal after the search ran, before the reply is built, leaves no count or denial of it."""
    rig, folder, source, _ = project(tmp_path, monkeypatch)
    scope = grant(source)
    if kind == "denial":
        (folder / "ledger.md").write_text("Rewritten\n", encoding="utf-8")
    real = engine._fused
    observed = []

    def produce(*args, **kwargs):
        result = real(*args, **kwargs)
        assert source in result[-1]["origins"]
        observed.append(True)
        if stop:
            cloud.revoke(scope, PROVIDER)
        return result

    monkeypatch.setattr(engine, "_fused", produce)
    query = "zyzzyva" if kind == "denial" else "unmatchedxylophonist"
    if producer == "search":
        found, refs = engine.search(rig.to(PROVIDER), SearchRequest(query=query), clock=lambda: NOW)
        found = found.model_dump()
        items = found["payload"]["items"]
    else:
        found, refs = engine.context(rig.to(PROVIDER, "context"), query, clock=lambda: NOW)
        items = found["items"]
    assert observed == [True] and items == [] and refs == ()
    assert source in refs.origins   # the producer's provenance is kept: MCP egress still refuses the reply
    if kind == "count":
        assert [b["searched"] for b in found["backends"]] == [0 if stop else 1]
        if stop:
            assert all(b["state"] == "partial" for b in found["backends"])
    elif stop:
        assert list(found["denied"]) == []
    else:
        assert any(d["registration_id"] == source and d["why"] == "changed" for d in found["denied"])


@pytest.mark.parametrize("stop", [False, True])
def test_p3_planner_rechecks_earlier_graph_paths(tmp_path, monkeypatch, stop):
    rig, _, source, store = project(tmp_path, monkeypatch, files={"a.py": "import b\n", "b.py": "VALUE = 40\n"})
    scope = grant(source)
    _graph.build(store, store.published().number, clock=lambda: NOW)
    reached = []

    def checkpoint(point):
        if point == "search:found" and not reached:
            reached.append(True)
            if stop:
                cloud.revoke(scope, PROVIDER)

    monkeypatch.setattr(engine, "checkpoint", checkpoint)
    found, event, refs = _planner.run(rig.to(PROVIDER, "plan"), "what imports a.py", [], clock=lambda: NOW)
    assert reached and "relations" in event.chosen
    if stop:
        assert not found.payload.get("paths") and refs == () and event.stop_reason == "refused"
    else:
        assert found.payload["paths"] and refs


@pytest.mark.parametrize("stop", [False, True])
def test_p4_traversal_reads_no_file_after_withdrawal(tmp_path, monkeypatch, stop):
    rig, _, source, store = project(tmp_path, monkeypatch, files={
        "a.md": "# First zyzzyva\n\nThe first reserve is 40.\n",
        "b.md": "# Second zyzzyva\n\nThe second reserve is 50.\n"})
    scope = grant(source)
    _graph.build(store, store.published().number, clock=lambda: NOW)
    real = engine._reread
    opened = []

    def reread(*args, **kwargs):
        opened.append((args[-1].relative, cloud.is_granted(scope, PROVIDER)))
        result = real(*args, **kwargs)
        if stop and len(opened) == 1:
            cloud.revoke(scope, PROVIDER)
        return result

    monkeypatch.setattr(engine, "_reread", reread)
    found, refs = _graph.traverse(rig.to(PROVIDER, "traverse"), "a.md", "contains", clock=lambda: NOW)
    if stop:
        assert len(opened) == 1 and opened[0][1], f"a file was opened after the withdrawal: {opened}"
        assert not found.payload["paths"] and refs == ()
    else:
        assert sorted(name for name, granted in opened if granted) == ["a.md", "b.md"]
        assert found.payload["paths"] and refs


@pytest.mark.parametrize("stop", [False, True])
def test_p5_withdrawn_source_does_not_order_or_count_visible_passages(tmp_path, monkeypatch, stop):
    """One of two sources is revoked after the search read both: the reply equals the next search's, which never
    saw it. (A sharing "no" withdraws every grant for that provider, owner ruling 2026-12-01, so the one-source
    withdrawal here is the registry's revoke.)"""
    rig, _, visible, store = project(tmp_path, monkeypatch, files={"a.md": "apple\n", "b.md": "banana\n"})
    other = rig.project / "other"
    other.mkdir()
    for n in range(6):
        (other / f"draft{n}.md").write_text("apple apple apple\n", encoding="utf-8")
    hidden = rig.add(str(other), clock=lambda: NOW)["source"]
    grant(visible)
    grant(hidden)
    reached = []

    def checkpoint(point):
        if point == "search:checked" and not reached:
            reached.append(True)
            if stop:
                store.revoke(hidden)

    monkeypatch.setattr(engine, "checkpoint", checkpoint)
    request = SearchRequest(query="apple banana", routes=("exact",), top_k=20)
    first, refs = engine.search(rig.to(PROVIDER), request, clock=lambda: NOW)
    again, _ = engine.search(rig.to(PROVIDER), request, clock=lambda: NOW)

    def order(response):
        return [i["path"] for i in response.payload["items"] if i["source"] == visible]

    assert reached and set(order(again)) == {"a.md", "b.md"}
    if stop:
        def ranked(response):
            return [(i["source"], i["path"], i["rank"], [c["rank"] for c in i["contributions"]])
                    for i in response.payload["items"]]

        assert ranked(first) == ranked(again) and first.backends == again.backends
        assert hidden in refs.origins   # it was read: the reply stays bound to it
    else:
        assert {i["source"] for i in first.payload["items"]} == {visible, hidden}


def _managed_project(tmp_path, monkeypatch, changed):
    files = {f"draft{n}.md": "marimba marimba marimba\n" for n in range(5)}
    files["decision.md"] = "The marimba vote stands. " + "other words " * 150
    rig, folder, source, store = project(tmp_path, monkeypatch, files=files)
    generation = store.published().number
    records = [managed.encode(h.passage, source, generation)
               for h in engine._lexical(store, generation).find("marimba", 20).hits]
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
    store.index_path("sqlite", generation).write_bytes(b"synthetic damaged local index")
    if changed:
        for n in range(5):
            (folder / f"draft{n}.md").write_text("Rewritten\n", encoding="utf-8")
    return rig, source


@pytest.mark.parametrize("changed", [False, True])
def test_p6_incomplete_route_keeps_need_unknown(tmp_path, monkeypatch, changed):
    rig, _ = _managed_project(tmp_path, monkeypatch, changed)
    found, event, _ = _planner.run(rig.local("plan"), "marimba", ["marimba"], top_k=1, clock=lambda: NOW)
    assert next(b for b in found.backends if b.route == "exact").state == "failed"
    if changed:
        assert not found.payload["items"]
        assert next(b for b in found.backends if b.route == "structure").state == "partial"
        assert event.needs[0].state == "unknown"
    else:
        assert found.payload["items"] and event.needs[0].state == "found"


@pytest.mark.parametrize("changed", [False, True])
def test_p6_over_mcp_an_incomplete_search_never_says_missing(tmp_path, monkeypatch, changed):
    rig, source = _managed_project(tmp_path, monkeypatch, changed)
    grant(source)
    serve(rig, monkeypatch)
    reply = call("g6_knowledge_search", {"query": "marimba", "needs": ["marimba"], "top_k": 1})
    assert reply["ok"], reply
    need = reply["result"]["decision"]["needs"][0]
    assert need["state"] == ("unknown" if changed else "found")
