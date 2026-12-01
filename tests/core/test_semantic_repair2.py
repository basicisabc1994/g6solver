# SPDX-License-Identifier: Apache-2.0
"""Review 2 regressions using supplied filesystem observations, without scratch folders."""
import os
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core import semantic
from g6.core.llm import FakeLLM


@pytest.mark.skipif(os.name != "nt", reason="Windows device-name refusal")
def test_device_named_root_with_explicit_cloud_caller_keeps_fixed_result(monkeypatch):
    from g6.context.retrieve import Retriever
    from g6.core import cloud_consent as cloud, llm
    from g6.core.storage import PathRefused

    root = Path(__file__).resolve().parents[2] / ".build" / "aux.project" / "repo"
    with pytest.raises(PathRefused):
        cloud.repository_source(root)
    retriever = Retriever(root)
    file = root / "ledger.py"
    # Supply the file observation; source admission still checks the real device-named path.
    monkeypatch.setattr(retriever, "_files", lambda: ([file], False, (), 0))
    monkeypatch.setattr(Path, "read_text", lambda *args, **kwargs: "ledger_total = 1\n")
    sent = []
    monkeypatch.setattr(llm, "_post_json", lambda *args, **kwargs: sent.append(True) or {})
    caller = llm.OpenAICompatibleCaller("stand-in", base_url="https://example.invalid/v1", api_key="stand-in")
    monkeypatch.setattr(cloud, "is_granted", lambda *args: True)
    with semantic.request(llm=caller) as scope:
        result = retriever.retrieve("ledger")
    assert [h.kind for h in result.candidates] == ["file_path", "grep_result"]
    assert all(h.file_path == "ledger.py" for h in result.candidates)
    assert not sent
    assert scope.mechanisms[-1]["reason"] == "consent not given"


def test_summary_without_readings_has_exactly_release_fields():
    from g6.context.retrieve import Retrieval

    assert Retrieval(query="ledger", candidates=(), files_scanned=0).summary() == {
        "candidates": 0, "files_scanned": 0, "truncated": False, "capped": False,
        "unreadable": 0, "missing_roots": [], "skipped_suffix": 0, "suffixes": []}


@pytest.mark.parametrize("limit", [0, 1])
def test_workspace_notes_keep_release_metadata_and_zero_limit(monkeypatch, limit):
    from g6.context.workspace import Workspace
    from g6.core import cloud_consent as cloud

    monkeypatch.setattr(cloud, "repository_source", lambda *args: pytest.fail("no caller must not inspect roots"))
    root = Path(__file__).resolve().parent
    note = root / "memory" / "ledger.md"
    monkeypatch.setattr(Path, "is_dir", lambda _: True)
    monkeypatch.setattr(Path, "glob", lambda *args: iter([note]))
    monkeypatch.setattr(Path, "is_file", lambda _: True)
    monkeypatch.setattr(Path, "read_text", lambda *args, **kwargs: "ledger migration")
    monkeypatch.setattr(Path, "stat", lambda *args, **kwargs: SimpleNamespace(st_mtime=0))
    items = Workspace(root).memory_items("ledger", run_id="run-1", limit=limit)
    assert [item.source for item in items] == ["memory/ledger.md"]
    assert items[0].metadata == {"run_id": "run-1"}


@pytest.mark.parametrize("outer_budget", [None, 0, 2])
def test_reformulations_use_plan_limit_even_when_semantic_budget_is_smaller(monkeypatch, outer_budget):
    from g6._context_engine import _planner as planner
    from g6.core import cloud_consent as cloud

    store = SimpleNamespace(published=lambda: None, registrations=lambda: [], use=lambda *args, **kwargs: (None, []))
    monkeypatch.setattr(planner, "ProjectStore", lambda _: store)
    monkeypatch.setattr(planner, "_record", lambda *args: None)
    monkeypatch.setattr("g6._context_engine._dispatch.routes_for", lambda *args, **kwargs:
                        [(SimpleNamespace(name="exact"), "")])

    def search(acc, request, **kwargs):
        item = {"passage_id": request.query, "source": "fixture", "view": {"text": request.query},
                "contributions": []}
        return (planner.SearchResponse(request=request, generation=None, payload={"kind": "passages", "items": [item]}),
                (cloud.Source.text("fixture", request.query, request.query),))

    monkeypatch.setattr(planner.engine, "search", search)
    # Rendering and token sizing are independent of the planner's call accounting.
    monkeypatch.setattr(planner, "PassageItem", lambda **kwargs: SimpleNamespace(**kwargs))
    monkeypatch.setattr(planner, "tokens_of", lambda _: 1)
    caller = FakeLLM(lambda *_: '{"query":"zeta' + str(len(caller.calls)) + '"}')
    scope = nullcontext() if outer_budget is None else semantic.request(budget=outer_budget)
    with scope:
        _, event, _ = planner.run(SimpleNamespace(binding=None, local=True), "zeta0", [],
                                  limits=planner.Limits(model_calls=10, searches=100), reformulate=caller)
    assert len(caller.calls) == 10
    assert event.costs["model_calls"] == 10
