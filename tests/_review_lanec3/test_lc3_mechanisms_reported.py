"""F4's other half: with an explicit caller, the reading is listed where the result carries it (S-9, S-11). The repair
made the key conditional; these check its content when a reading ran (single-line mutations of the two value lines
survived every earlier test)."""
from __future__ import annotations


def _root(tmp_path):
    root = tmp_path / "repo"
    (root / "memory").mkdir(parents=True)
    (root / "ledger.py").write_text("ledger_total = 1\n", encoding="utf-8")
    (root / "memory" / "ledger.md").write_text("ledger migration\n", encoding="utf-8")
    return root


def test_retrieval_summary_lists_the_reading(tmp_path):
    from g6.context.retrieve import Retriever
    from g6.core import semantic
    from g6.core.llm import FakeLLM

    caller = FakeLLM(default='{"value": [], "reason": ""}')
    with semantic.request(llm=caller):
        summary = Retriever(_root(tmp_path)).retrieve("ledger").summary()
    assert len(caller.calls) == 1
    assert [m["kind"] for m in summary.get("mechanisms", [])] == ["retrieval"], summary


def test_workspace_note_lists_the_reading(tmp_path):
    from g6.context.workspace import Workspace
    from g6.core import semantic
    from g6.core.llm import FakeLLM

    caller = FakeLLM(default='{"value": ["0"], "reason": ""}')
    with semantic.request(llm=caller):
        items = Workspace(_root(tmp_path)).memory_items("ledger", run_id="r")
    assert len(caller.calls) == 1 and items
    assert [m["kind"] for m in items[0].metadata.get("mechanisms", [])] == ["retrieval"], items[0].metadata
