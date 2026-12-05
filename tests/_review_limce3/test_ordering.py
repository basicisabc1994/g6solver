"""Unrun candidate: old scope statistics still order the surviving passages."""
from __future__ import annotations

import pytest

from g6.core import cloud_consent as cloud
from g6._context_engine import _engine as engine
from g6._context_engine._envelope import SearchRequest
from g6._context_engine._registry import ProjectStore  # ADAPTED: import for the registry revoke below
from tests.knowledge.corpus.rig import NOW
from tests.limits.test_context_engine import PROVIDER, grant, project


@pytest.mark.parametrize("stop", [False, True])
def test_withdrawn_source_cannot_order_visible_passages(tmp_path, monkeypatch, stop):
    rig, _, visible, _ = project(tmp_path, monkeypatch, files={"a.md": "apple\n", "b.md": "banana\n"})
    other = rig.project / "other"
    other.mkdir()
    for n in range(6):
        (other / f"draft{n}.md").write_text("apple apple apple\n", encoding="utf-8")
    hidden = rig.add(str(other), clock=lambda: NOW)["source"]
    grant(visible)
    scope = grant(hidden)
    reached = []

    def checkpoint(point):
        if point == "search:checked" and not reached:
            reached.append(True)
            if stop:
                # ADAPTED (lane builder, for the lead to confirm): owner ruling 2026-12-01 makes any sharing "no"
                # withdraw every grant for the provider, so cloud.revoke here also withdrew the visible source and
                # the second search returned nothing. The one-source withdrawal is the registry's revoke.
                ProjectStore(rig.binding).revoke(hidden)
                assert cloud.is_granted(scope, PROVIDER)
                assert hidden not in engine.scope_of(ProjectStore(rig.binding), rig.to(PROVIDER), NOW)[0]

    monkeypatch.setattr(engine, "checkpoint", checkpoint)
    request = SearchRequest(query="apple banana", routes=("exact",), top_k=20)
    first, _ = engine.search(rig.to(PROVIDER), request, clock=lambda: NOW)
    again, _ = engine.search(rig.to(PROVIDER), request, clock=lambda: NOW)
    order = lambda response: [i["path"] for i in response.payload["items"] if i["source"] == visible]
    assert reached and set(order(first)) == set(order(again)) == {"a.md", "b.md"}
    assert order(first) == order(again), f"withdrawn-source words still selected visible order: {order(first)} != {order(again)}"
