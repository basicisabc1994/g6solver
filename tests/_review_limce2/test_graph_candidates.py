"""Unrun graph candidates; source metadata is distinct from public registration ids."""
from __future__ import annotations

import pytest

from g6.core import cloud_consent as cloud
from g6._context_engine import _engine as engine, _graph
from tests.knowledge.corpus.rig import NOW, serve
from tests.limits.test_context_engine import PROVIDER, grant, project
from tests._review_limce2.test_reply_candidates import call


@pytest.mark.parametrize("stop", [False, True])
def test_late_graph_withdrawal_hides_start_existence_and_counts(tmp_path, monkeypatch, stop):
    rig, _, source, store = project(tmp_path, monkeypatch)
    scope = grant(source)
    _graph.build(store, store.published().number, clock=lambda: NOW)
    real_read = engine._reread
    observed = []

    def reread(*args, **kwargs):
        result = real_read(*args, **kwargs)
        observed.append(True)
        if stop and len(observed) == 1:
            cloud.revoke(scope, PROVIDER)
            assert not cloud.is_granted(scope, PROVIDER)
        return result

    monkeypatch.setattr(engine, "_reread", reread)
    acc = rig.to(PROVIDER, "traverse")
    found, refs = _graph.traverse(acc, "ledger.md", "contains", clock=lambda: NOW)
    assert observed
    if stop:
        again, again_refs = _graph.traverse(acc, "ledger.md", "contains", clock=lambda: NOW)
        assert refs == again_refs == () and found.payload["paths"] == []
        assert found.payload == again.payload, "late withdrawal still confirms that ledger.md is a graph start"
        assert found.backends[0].searched == again.backends[0].searched == 0
    else:
        assert found.payload["paths"] and found.payload["start_found"] and refs


@pytest.mark.parametrize("stop", [False, True])
def test_mcp_graph_build_stops_reading_and_storing_after_unshare(tmp_path, monkeypatch, stop):
    # CER-1 explicitly mentions graph rows after destination sharing withdrawal.
    # ensure/build describe local derived data; the lead should resolve that scope
    # distinction if local rebuilding is intended to be exempt from CER-1.
    rig, _, source, store = project(tmp_path, monkeypatch, files={
        "a.md": "# Zyzzyva alpha\n\nThe reserve is 40.\n",
        "b.md": "# Zyzzyva beta\n\nThe vote passed.\n"})
    scope = grant(source)
    serve(rig, monkeypatch)
    real_read = engine._reread
    opened, after = [], []

    def reread(*args, **kwargs):
        if stop and opened:
            after.append(args[-1].relative)
        result = real_read(*args, **kwargs)
        opened.append(args[-1].relative)
        if stop and len(opened) == 1:
            cloud.revoke(scope, PROVIDER)
            assert not cloud.is_granted(scope, PROVIDER)
        return result

    monkeypatch.setattr(engine, "_reread", reread)
    reply = call("g6_knowledge_paths", {"start": "a.md", "relation": "contains"})
    nodes, edges = store.graph(store.published().number)
    if stop:
        assert reply.get("ok") is not True  # pinned origins should refuse MCP egress
        assert after == [], f"graph read more files after destination unshare: {after}"
        assert not nodes and not edges, "graph stored source rows after destination unshare"
    else:
        assert reply["ok"] and opened and nodes and edges
