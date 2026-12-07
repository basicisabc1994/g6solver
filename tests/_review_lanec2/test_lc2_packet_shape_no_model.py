"""No model anywhere: the context packet's records keep the release's shape.

Ruling S-1: with no explicit caller every site "returns its fixed result ... and reports no reading". The repair adds a
``mechanisms`` entry to every workspace note's metadata and to the packet's retrieval summary, also when no reading
was possible.
"""
from __future__ import annotations

RELEASE_SUMMARY_KEYS = {"candidates", "files_scanned", "truncated", "capped", "unreadable", "missing_roots",
                        "skipped_suffix", "suffixes"}


def _project(tmp_path):
    root = tmp_path / "project"
    (root / "memory").mkdir(parents=True)
    (root / "ledger.py").write_text("ledger_total = 1\n", encoding="utf-8")
    (root / "memory" / "ledger.md").write_text("ledger migration: close the period first\n", encoding="utf-8")
    return root


def test_a_workspace_note_carries_only_the_release_metadata(tmp_path):
    from g6.context.workspace import Workspace

    items = Workspace(_project(tmp_path)).memory_items("ledger", run_id="run-1")
    assert len(items) == 1
    assert items[0].metadata == {"run_id": "run-1"}


def test_the_retrieval_summary_has_the_release_fields(tmp_path):
    from g6.context.retrieve import Retriever

    summary = Retriever(_project(tmp_path)).retrieve("ledger").summary()
    assert summary["candidates"] >= 1                     # control: the retrieval found the file
    assert set(summary) == RELEASE_SUMMARY_KEYS
