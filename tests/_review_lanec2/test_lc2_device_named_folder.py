"""No model anywhere: retrieval over a folder that sits below a folder named like ``aux.project`` or ``com1.notes``.

Windows 11 lets a person make such a folder, and the release's retrieval reads it. The repair now computes a
repository source id for every root before the (absent) reading, through ``repository_source`` and ``contained``,
which refuse a path naming a Windows device. Nothing here configures or injects a model.
"""
from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.skipif(os.name != "nt", reason="the device-name rule of contained() is a Windows rule")


def _repo(tmp_path, parent):
    root = tmp_path / parent / "repo"
    root.mkdir(parents=True)
    (root / "ledger.py").write_text("ledger_total = 1\n", encoding="utf-8")
    memory = root / "memory"
    memory.mkdir()
    (memory / "ledger.md").write_text("ledger migration: close the period first\n", encoding="utf-8")
    return root


@pytest.mark.parametrize("parent", ["aux.project", "plain-project"])
def test_repository_retrieval_answers_without_a_model(tmp_path, parent):
    from g6.context.retrieve import Retriever

    root = _repo(tmp_path, parent)
    assert root.is_dir() and (root / "ledger.py").is_file(), "the fixture folder could not be made"
    found = Retriever(root).retrieve("ledger")
    assert any(h.file_path.endswith("ledger.py") for h in found.candidates)


@pytest.mark.parametrize("parent", ["com1.notes", "plain-notes"])
def test_workspace_notes_answer_without_a_model(tmp_path, parent):
    from g6.context.workspace import Workspace

    root = _repo(tmp_path, parent)
    items = Workspace(root).memory_items("ledger")
    assert [i.source for i in items] == ["memory/ledger.md"]


@pytest.mark.parametrize("parent", ["nul.backup", "plain-folder"])
def test_folder_text_search_answers_without_a_model(tmp_path, parent):
    from g6.grounding.retrieval import TextRetriever

    root = _repo(tmp_path, parent) / "memory"
    found = TextRetriever.from_folder(root).search("ledger migration")
    assert [p.source for p in found] == ["ledger.md"]
