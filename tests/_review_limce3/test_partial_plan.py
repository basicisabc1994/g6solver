"""Unrun candidate: the planner calls an incomplete route's unmet need missing."""
from __future__ import annotations

import pytest

from g6._context_engine import _engine as engine, _planner
from g6._context_engine._envelope import SearchRequest
from g6.knowledge.ctx_elastic import elastic, managed
from tests.knowledge.corpus.rig import NOW
from tests.limits.test_context_engine import project


@pytest.mark.parametrize("changed", [False, True])
def test_partial_route_keeps_need_unknown(tmp_path, monkeypatch, changed):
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
    # Fault only the local index this test created. Its persisted readiness stays
    # answered, so the real reader reports failed while the managed route runs.
    store.index_path("sqlite", generation).write_bytes(b"synthetic damaged local index")
    if changed:
        for n in range(5):
            (folder / f"draft{n}.md").write_text("Rewritten\n", encoding="utf-8")
    found, event, _ = _planner.run(rig.local("plan"), "marimba", ["marimba"], top_k=1, clock=lambda: NOW)
    assert event.chosen == ("exact", "structure")
    assert next(b for b in found.backends if b.route == "exact").state == "failed"
    if changed:
        assert not found.payload["items"]
        assert next(b for b in found.backends if b.route == "structure").state == "partial"
        wide, _ = engine.search(rig.local(), SearchRequest(query="marimba", routes=("structure",), top_k=20),
                                clock=lambda: NOW)
        assert [i["path"] for i in wide.payload["items"]] == ["decision.md"]
        assert event.needs[0].state == "unknown", "incomplete search was projected to missing"
    else:
        assert found.payload["items"] and event.needs[0].state == "found"
