"""Components whose shipped skill (what ``g6_help``/``g6_describe`` and the skill files tell an agent) says they call no
model, called the way an agent or a library user calls them while the person has a model configured.

Each case first reads the claim from the tree under test; a tree that no longer makes the claim skips the case (it
would show nothing). Then it calls the component with nothing injected and reads whether the configured model (a
recording FakeLLM, ``lc1_support.configured``) was asked.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from lc1_support import configured, kinds


def _claim(relative: str, words: str) -> None:
    import g6

    text = " ".join((Path(g6.__file__).parent / relative).read_text(encoding="utf-8").split())
    if words not in text:
        pytest.skip(f"{relative} no longer says {words!r}: nothing to hold the component to")


RAISE = {"risk": {"value": "R3", "reason": "it may touch production"},
         "shortcuts": {"value": [], "reason": ""},
         "overclaim": {"value": True, "reason": "sounds finished"},
         "feasibility": {"value": "blocked_missing_access", "reason": "may need access"},
         "plan_findings": {"value": [], "reason": ""},
         "failure_modes": {"value": [], "reason": ""},
         "level": {"value": "high", "reason": "sounds bold"},
         "jurisdiction": {"value": "none", "reason": "an Act, not a place"},
         "compression": {"value": [], "reason": ""}}


def test_the_coding_agent_gate_over_g6_invoke(monkeypatch):
    """SKILL.md: "returns a verdict with coded findings, and calls no model"; the block: "Deterministic, no model"."""
    _claim("coding_agent_gate/skill/SKILL.md", "and calls no model")
    _claim("coding_agent_gate/coding_agent_gate_block.py", "Deterministic, no model.")
    from g6.mcp import invoke_reply

    fake = configured(monkeypatch, RAISE)
    reply = invoke_reply("coding_agent_gate", "preflight",
                         json.dumps({"task": "rename a local variable in utils.py"}))
    assert (reply.get("result") or {}).get("verdict"), reply          # the op ran and answered
    assert kinds(fake) == [], f"g6_invoke coding_agent_gate.preflight asked the configured model: {kinds(fake)}"


def test_the_coding_agent_gate_verdict_is_its_fixed_rules(monkeypatch):
    """SKILL.md: "Evaluators the model cannot influence: its rules are fixed code with no model call"."""
    _claim("coding_agent_gate/skill/SKILL.md", "its rules are fixed code with no model call")
    from g6.coding_agent_gate.gate import preflight

    configured(monkeypatch, {})                       # a model that says nothing usable: the floor stands
    plain = preflight("rename a local variable in utils.py")
    configured(monkeypatch, RAISE)
    swayed = preflight("rename a local variable in utils.py")
    assert (swayed.verdict, swayed.risk_tier) == (plain.verdict, plain.risk_tier)


def test_the_model_free_patch_review_runs_its_gate_stage_without_a_model(monkeypatch):
    """``completion_loop``: "The Stop hook checks each Python change by default with the model-free patch review";
    ``patch_review``'s reply reports ``"model_calls": 0`` for a review with no proposer ("and no model call"). The
    review's gate stage (``patch_review._gate``, what ``g6_review_patch`` and the Stop hook's default review run) now
    sends the task and the claim to the configured model."""
    _claim("harness/completion_loop.py", "by default with the model-free patch review")
    from g6.harness import patch_review

    fake = configured(monkeypatch, RAISE)
    gate = patch_review._gate("fix the rounding in totals", "the totals now round half up", [], "a" * 64, "")
    assert gate.get("verdict"), gate
    assert kinds(fake) == [], f"the model-free review's gate stage asked the configured model: {kinds(fake)}"


def test_the_reliability_pipeline_rules(monkeypatch):
    """SKILL.md: "Its rules are deterministic and call no model; an assessor you inject may only tighten them"."""
    _claim("reliability_pipeline/skill/SKILL.md", "Its rules are deterministic and call no model")
    from g6.intent_engine.schema import IntentContract
    from g6.reliability_pipeline.feasibility import deterministic_assess
    from g6.reliability_pipeline.plan import Plan, critique

    fake = configured(monkeypatch, RAISE)
    report = deterministic_assess(IntentContract(goal="Add a timeout setting to the HTTP client",
                                                 success_criteria=["a request past the timeout raises"]))
    critique(Plan(goal="Add a timeout setting to the HTTP client", steps=["add the field", "wire it"]))
    assert kinds(fake) == [], f"the rule report asked the configured model: {kinds(fake)}"
    assert report.classification == "clear"


def test_the_intent_elicitor(monkeypatch):
    """SKILL.md: "a field-completeness checklist, not an understanding of the request, and calls no model"."""
    _claim("intent_engine/skill/SKILL.md", "and calls no model")
    from g6.intent_engine.elicitor import IntentElicitor

    fake = configured(monkeypatch, RAISE)
    contract = IntentElicitor().elicit("task", answers={"risk_tolerance": "Low risk is fine"}).contract
    assert kinds(fake) == [], f"the elicitor asked the configured model: {kinds(fake)}"
    assert contract.risk_tolerance == "low"


def test_the_legal_corpus_refusal(monkeypatch):
    """SKILL.md: "no model is called, and a document's words change no refusal". The query names Victoria, which the
    corpus lacks: the search is refused as not covered. A model that answers "none" lifts that refusal."""
    _claim("sources/australian_legal_corpus/skill/SKILL.md", "no model is called")
    from g6.sources.australian_legal_corpus.corpus import NOT_COVERED, uncovered_named

    fake = configured(monkeypatch, RAISE)
    named = uncovered_named("Victorian limitation periods for contract claims")
    assert kinds(fake) == [], f"the corpus asked the configured model: {kinds(fake)}"
    assert named == NOT_COVERED["victoria"]


def test_context_compression(monkeypatch):
    """SKILL.md: "It calls no model unless your re-ranker does"."""
    _claim("context/skill/SKILL.md", "It calls no model unless your re-ranker does")
    from g6.context.compress import compress
    from g6.context.packet import ContextItem

    fake = configured(monkeypatch, RAISE)
    item = ContextItem(key="note", section="memory",
                       value="The ledger closes on Friday. Payroll runs on Monday. The vault code changes monthly.")
    compress(item, 8)
    assert kinds(fake) == [], f"compress asked the configured model: {kinds(fake)}"
