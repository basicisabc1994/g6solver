"""Unrun CER-4 candidate on the managed route; all transport is an offline fake."""
from __future__ import annotations

import pytest

from g6._context_engine import _engine as engine
from g6._context_engine._envelope import SearchRequest
from g6.knowledge.ctx_elastic import elastic, managed
from tests.knowledge.corpus.rig import NOW
from tests.limits.test_context_engine import project


@pytest.mark.parametrize("changed", [False, True])
@pytest.mark.parametrize("top_k", [1, 20])
def test_managed_window_does_not_answer_none_over_intact_match(tmp_path, monkeypatch, changed, top_k):
    files = {f"draft{n}.md": "marimba marimba marimba\n" for n in range(5)}
    files["decision.md"] = "The marimba vote stands. " + "other words " * 150
    rig, folder, source, store = project(tmp_path, monkeypatch, files=files)
    generation = store.published().number
    hits = engine._lexical(store, generation).find("marimba", 20).hits
    assert len(hits) == 6
    records = [managed.encode(hit.passage, source, generation) for hit in hits]
    records.sort(key=lambda r: ("decision.md" in r["source"]["uri"], r["source"]["uri"]))
    assert "decision.md" in records[-1]["source"]["uri"]
    calls = []

    def offline(method, path, body, caller):
        assert method == "POST" and path.endswith("/_search"), "unexpected fake-server operation"
        calls.append(body)
        # A normal finite server result, honoring the reader's exact size/filter.
        # Production sends no changed-file exclusion and no offset/search_after.
        selected = records[:body["size"]]
        return {"_shards": {"total": 1, "successful": 1, "failed": 0}, "hits": {
            "total": {"value": len(records), "relation": "eq"},
            "hits": [{"_id": r["passage_id"], "_score": float(10-n), "_source": r}
                     for n, r in enumerate(selected)]}}

    monkeypatch.setattr(elastic, "_call", offline)  # never opens a service/socket
    store.backend_state(generation, "elastic_managed", "answered", {"written": 6, "read_back": 6},
                        registration_id=source)
    if changed:
        for n in range(5):
            (folder / f"draft{n}.md").write_text("Rewritten\n", encoding="utf-8")
    found, _ = engine.search(rig.local(), SearchRequest(query="marimba", top_k=top_k, routes=("structure",)),
                            clock=lambda: NOW)
    items = found.payload["items"]
    if changed:
        wide, _ = engine.search(rig.local(), SearchRequest(query="marimba", top_k=20, routes=("structure",)),
                               clock=lambda: NOW)
        assert [i["path"] for i in wide.payload["items"]] == ["decision.md"], "control: intact match exists"
        assert (items and items[0]["path"] == "decision.md") or found.payload.get("refused") or all(
            b.state not in {"answered", "empty"} for b in found.backends), (
                f"managed route answered none over an intact match: {[(b.state, b.reason) for b in found.backends]}")
    else:
        assert items and items[0]["path"].startswith("draft")
    assert calls
