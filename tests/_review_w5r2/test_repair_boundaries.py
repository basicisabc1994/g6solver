"""Positive review checks for repair 1. All data and model accounting are synthetic.

No real model is called, including with G6_DISABLE_LLM unset. Kept self-contained
for the project's importlib collection mode.
"""
import asyncio
import copy
import hashlib
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core import model_calls
from g6.harness import model_free_probes as probes, outcome_history as history
from g6.harness import patch_review, session_frame as sf, source_quotes, verification_search as vs
from g6.harness.workflow.typed_writer import WriteResult
from g6.mcp import learning_history as surface, review_reply


def make_reply(requirements, failures=(), **kwargs):
    return patch_review._reply(SimpleNamespace(repo="synthetic", base_commit="b" * 40, files=[]), requirements,
        [], [], [], [], [], {}, {}, [], "a" * 64, "", {}, time.monotonic(),
        search=vs.Search(defects=list(failures)), task="Keep behavior", **kwargs)


def requirement(ident, status="passed_on_stated_checks"):
    return {"id": ident, "text": "UNTRUSTED_SPECIFICATION", "checks": [], "kind": "requirement",
            "provenance": "stated", "status": status, "reason": "no stated check"}


def test_private_findings_do_not_leak_and_filtered_calls_keep_correct_indices():
    instance = {"template": "example.v1", "requirement_id": "B", "intent": "preserve",
                "bindings": {"function": "words.edge", "cases": [{"args": [0], "returns": 0}]}}
    failures = [{"check": "uncollected", "requirement": "B", "result": "counterexample",
                 "evidence_class": "check_error", "reproduction": {"text": "UNTRUSTED_ERROR"}},
                {"check": "edge", "requirement": "B", "result": "counterexample", "evidence_class": "defect",
                 "template_instance": instance, "reproduction": {"text": "UNTRUSTED_CHECK_SOURCE"}}]
    original = copy.deepcopy(failures)
    requirements = [requirement("A", "not_established"), requirement("B")]
    result = make_reply(requirements, failures)
    full = result["assessment"]["completion"]["follow_up"]
    assert len(full) == 2 and [call["requirement"] for call in full] == ["A", "B"]
    assert full[1]["check"] == "edge"
    assert full[1]["cheapest_check"]["arguments"]["template_instances"][0]["bindings"] == instance["bindings"]
    assert failures == original

    def keys(value):
        if isinstance(value, dict):
            return set(value).union(*(keys(child) for child in value.values()))
        if isinstance(value, (list, tuple)):
            return set().union(*(keys(child) for child in value))
        return set()

    assert not {"evidence_class", "template_instance"} & keys(result)
    refs = [item for item in review_reply.compact(result, "job", None)["assessment"]["next_actions"]
            if isinstance(item, dict) and "follow_up_index" in item]
    assert len(refs) == 2
    for index, ref in enumerate(refs):
        assert ref["follow_up_index"] == index
        assert ref["requirement"] == full[index]["requirement"]
        assert ref.get("check") == full[index].get("check")
        assert ref["tool"] == full[index]["cheapest_check"]["tool"]
    lines = [line for line in result["assessment"]["report"].splitlines() if "Cheapest next call:" in line]
    assert len(lines) == 2
    assert all(f"assessment.completion.follow_up[{index}]" in line for index, line in enumerate(lines))
    assert "UNTRUSTED_" not in json.dumps(refs) + str(lines)
    again = make_reply(requirements, failures)["assessment"]["completion"]["follow_up"]
    assert again == full


def test_report_has_at_most_three_follow_up_lines():
    result = make_reply([requirement(str(index), "not_established") for index in range(5)])
    assert len(result["assessment"]["completion"]["follow_up"]) == 5
    lines = [line for line in result["assessment"]["report"].splitlines() if "Cheapest next call:" in line]
    assert len(lines) == 3


@pytest.mark.parametrize("source_class,want_class", [("base_test", "base_test"),
                                                   ("import_contract", "base_documentation")])
def test_partial_quotes_use_the_exact_cached_source_bytes(monkeypatch, source_class, want_class):
    raw = b"prefix QUOTE suffix"
    quote = {"path": "words.py", "offset": 7, "length": 5, "source_class": source_class,
             "source_sha256": hashlib.sha256(raw).hexdigest()}
    tree = SimpleNamespace(change=SimpleNamespace(base_commit="b" * 40),
                           _model_free_blobs={("b" * 40, "words.py"): raw})
    derived = probes.Derived(quotes={"probe": [quote]})
    seen = []
    monkeypatch.setattr(source_quotes, "record", lambda *a, **kw: seen.append((a, kw)))
    with sf.use(SimpleNamespace(boundary="synthetic-boundary")):
        probes._record_quotes(tree, derived, "a" * 64)
    assert seen == [(("synthetic-boundary", raw, b"QUOTE", 7, want_class), {"artifact_sha256": "a" * 64})]
    with sf.use(None):
        probes._record_quotes(tree, derived, "a" * 64)
    assert len(seen) == 1


@pytest.mark.parametrize("state", ["absent", "bound", "broken_open", "broken_close"])
def test_product_frame_is_passive_even_for_eleven_model_accounting_notes(monkeypatch, state):
    # These notes exercise instrumentation; no caller or transport exists.
    def work(*args, **kwargs):
        for _ in range(11):
            model_calls.note_model_call()
        return {"ok": True, "assessment": {"outcome": "insufficient_evidence"}}

    monkeypatch.setattr(patch_review, "review_patch", work)
    boundary = SimpleNamespace(task="a" * 64, write=lambda *a, **kw: WriteResult("missing"))
    frame = SimpleNamespace(_events=lambda: [], boundary=boundary)
    if state == "broken_open":
        def broken(*a, **kw):
            raise OSError("synthetic failed observation")
        frame.open_review = broken
    elif state == "broken_close":
        class BrokenClose(sf.Review):
            def __exit__(self, *args):
                super().__exit__(*args)
                raise OSError("synthetic failed close observation")
        frame.open_review = lambda trigger, checkpoint: BrokenClose(boundary, trigger, checkpoint)
    else:
        frame.open_review = lambda trigger, checkpoint: sf.Review(boundary, trigger, checkpoint)
    with sf.use(None), model_calls.counting() as count:
        expected = review_reply.review("synthetic")
        assert count() == 11
    with sf.use(None if state == "absent" else frame), model_calls.counting() as count:
        actual = review_reply.review("synthetic")
        assert count() == 11
    assert json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True)
    assert sf._REVIEW.get() is None


@pytest.mark.parametrize("unsaved", [False, True])
def test_list_reads_the_hold_without_requesting_a_snapshot(monkeypatch, unsaved):
    monkeypatch.delenv("G6_LEARNING", raising=False)
    monkeypatch.delenv("G6_PROTECTED_MONITOR", raising=False)
    monkeypatch.setattr(sf.policy, "enabled", lambda: (True, ""))
    frame = object.__new__(sf.Frame)
    frame.attachments = ()
    frame._baseline = frame._previous = (SimpleNamespace(status="complete"), SimpleNamespace(status="written"))
    frame._state_valid, frame._unsaved, frame._breached, frame._held = True, unsaved, False, False
    frame._reusable_observation, frame._last_observation_at = None, None
    writes = []
    frame.snapshot = lambda moment: writes.append(moment) or SimpleNamespace(snapshot=WriteResult("written"))
    monkeypatch.setattr(sf.protection, "learning_held", lambda *a, **kw: False)
    monkeypatch.setattr(surface.repo_tests, "checked_repo", lambda root: Path("synthetic"))
    monkeypatch.setattr(history, "read", lambda root: history.History("a" * 64))
    monkeypatch.setattr(history, "store_path", lambda repository: Path("outcomes.jsonl"))
    with sf.use(frame):
        result = asyncio.run(surface.g6_learning_history("synthetic", None))
    assert result["learning_held"] is unsaved
    assert writes == []


def test_compact_keeps_the_probe_count():
    result = make_reply([], probe_notes=probes.ProbeNotes([{"reading": 1}, {"reading": 2}], []))
    shown = review_reply.compact(result, "job", None)
    assert shown["assessment"]["completion"]["probe_notes"] == {"count": 2, "held_for_person": True}


def test_tool_declaration_has_only_local_sources_and_exact_argument_kinds():
    from g6.core.consent_declarations import TOOLS, TOOL_ARGUMENTS
    assert TOOLS["g6_learning_history"].classes == ("client_request", "client_repository", "source:completion_history")
    assert TOOL_ARGUMENTS["g6_learning_history"] == {"action": "content", "repo": "pointer"}
