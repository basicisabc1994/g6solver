# SPDX-License-Identifier: Apache-2.0
"""Review revs12a, finding 10: a commit refused with "nothing was indexed" leaves the text it had already read on
disk. ``_build_generation`` writes each file's passages to the staging index file, and with retention "audit" a full
copy to ``retained/``, as it goes; when a later file no longer matches the accepted preview the commit is refused and
the registration revoked, but the staging index file and the audit copies stay (the staging file until some later
publication, the audit copies for good: a revoke removes nothing).

Correct behaviour (``commit``: "a file list that differs from the accepted digest is G6_E_KNOWLEDGE_PREVIEW_CHANGED
and changes nothing"; the refusal: "nothing was indexed"): after the refusal the project's folder holds none of the
folder's text."""
from __future__ import annotations

import pytest

from g6.knowledge import _engine as engine
from g6.knowledge._registry import ProjectStore, Refused
from tests.knowledge.corpus.rig import make


def _refused_commit(tmp_path, monkeypatch, retention):
    rig = make(tmp_path, monkeypatch)
    shown = engine.preview(rig.binding, str(rig.folder), retention=retention)
    first, last = shown.files[0], shown.files[-1]
    phrase = (rig.folder / first.relative).read_bytes()[:60]
    real = engine.read_file
    seen: list[str] = []

    def changing(path, limit, expected=None):
        data = real(path, limit, expected)
        if not seen:                                 # after the first file was read for indexing, the last changes
            (rig.folder / last.relative).write_text("changed while the commit was running\n", encoding="utf-8")
        seen.append(str(path))
        return data

    monkeypatch.setattr(engine, "read_file", changing)
    with pytest.raises(Refused) as refusal:
        engine.commit(rig.binding, shown, "Person")
    assert refusal.value.code == engine.PREVIEW_CHANGED and "nothing was indexed" in refusal.value.reason
    return rig, ProjectStore(rig.binding), phrase


def _holders(store, phrase) -> list[str]:
    return sorted(p.relative_to(store.folder).as_posix() for p in store.folder.rglob("*")
                  if p.is_file() and phrase in p.read_bytes())


def test_control_the_refused_commit_serves_nothing_and_leaves_no_active_source(tmp_path, monkeypatch):
    rig, store, phrase = _refused_commit(tmp_path, monkeypatch, "none")
    assert len(phrase) == 60 and [r.state for r in store.registrations()] == ["revoked"]
    assert store.published() is None and rig.search("decision").payload["items"] == []


def test_a_refused_commit_leaves_no_index_file_holding_the_folders_text(tmp_path, monkeypatch):
    rig, store, phrase = _refused_commit(tmp_path, monkeypatch, "none")
    assert _holders(store, phrase) == [], "the refusal said nothing was indexed"


def test_a_refused_commit_leaves_no_audit_copy(tmp_path, monkeypatch):
    rig, store, phrase = _refused_commit(tmp_path, monkeypatch, "audit")
    kept = sorted(p.name for p in (store.folder / "retained").iterdir()) if (store.folder / "retained").exists() else []
    assert kept == [], f"{len(kept)} audit copies were kept for a commit that was refused"
