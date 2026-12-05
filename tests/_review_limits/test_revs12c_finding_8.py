"""Reproduction from s12c#8: an expired source must not feed a graph build."""
from datetime import timedelta

import pytest

from g6._context_engine import _engine as engine, _graph
from g6._context_engine._registry import ProjectStore
from tests.knowledge.corpus.rig import NOW, make


@pytest.mark.parametrize("expired", [False, True])
def test_graph_reads_and_keeps_only_unexpired_sources(tmp_path, monkeypatch, expired):
    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / "notes"
    folder.mkdir()
    (folder / "ledger.md").write_text("# Zyzzyva heading\n\nThe reserve is 40.\n", encoding="utf-8")
    rig.add(str(folder), expires_days=1, clock=lambda: NOW)
    store = ProjectStore(rig.binding)
    generation = store.published().number
    opened = []
    real = engine._reread

    def reread(*args):
        opened.append(args[-1].relative)
        return real(*args)

    monkeypatch.setattr(engine, "_reread", reread)
    _graph.build(store, generation, clock=lambda: NOW + timedelta(days=2 if expired else 0))
    nodes, edges = store.graph(generation)
    nodes = nodes or []  # LEAD NOTE 2026-12-02 (ruling CE-2): graph() represents a graph without nodes as None.
    if expired:
        assert opened == [] and nodes == [] and edges == []
    else:
        assert opened == ["ledger.md"] and any("Zyzzyva heading" in body for body in nodes) and edges
