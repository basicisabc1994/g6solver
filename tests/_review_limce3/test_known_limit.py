"""Unrun acceptance of D1's exact limit; deliberately permits the in-progress read."""
from __future__ import annotations

import pytest

from g6.core import cloud_consent as cloud
from g6._context_engine import _engine as engine, _refresh, _walk
from g6._context_engine._registry import ProjectStore, Refused
from tests.knowledge.corpus.rig import NOW
from tests.limits.test_context_engine import PROVIDER, grant, project


@pytest.mark.parametrize("phase", ["walk", "index"])
@pytest.mark.parametrize("stop", ["none", "revoke", "unshare"])
def test_known_limit_never_publishes_completed_read(tmp_path, monkeypatch, phase, stop):
    rig, folder, source, store = project(tmp_path, monkeypatch, retention="audit")
    scope = grant(source)
    previous = store.published().number
    index = store.index_path("sqlite", previous).read_bytes()
    copies = {p.name: p.read_bytes() for p in (store.folder / "retained").glob("*")}
    (folder / "ledger.md").write_text("# Replacement\n\nThe replacement reserve is 41.\n", encoding="utf-8")
    module = _walk if phase == "walk" else _refresh
    real = module.read_file
    reads = []

    def read(*args, **kwargs):
        if not reads:
            if stop == "revoke":
                ProjectStore(rig.binding).revoke(source)
            elif stop == "unshare":
                cloud.revoke(scope, PROVIDER)
        data = real(*args, **kwargs)  # accepted limit: the guard already returned
        reads.append(data)
        return data

    monkeypatch.setattr(module, "read_file", read)
    try:
        done = engine.refresh(rig.to(PROVIDER, "refresh"), clock=lambda: NOW)
    except Refused as exc:
        assert stop != "none" and exc.code == _refresh.REFRESH_FAILED
        done = {"state": "unavailable"}
    assert len(reads) == 1 and b"replacement reserve" in reads[0]
    assert store.index_path("sqlite", previous).read_bytes() == index
    if stop == "none":
        assert done["state"] == "published" and store.published().number > previous
    else:
        assert done["state"] != "published" and store.published().number == previous
        assert not store.index_path("sqlite", previous + 1).exists()
        assert {p.name: p.read_bytes() for p in (store.folder / "retained").glob("*")} == copies
