# SPDX-License-Identifier: Apache-2.0
"""Release seams exercised with injected state; no scratch repository or model."""
import inspect
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from g6.core import semantic, risk_signals
from g6.core.llm import FakeLLM, LLMError


def test_selector_does_not_resolve_host_configuration(monkeypatch):
    from g6.core.selector import select
    seen = []
    monkeypatch.setattr(semantic, "resolve_caller", lambda: seen.append(True) or None)
    first = select("check the summary claims", phase="verify")
    monkeypatch.setattr(semantic, "resolve_caller", lambda: (_ for _ in ()).throw(LLMError("unavailable")))
    assert select("check the summary claims", phase="verify") == first
    assert seen == [], "discovery cannot observe configured models"


def test_replacing_public_risk_vocabulary_changes_the_floor(monkeypatch):
    monkeypatch.setattr(risk_signals, "TIER_TERMS", (("R0", ("send",), "test floor"),))
    with semantic.request(llm=None):
        assert risk_signals.signals("send") == (("R0", "send"),)
        assert risk_signals.classify("send") == ("R0", ["test floor"])


def test_planner_send_still_passes_the_consent_inventory():
    from tests.core.test_consent_inventory import knowledge_model_calls
    rows = knowledge_model_calls()
    assert ("_planner.py:run", True, True) in rows
    assert all(guarded and inside for _, guarded, inside in rows)


def test_safety_suggestion_words_do_not_replace_a_removed_risk_signal(monkeypatch):
    monkeypatch.setattr(risk_signals, "TIER_TERMS", tuple(
        (tier, tuple(term for term in terms if term != "send"), why)
        for tier, terms, why in risk_signals.TIER_TERMS))
    with semantic.request(llm=None):
        assert risk_signals.signals("Send the marketing email to the list") == ()


def test_explicit_offline_debate_judge_works_with_models_disabled(monkeypatch):
    from g6.debate import AgentRole, DebateAgent, judge_agreement, run_debate
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    transcript = run_debate("Continue?", [DebateAgent("A", AgentRole.PROPOSER), DebateAgent("B", AgentRole.CRITIC)],
                            1, FakeLLM(default="Continue with the plan."))
    judge = FakeLLM(default=json.dumps({"agreement_level": "strong", "dominant_position": "continue",
                                       "dissenting_views": [], "rationale": "Both agree."}))
    assert judge_agreement(transcript, judge).judge == "applied"
    assert len(judge.calls) == 1


def test_mcp_import_defers_pydantic_until_owned_startup():
    from tests.core.test_process_warnings import STARTUP
    result = subprocess.run([sys.executable, "-X", "utf8", "-c", STARTUP, "mcp-core"], input="",
                            capture_output=True, text=True, timeout=60,
                            env={**os.environ, "FASTMCP_ENV_FILE": os.devnull, "FASTMCP_CHECK_FOR_UPDATES": "off"})
    assert result.returncode == 0, result.stderr
    assert "DEPENDENCY_PRIVATE" not in result.stdout + result.stderr
    assert "G6_DEPRECATION" in result.stderr and "DEPENDENCY_RUNTIME" in result.stderr


@pytest.mark.parametrize("refused", [False, True])
def test_planner_preserves_typed_projection_and_refusal(monkeypatch, refused):
    from g6._context_engine import _planner as planner, _dispatch
    from g6._context_engine._envelope import SearchResponse
    from g6._context_engine._relations import Limits
    from g6.core import cloud_consent
    store = SimpleNamespace(published=lambda: SimpleNamespace(number=1), registrations=lambda: [],
                            use=lambda *a, **k: (None, []))
    monkeypatch.setattr(planner, "ProjectStore", lambda _: store)
    monkeypatch.setattr(planner.engine, "scope_of", lambda *a: ([], None))
    monkeypatch.setattr(_dispatch, "routes_for", lambda *a, **k: [(SimpleNamespace(name="exact"), "")])
    monkeypatch.setattr(planner, "_record", lambda *a: None)
    monkeypatch.setattr(planner, "tokens_of", lambda _: 1)
    monkeypatch.setattr(planner, "PassageItem", lambda **k: None)
    monkeypatch.setattr(planner, "_counted", lambda _: 0)
    seen = []

    def search(acc, request, **kwargs):
        seen.append(request)
        item = {"passage_id": str(len(seen)), "view": {"text": "a passage"}, "source": "s"}
        return SearchResponse(request=request, generation=1, payload={"items": [item]}), (cloud_consent.Source.text("test", "passage", "a passage"),)

    monkeypatch.setattr(planner.engine, "search", search)
    fake = FakeLLM(default='{"query":"lichen","routes":["exact","outside"],"top_k":999,"limits":{"searches":99}}')
    if refused:
        class Refused:
            def complete(self, *a, **k):
                raise LLMError(cloud_consent.REQUIRED)
        monkeypatch.setattr(planner, "guard", lambda _: Refused(), raising=False)
    with semantic.request(llm=None):
        _, event, _ = planner.run(SimpleNamespace(binding=None, local=True), "quokka", ["missing zeppelins"],
                                  limits=Limits(model_calls=1), reformulate=fake)
    if refused:
        assert event.stop_reason == "refused" and event.costs["model_calls"] == 0
        assert event.needs[0].state == "unknown" and fake.calls == []
    else:
        assert [r.query for r in seen] == ["quokka", "lichen"]
        assert all(r.routes == ("exact",) and r.top_k == 8 for r in seen)
        assert event.costs["model_calls"] == 1 and event.stop_reason == "budget"
    source = inspect.getsource(planner.run)
    assert "scope_of" in source.split("engine.search")[0] and "at=clock()" in source
