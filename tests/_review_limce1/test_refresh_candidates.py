"""Unconfirmed review candidates. Run outside the denied pytest temp boundary.

Every stop is injected after setup, through a real revoke, not a substituted
permission predicate. The paired controls exercise the same production path.
"""
from __future__ import annotations

import pytest

from g6.core import cloud_consent as cloud
from g6._context_engine import _engine as engine, _refresh
from g6._context_engine._lexical import ScopedLexical
from g6._context_engine._registry import ProjectStore, Refused
from tests.knowledge.corpus.rig import NOW
from tests.limits.test_context_engine import PROVIDER, grant, project


def refresh_or_refusal(rig, acc=None):
    try:
        return engine.refresh(acc or rig.local("refresh"), clock=lambda: NOW)
    except Refused as exc:
        assert exc.code == _refresh.REFRESH_FAILED
        return {"state": "unavailable", "sources": []}


@pytest.mark.parametrize("stop_at", ["none", "read_back", "publish"])
def test_publication_serializes_with_revocation(tmp_path, monkeypatch, stop_at):
    rig, folder, source, store = project(tmp_path, monkeypatch, retention="audit")
    previous = store.published().number
    old_index = store.index_path("sqlite", previous).read_bytes()
    old_copies = {p.name: p.read_bytes() for p in (store.folder / "retained").glob("*")}
    (folder / "ledger.md").write_text("# Zyzzyva\n\nThe replacement reserve is 41.\n", encoding="utf-8")
    real_publish = ProjectStore.publish
    stopped = []

    def revoke():
        engine.revoke(rig.local("revoke"), source)
        stopped.append(True)
        assert store.registration(source).state == "revoked"

    def checkpoint(name):
        if stop_at == "read_back" and name == "refresh:read_back":
            revoke()

    def publish(self, *args, **kwargs):
        if stop_at == "publish":
            # A concurrent revoker commits after _stopped returns, before
            # publish enters its own BEGIN IMMEDIATE. No lock is held here.
            revoke()
        return real_publish(self, *args, **kwargs)

    monkeypatch.setattr(engine, "checkpoint", checkpoint)
    monkeypatch.setattr(ProjectStore, "publish", publish)
    done = refresh_or_refusal(rig)
    assert store.index_path("sqlite", previous).read_bytes() == old_index
    if stop_at == "none":
        assert done["state"] == "published" and store.published().number > previous
        assert rig.items("replacement")
    else:
        assert stopped == [True]
        assert done["state"] != "published", "a revoked registration was published after the final guard"
        assert store.published().number == previous
        assert {p.name: p.read_bytes() for p in (store.folder / "retained").glob("*")} == old_copies
        assert not store.index_path("sqlite", previous + 1).exists()


@pytest.mark.parametrize("stop", [False, True])
def test_revocation_inside_reread_prevents_following_writes(tmp_path, monkeypatch, stop):
    rig, folder, source, store = project(tmp_path, monkeypatch, retention="audit")
    previous = store.published().number
    (folder / "ledger.md").write_text("# Zyzzyva\n\nThe replacement reserve is 41.\n", encoding="utf-8")
    real_read = _refresh.read_file
    real_add, real_retain, real_receipt = ScopedLexical.add, ProjectStore.retain, ProjectStore.receipt
    phase = {"after_read": False, "revoked": False}
    writes = []

    def read(*args, **kwargs):
        data = real_read(*args, **kwargs)
        phase["after_read"] = True
        if stop:
            engine.revoke(rig.local("revoke"), source)
            phase["revoked"] = True
        return data

    def add(self, *args, **kwargs):
        if phase["after_read"]:
            writes.append(("index.add", phase["revoked"]))
        return real_add(self, *args, **kwargs)

    def retain(self, *args, **kwargs):
        if phase["after_read"]:
            writes.append(("audit.retain", phase["revoked"]))
        return real_retain(self, *args, **kwargs)

    def receipt(self, item):
        if phase["after_read"] and item.action == "add":
            writes.append(("receipt.add", phase["revoked"]))
        return real_receipt(self, item)

    monkeypatch.setattr(_refresh, "read_file", read)
    monkeypatch.setattr(ScopedLexical, "add", add)
    monkeypatch.setattr(ProjectStore, "retain", retain)
    monkeypatch.setattr(ProjectStore, "receipt", receipt)
    done = refresh_or_refusal(rig)
    assert phase["after_read"]
    if stop:
        assert done["state"] != "published" and store.published().number == previous
        assert writes == [], f"source-derived writes after revoke returned: {writes}"
    else:
        assert done["state"] == "published"
        assert {op for op, revoked in writes if not revoked} == {"index.add", "audit.retain", "receipt.add"}


@pytest.mark.parametrize("stop", [False, True])
def test_unchanged_refresh_rechecks_before_recording(tmp_path, monkeypatch, stop):
    rig, folder, source, store = project(tmp_path, monkeypatch)
    # An addition needs a new preview; it does not trigger staging. Its name
    # nevertheless goes in the summary returned by an unchanged refresh.
    name = "new-private-file.md"
    (folder / name).write_text("# New private file\n", encoding="utf-8")
    before = len(store.rereads(source))

    def checkpoint(point):
        if stop and point == "refresh:tombstoned":
            engine.revoke(rig.local("revoke"), source)

    monkeypatch.setattr(engine, "checkpoint", checkpoint)
    done = refresh_or_refusal(rig)
    if stop:
        assert store.registration(source).state == "revoked"
        assert len(store.rereads(source)) == before, "unchanged fast path records a receipt after revocation"
        assert done["state"] != "unchanged" and done.get("sources", []) == []
    else:
        assert done["state"] == "unchanged" and len(store.rereads(source)) == before + 1
        assert name in str(done["sources"])


@pytest.mark.parametrize("stop", [False, True])
def test_refresh_honours_midcall_sharing_withdrawal(tmp_path, monkeypatch, stop):
    rig, folder, source, store = project(tmp_path, monkeypatch)
    scope = grant(source)
    (folder / "ledger.md").write_text("# Zyzzyva\n\nThe replacement reserve is 41.\n", encoding="utf-8")
    opened = []
    real = _refresh.read_file

    def checkpoint(point):
        if stop and point == "refresh:tombstoned":
            cloud.revoke(scope, PROVIDER)
            assert not cloud.is_granted(scope, PROVIDER)

    def read(path, *args, **kwargs):
        opened.append(path.name)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(engine, "checkpoint", checkpoint)
    monkeypatch.setattr(_refresh, "read_file", read)
    done = refresh_or_refusal(rig, rig.to(PROVIDER, "refresh"))
    if stop:
        assert opened == [], f"refresh read files for a destination whose sharing grant was withdrawn: {opened}"
        assert done["state"] != "published"
    else:
        assert done["state"] == "published" and opened == ["ledger.md"]
