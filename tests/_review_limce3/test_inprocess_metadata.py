"""Unrun candidates: metadata at the real producer/final-use boundary."""
from __future__ import annotations

import pytest

from g6.core import cloud_consent as cloud
from g6._context_engine import _engine as engine
from g6._context_engine._envelope import SearchRequest
from tests.knowledge.corpus.rig import NOW
from tests.limits.test_context_engine import PROVIDER, grant, project


@pytest.mark.parametrize("producer", ["search", "context"])
@pytest.mark.parametrize("kind", ["count", "denial"])
@pytest.mark.parametrize("stop", [False, True])
def test_final_use_hides_inprocess_metadata(tmp_path, monkeypatch, producer, kind, stop):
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
            assert not cloud.is_granted(scope, PROVIDER)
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
    if kind == "count":
        counts = [b["searched"] for b in found["backends"]]
        assert counts == [0 if stop else 1], f"withdrawn-source backend count: {counts}"
    elif stop:
        # ADAPTED: a search reply's denied is a tuple, so it is compared as a list; the assertion is unchanged.
        assert list(found["denied"]) == [], f"withdrawn-source denial survived final use: {found['denied']}"
    else:
        assert any(d["registration_id"] == source and d["why"] == "changed" for d in found["denied"])
