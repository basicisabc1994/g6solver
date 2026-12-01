"""With no explicit caller (no request, or an implicit one), the three components that now use
``semantic.directory_sources`` must be the release's: same value, same shape, no consent read, no new file-system call.

Release values were taken by ``review/lanec3/fs_calls.py`` on the release tree (1744ed40) and are restated here.
"""
from __future__ import annotations

import os
from contextlib import nullcontext
from pathlib import Path

import pytest


def _root(tmp_path, parent="plain-project"):
    root = tmp_path / parent / "repo"
    (root / "memory").mkdir(parents=True)
    (root / "ledger.py").write_text("ledger_total = 1\n", encoding="utf-8")
    (root / "memory" / "ledger.md").write_text("ledger migration\n", encoding="utf-8")
    (root / "memory" / "other.md").write_text("unrelated\n", encoding="utf-8")
    return root


def _no_consent(monkeypatch):
    from g6.core import cloud_consent as cloud
    from g6.core import storage

    def refuse(*args, **kwargs):
        raise AssertionError("the no-model path read consent state or asked about a root")

    for name in ("is_granted", "ledger_path", "repository_source", "boundary_sources", "request_sources",
                 "record_sources", "preview"):
        monkeypatch.setattr(cloud, name, refuse)
    monkeypatch.setattr(storage, "contained", refuse)


SCOPES = {"none": nullcontext, "implicit": lambda: __import__("g6.core.semantic", fromlist=["x"]).request(),
          "budget0": lambda: __import__("g6.core.semantic", fromlist=["x"]).request(budget=0)}


@pytest.mark.parametrize("scope", sorted(SCOPES))
@pytest.mark.parametrize("parent", ["plain-project"] + (["aux.project"] if os.name == "nt" else []))
def test_no_consent_read_and_release_values(tmp_path, monkeypatch, scope, parent):
    from g6.context.retrieve import Retriever
    from g6.context.workspace import Workspace
    from g6.grounding.retrieval import TextRetriever

    root = _root(tmp_path, parent)
    _no_consent(monkeypatch)
    with SCOPES[scope]():
        summary = Retriever(root).retrieve("ledger").summary()
        notes = [(i.source, i.metadata) for i in Workspace(root).memory_items("ledger", run_id="r")]
        folder = [(p.source, p.score) for p in TextRetriever.from_folder(root / "memory").search("ledger migration")]
    assert summary == {"candidates": 4, "files_scanned": 3, "truncated": False, "capped": False, "unreadable": 0,
                       "missing_roots": [], "skipped_suffix": 0,
                       "suffixes": [".json", ".md", ".py", ".ts", ".tsx", ".yaml", ".yml"]}
    assert notes == [("memory/ledger.md", {"run_id": "r"})]
    assert folder == [("ledger.md", 1.2055)]


def test_folder_text_search_makes_no_file_system_call_the_release_did_not(tmp_path, monkeypatch):
    """Release (1744ed40): ``from_folder`` + ``search`` with no model resolve no path (0 ``Path.resolve`` calls,
    4 ``os.stat``). Here ``from_folder`` resolves its root for a declaration only an explicit caller uses."""
    from g6.grounding.retrieval import TextRetriever

    root = _root(tmp_path)
    resolved = []
    original = Path.resolve

    def counted(self, *args, **kwargs):
        resolved.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", counted)
    found = TextRetriever.from_folder(root / "memory").search("ledger migration")
    assert [p.source for p in found] == ["ledger.md"]          # control: the search answered
    assert resolved == [], f"the no-model path resolved {len(resolved)} path(s) the release did not"
