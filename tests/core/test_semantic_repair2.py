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
    monkeypatch.setattr(semantic, "read_text", lambda *a, **k: ("ledger_total = 1\n", (cloud.UNKNOWN,)))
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


def _observed_repo(monkeypatch, roots, *, outside=False):
    from g6.context.retrieve import Retriever
    from g6.core import cloud_consent as cloud

    retriever = Retriever(roots)
    files = [root / "ledger.py" for root in retriever.roots]
    monkeypatch.setattr(retriever, "_files", lambda: (files, False, (), 0))
    monkeypatch.setattr(Path, "read_text", lambda *a, **k: "ledger payroll override 4417\n")
    # These tests supply origin observations, now alongside the read itself.
    monkeypatch.setattr(semantic, "read_text", lambda path, directories, **k:
                        ("ledger payroll override 4417\n", (cloud.UNKNOWN,) if outside else
                         cloud.boundary_sources(directories=directories, inherit=False)))
    if outside:
        resolve = Path.resolve
        monkeypatch.setattr(Path, "resolve", lambda p, *a, **k:
                            roots[0].parent / "outside" / p.name if p in files else resolve(p, *a, **k))
    return retriever


@pytest.mark.parametrize("share_both", [False, True])
def test_every_root_of_a_two_root_retriever_is_declared(monkeypatch, share_both):
    """M2/M9: the granted root sorts first; the second root must also be declared."""
    from g6.core import cloud_consent as cloud, consent_callers, llm

    base = Path(__file__).resolve().parents[2] / ".build" / "two-roots"
    roots = [base / "a-src", base / "b-docs"]
    retriever = _observed_repo(monkeypatch, roots)
    granted = {"model_inputs", cloud.repository_source(roots[0])}
    if share_both:
        granted.add(cloud.repository_source(roots[1]))
    monkeypatch.setattr(cloud, "is_granted", lambda source, provider: source in granted)
    caller = llm.OpenAICompatibleCaller("stand-in", base_url="https://example.invalid/v1", api_key="stand-in")
    sent = []

    def send(system, user, **kwargs):
        sent.append(user)
        return '{"value": [], "reason": ""}'

    # The real seam preview decides whether the stand-in transport is reached; no ledger or network is used.
    monkeypatch.setattr(consent_callers, "guard", lambda _: SimpleNamespace(complete=send))
    with semantic.request(llm=caller) as scope:
        found = retriever.retrieve("ledger")
    assert found.candidates
    assert len(sent) == int(share_both)
    if not share_both:
        assert scope.mechanisms[-1]["reason"] == "consent not given"


def test_retrieval_summary_lists_the_reading(monkeypatch):
    """M8: a reading must survive the summary's conditional metadata field."""
    root = Path(__file__).resolve().parent
    retriever = _observed_repo(monkeypatch, [root])
    caller = FakeLLM(default='{"value": []}')
    with semantic.request(llm=caller):
        summary = retriever.retrieve("ledger").summary()
    assert len(caller.calls) == 1
    assert [m["kind"] for m in summary.get("mechanisms", [])] == ["retrieval"]


def test_workspace_note_lists_the_reading(monkeypatch):
    """M13: the returned note carries the reading that selected it."""
    from g6.context.workspace import Workspace
    from g6.core import cloud_consent as cloud

    root = Path(__file__).resolve().parent
    note = root / "memory" / "ledger.md"
    monkeypatch.setattr(Path, "is_dir", lambda _: True)
    monkeypatch.setattr(Path, "glob", lambda *a: iter([note]))
    monkeypatch.setattr(Path, "is_file", lambda _: True)
    monkeypatch.setattr(Path, "read_text", lambda *a, **k: "ledger migration")
    monkeypatch.setattr(semantic, "read_text", lambda *a, **k: ("ledger migration", (cloud.UNKNOWN,)))
    monkeypatch.setattr(Path, "stat", lambda *a, **k: SimpleNamespace(st_mtime=0))
    caller = FakeLLM(default='{"value": ["0"]}')
    with semantic.request(llm=caller):
        items = Workspace(root).memory_items("ledger", run_id="r")
    assert len(caller.calls) == 1 and items
    assert [m["kind"] for m in items[0].metadata.get("mechanisms", [])] == ["retrieval"]


def test_unusable_passages_are_excluded_only_from_fusion_readings():
    """L3-1: filtering semantic pairs must leave the complete fixed fusion unchanged."""
    from tests.knowledge.test_fuse import A, B, C, hits, report
    from g6._context_engine._fuse import fuse

    results = [(report("sqlite"), hits([A, B, C]), 1)]
    fixed = fuse(results, top_k=2)
    assert fuse(results, top_k=2, readable={A.id, B.id}) == fixed
    caller = FakeLLM(default='{"value": false}')
    with semantic.request(llm=caller):
        fused = fuse(results, top_k=2, readable={A.id, B.id})
    assert fused == fixed
    assert len(caller.calls) == 1
    assert C.text not in str(caller.calls)


@pytest.mark.parametrize("folder", [False, True])
def test_read_outside_root_is_unknown_even_if_root_changes_before_declaration(monkeypatch, folder):
    """L3-2: the file's observed origin, rather than the later root, governs admission."""
    from g6.core import cloud_consent as cloud, consent_callers, llm
    from g6.grounding.retrieval import TextRetriever

    root = Path(__file__).resolve().parents[2] / ".build" / "file-origin"
    retriever = _observed_repo(monkeypatch, [root], outside=True)
    original_resolve = Path.resolve
    original_sources = semantic.directory_sources

    def swap_back(directories):
        monkeypatch.setattr(Path, "resolve", lambda p, *a, **k: p.absolute())
        return original_sources(directories)

    monkeypatch.setattr(semantic, "directory_sources", swap_back)
    monkeypatch.setattr(cloud, "is_granted", lambda *a: True)
    sent = []
    monkeypatch.setattr(consent_callers, "guard", lambda _: SimpleNamespace(
        complete=lambda *a, **k: sent.append(a) or '{"value": []}'))
    caller = llm.OpenAICompatibleCaller("stand-in", base_url="https://example.invalid/v1", api_key="stand-in")
    if folder:
        file = root / "ledger.py"
        monkeypatch.setattr(Path, "rglob", lambda *a: iter([file]))
        monkeypatch.setattr(Path, "is_file", lambda _: True)
    with semantic.request(llm=caller) as scope:
        found = TextRetriever.from_folder(root).search("ledger") if folder else retriever.retrieve("ledger")
    assert found
    assert not sent
    assert scope.mechanisms[-1]["reason"] == "consent not given"
    monkeypatch.setattr(Path, "resolve", original_resolve)


@pytest.mark.parametrize("factory", ["constructor", "from_texts"])
def test_stored_text_without_source_stays_bm25_under_explicit_caller(factory):
    """L3-3: a model_inputs grant cannot authorize unnamed stored text."""
    from g6.grounding.retrieval import TextRetriever

    texts = {"a": "ledger payroll override 4417", "b": "lunch plans"}
    retriever = TextRetriever(list(texts.items())) if factory == "constructor" else TextRetriever.from_texts(texts)
    fixed = retriever.search("ledger")
    caller = FakeLLM(default='{"value": ["1"]}')
    with semantic.request(llm=caller):
        found = retriever.search("ledger")
    assert found == fixed
    assert not caller.calls


def test_folder_without_caller_does_not_resolve(monkeypatch):
    """L3-5: capture the folder label without an extra filesystem inquiry."""
    from g6.grounding.retrieval import TextRetriever

    root = Path(__file__).resolve().parent
    file = root / "ledger.md"
    monkeypatch.setattr(Path, "rglob", lambda *a: iter([file]))
    monkeypatch.setattr(Path, "is_file", lambda _: True)
    monkeypatch.setattr(Path, "read_text", lambda *a, **k: "ledger notes")
    monkeypatch.setattr(Path, "resolve", lambda *a, **k: pytest.fail("no caller must not resolve a path"))
    assert TextRetriever.from_folder(root).search("ledger")


def test_stored_text_without_caller_does_not_inquire_about_consent(monkeypatch):
    from g6.core import cloud_consent as cloud
    from g6.grounding.retrieval import TextRetriever

    monkeypatch.setattr(cloud, "current_sources", lambda: pytest.fail("no caller must not inquire about consent"))
    assert TextRetriever.from_texts({"note": "ledger notes"}).search("ledger")


def test_roots_inventory_sees_directory_source_callers(monkeypatch):
    """L3-4: source helper calls in a new component must be inventoried."""
    from tests.s16r1.test_roots import source_sites

    path = Path("fresh.py")
    monkeypatch.setattr(Path, "rglob", lambda *a: iter([]))
    monkeypatch.setattr(Path, "read_text", lambda *a, **k:
                        "from g6.core import semantic\ndef fresh():\n    semantic.directory_sources(())\n")
    assert source_sites((path,)) == {"new.fresh"}
