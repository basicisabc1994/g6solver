"""A model's reply replaces a fixed-rule result outright, and the result carries no sign of it.

At the "choose" sites the merge adds, whatever valid reply the configured model gives stands in for what the fixed
rule found. An empty list is a valid reply. The returned objects (``Retrieval``, the examples shown) have no field
that says a model was involved, so the caller reads "nothing matched".
"""
from __future__ import annotations

from types import SimpleNamespace

from lc1_support import configured


def test_keyword_candidates_are_not_emptied(tmp_path, monkeypatch):
    from g6.context.retrieve import Retriever

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "ledger.py").write_text("def close_ledger():\n    return 'closed'\n", encoding="utf-8")
    configured(monkeypatch, {"retrieval": {"value": [], "reason": "nothing looks relevant"}})
    found = Retriever(repo).retrieve("ledger")
    assert [handle.file_path for handle in found.candidates], (
        f"the file that names the query's word was scanned ({found.files_scanned} file) and no candidate came back")


def test_declared_examples_are_not_emptied(monkeypatch):
    from g6.metaharness.exemplars import Bank

    bank = Bank([SimpleNamespace(input="refund the duplicate invoice for billing", expected="finance"),
                 SimpleNamespace(input="reset the tenant cache", expected="ops")])
    configured(monkeypatch, {"exemplars": {"value": [], "reason": "none fits"}})
    assert bank.nearest("who handles the billing invoice", 1) == [("refund the duplicate invoice for billing", "finance")]


def test_memory_notes_that_match_the_task_are_not_emptied(tmp_path, monkeypatch):
    from g6.context.workspace import Workspace

    root = tmp_path / "workspace"
    (root / "memory").mkdir(parents=True)
    (root / "memory" / "ledger.md").write_text("ledger migration: close the period first\n", encoding="utf-8")
    configured(monkeypatch, {"retrieval": {"value": [], "reason": "nothing looks relevant"}})
    items = Workspace(root).memory_items("ledger")
    assert [item.value.strip() for item in items] == ["ledger migration: close the period first"]
