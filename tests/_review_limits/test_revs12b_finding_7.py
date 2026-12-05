# SPDX-License-Identifier: Apache-2.0
"""Review revs12b, finding 7: two steps that are refused still leave what they wrote, against the repair's statement
for findings 10 and 13 ("a commit or a refresh that does not publish abandons its staged generation and removes
what it wrote, audit copies included"; "a refused commit remove[s its] preview listing"; "every unlink is the
checked removal").

* ``_refresh._publish`` abandons the staged generation of a refresh that failed, and nothing else: an audit copy
  ``store.retain`` wrote for a file read before the failure stays in ``retained/``. (The author's test of this
  breaks ``index.add``, which runs before the first ``retain``, so it cannot see the copy.)
* ``_engine.commit`` calls ``discard_preview`` for a refused commit and drops its answer: a listing that could not be
  unlinked (the person has it open, as the dialog invites) stays, on no pending list, and nobody is told.

Correct behaviour: after a refresh that did not publish, ``retained/`` holds what it held before; after a refused
commit the listing is gone, or it is on the durable list of removals still to do."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from g6.knowledge import _engine as engine
from g6.knowledge._registry import ProjectStore, Refused
from tests.knowledge.corpus.rig import NOW, make


def _audited(tmp_path, monkeypatch):
    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / "private"
    folder.mkdir()
    for name in ("a.md", "b.md"):
        (folder / name).write_text(f"# {name}\n\nThe first text of {name}.\n", encoding="utf-8")
    source = rig.add(str(folder), retention="audit")["source"]
    return rig, folder, source, ProjectStore(rig.binding)


def _retained(store) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted((store.folder / "retained").glob("*"))}


def test_control_a_refresh_that_publishes_keeps_the_new_audit_copy(tmp_path, monkeypatch):
    rig, folder, _, store = _audited(tmp_path, monkeypatch)
    assert len(_retained(store)) == 2
    (folder / "a.md").write_text("# a.md\n\nThe zyzzyva text of a.md.\n", encoding="utf-8")
    assert engine.refresh(rig.local("refresh"), clock=lambda: NOW)["state"] == "published"
    assert sum(b"zyzzyva" in data for data in _retained(store).values()) == 1


def test_a_refresh_that_does_not_publish_leaves_the_audit_copy_it_wrote(tmp_path, monkeypatch):
    rig, folder, _, store = _audited(tmp_path, monkeypatch)
    before = _retained(store)
    (folder / "a.md").write_text("# a.md\n\nThe zyzzyva text of a.md.\n", encoding="utf-8")
    (folder / "b.md").write_text("# b.md\n\nThe second text of b.md.\n", encoding="utf-8")

    def meanwhile(name):
        if name == "refresh:pending":           # b.md changes once more while the refresh runs
            (folder / "b.md").write_text("# b.md\n\nThe third text of b.md.\n", encoding="utf-8")

    monkeypatch.setattr(engine, "checkpoint", meanwhile)
    done = engine.refresh(rig.local("refresh"), clock=lambda: NOW)
    assert done["state"] == "unavailable" and "G6_E_KNOWLEDGE_REFRESH" in done["reason"], done
    assert [g.state for g in store.generations()] == ["published", "abandoned"], "control: nothing was published"
    assert not store.index_path("sqlite", 2).exists(), "control: the staged index is gone"
    after = _retained(store)
    assert after == before, (
        "the refresh did not publish, and retained/ now holds an audit copy of bytes no generation indexes: "
        f"{[name for name in after if name not in before]}")


@pytest.mark.skipif(sys.platform != "win32", reason="not reached: an open file can be unlinked here")
def test_a_refused_commit_whose_listing_is_open_leaves_it_and_records_nothing(tmp_path, monkeypatch):
    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / "private"
    folder.mkdir()
    (folder / "okapi-ledger.md").write_text("# Ledger\n\nThe reserve is 40.\n", encoding="utf-8")
    shown = engine.preview(rig.binding, str(folder))
    listing = Path(shown.listing_path)
    (folder / "late.md").write_text("# Late\n\nAdded while the dialog was open.\n", encoding="utf-8")
    with open(listing, "rb"):                                       # the person is reading the listing
        with pytest.raises(Refused) as refused:
            engine.commit(rig.binding, shown, "Person")
    assert refused.value.code == engine.PREVIEW_CHANGED
    pending = ProjectStore(rig.binding).pending_removals()
    assert not listing.exists() or any(listing.name in key for key in pending), (
        "the commit was refused, its listing (every file name and hash of the folder) is still on disk, and no "
        f"pending removal records it (pending: {pending}); the refusal says nothing about it")


def test_control_a_refused_commit_removes_a_listing_nobody_holds_open(tmp_path, monkeypatch):
    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / "private"
    folder.mkdir()
    (folder / "okapi-ledger.md").write_text("# Ledger\n\nThe reserve is 40.\n", encoding="utf-8")
    shown = engine.preview(rig.binding, str(folder))
    (folder / "late.md").write_text("# Late\n", encoding="utf-8")
    with pytest.raises(Refused):
        engine.commit(rig.binding, shown, "Person")
    assert not Path(shown.listing_path).exists()
