"""Unrun candidate: traversal keeps opening later files after an unshare."""
from __future__ import annotations

import pytest

from g6.core import cloud_consent as cloud
from g6._context_engine import _engine as engine, _graph
from tests.knowledge.corpus.rig import NOW
from tests.limits.test_context_engine import PROVIDER, grant, project


@pytest.mark.parametrize("stop", [False, True])
def test_traversal_stops_later_file_reads(tmp_path, monkeypatch, stop):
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
            assert not cloud.is_granted(scope, PROVIDER)
        return result

    monkeypatch.setattr(engine, "_reread", reread)
    found, refs = _graph.traverse(rig.to(PROVIDER, "traverse"), "a.md", "contains", clock=lambda: NOW)
    assert opened
    if stop:
        assert not found.payload["paths"] and refs == ()
        assert all(granted for _, granted in opened), f"later source reads after withdrawal: {opened}"
    else:
        assert {name for name, granted in opened if granted} == {"a.md", "b.md"}
        assert found.payload["paths"] and refs
