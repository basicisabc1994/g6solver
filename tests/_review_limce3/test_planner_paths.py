"""Unrun candidate: a path survives withdrawal during the later passage search."""
from __future__ import annotations

import pytest

from g6.core import cloud_consent as cloud
from g6._context_engine import _engine as engine, _graph, _planner
from tests.knowledge.corpus.rig import NOW
from tests.limits.test_context_engine import PROVIDER, grant, project


@pytest.mark.parametrize("stop", [False, True])
def test_planner_rechecks_earlier_graph_paths(tmp_path, monkeypatch, stop):
    rig, _, source, store = project(tmp_path, monkeypatch, files={
        "a.py": "import b\n", "b.py": "VALUE = 40\n"})
    scope = grant(source)
    _graph.build(store, store.published().number, clock=lambda: NOW)
    before, _ = _graph.traverse(rig.to(PROVIDER, "traverse"), "a.py", "imports", clock=lambda: NOW)
    assert before.payload["paths"], "control: the actual graph has an import path"
    reached = []

    def checkpoint(point):
        if point == "search:found" and not reached:
            reached.append(True)
            if stop:
                cloud.revoke(scope, PROVIDER)
                assert not cloud.is_granted(scope, PROVIDER)

    monkeypatch.setattr(engine, "checkpoint", checkpoint)
    found, event, refs = _planner.run(rig.to(PROVIDER, "plan"), "what imports a.py", [], clock=lambda: NOW)
    assert reached and "relations" in event.chosen
    if stop:
        again, again_refs = _graph.traverse(rig.to(PROVIDER, "traverse"), "a.py", "imports", clock=lambda: NOW)
        assert again.payload["paths"] == [] and again_refs == ()
        assert not found.payload.get("paths"), "planner returned a graph row after destination withdrawal"
        assert refs == ()
    else:
        assert found.payload["paths"] and refs
