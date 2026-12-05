"""Candidate s12b#12 boundary beyond the committed lane's five changed files."""
from __future__ import annotations

import pytest

from g6._context_engine import _engine as engine
from tests.limits.test_context_engine import project


@pytest.mark.parametrize("changed_count", [0, 5, engine.ROUNDS * engine.OVERSAMPLE + 1])
@pytest.mark.parametrize("top_k", [1, 20])
def test_changed_files_beyond_round_budget_do_not_report_false_none(tmp_path, monkeypatch, changed_count, top_k):
    files = {f"draft{n:03}.md": "marimba marimba marimba\n" for n in range(changed_count)}
    files["decision.md"] = "The marimba vote stands. " + "other words " * 150
    rig, folder, _, _ = project(tmp_path, monkeypatch, files=files)
    initial = rig.items("marimba", top_k=20)
    assert len(initial) == changed_count + 1 and initial[-1]["path"] == "decision.md"
    for n in range(changed_count):
        (folder / f"draft{n:03}.md").write_text("Rewritten\n", encoding="utf-8")
    first = rig.search("marimba", top_k=top_k)
    again = rig.search("marimba", top_k=top_k)
    paths = [[item["path"] for item in result.payload["items"]] for result in (first, again)]
    assert paths == [["decision.md"], ["decision.md"]], (
        f"{changed_count} changed files, k={top_k}: paths={paths}; "
        f"first backends={[(b.state, b.searched) for b in first.backends]}")
