# SPDX-License-Identifier: Apache-2.0
"""Repair 1: explicit readers, fixed protocols and operation-local observations."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core import semantic
from g6.core.llm import FakeLLM, TimingLLMCaller


def _cloud_recipient(monkeypatch):
    from g6.core import consent_callers
    def destination(_):
        return SimpleNamespace(local=False, provider="test:cloud")
    monkeypatch.setattr(consent_callers, "destination", destination)
    # The original lane imported this helper by value; exercise the same recipient there too.
    if hasattr(semantic, "destination"):
        monkeypatch.setattr(semantic, "destination", destination)


def test_s1_implicit_scope_never_resolves_or_records_a_reading(monkeypatch):
    def unexpected():
        pytest.fail("implicit scope resolved a model")

    monkeypatch.setattr("g6.core.llm.provider_from_env", unexpected)
    with semantic.request() as scope:
        result = semantic.decide("effort", "a task", "simple")
    assert result.value == "simple"
    assert scope.mechanisms == []


def test_s2_repository_candidates_declare_their_source(monkeypatch):
    from g6.context.retrieve import Retriever
    from g6.core import cloud_consent as cloud

    root = Path(__file__).parent
    retriever = Retriever(root)
    monkeypatch.setattr(retriever, "_files", lambda: ([Path(__file__)], False, (), 0))
    seen = []

    def observe(kind, text, floor, candidates=()):
        seen.extend(s.source_id for s in cloud.prompt_sources())
        return SimpleNamespace(value=floor, by="floor")

    monkeypatch.setattr(semantic, "decide", observe)
    with semantic.request(llm=FakeLLM()):
        retriever.retrieve("semantic")
    assert cloud.repository_source(root) in seen


def test_s2_folder_retriever_keeps_its_repository_origin(monkeypatch):
    from g6.grounding.retrieval import TextRetriever
    from g6.core import cloud_consent as cloud

    root = Path(__file__).parent
    with semantic.request(llm=FakeLLM()):
        retriever = TextRetriever.from_folder(root, patterns=(Path(__file__).name,))
    seen = []

    def observe(kind, text, floor, candidates=()):
        seen.extend(s.source_id for s in cloud.prompt_sources())
        return SimpleNamespace(value=floor, by="floor")

    monkeypatch.setattr(semantic, "decide", observe)
    with semantic.request(llm=FakeLLM()):
        retriever.search("semantic")
    assert cloud.repository_source(root) in seen


def test_s2_folder_text_needs_its_own_grant(monkeypatch):
    from g6.grounding.retrieval import TextRetriever
    from g6.core import cloud_consent as cloud

    root, file = Path(__file__).parent, Path(__file__)
    planted = "ledger event 8842 belongs to Example Pty"
    # Supply a verified read observation at the new handle-bound seam.
    monkeypatch.setattr(semantic, "read_text", lambda path, roots, **kwargs:
                        (planted, (cloud.Source.text(cloud.repository_source(root), file.name, planted),)))
    with semantic.request(llm=FakeLLM()):
        retriever = TextRetriever.from_folder(root, patterns=(file.name,))
    caller = FakeLLM(default='{"value":["0"]}')
    seen = []
    _cloud_recipient(monkeypatch)

    def granted(source, recipient):
        seen.append(source)
        return source == "model_inputs"

    monkeypatch.setattr(cloud, "is_granted", granted)
    with semantic.request(llm=caller) as scope:
        result = retriever.search("ledger")
    assert [p.text for p in result] == [planted]
    assert cloud.repository_source(root) in seen
    assert not caller.calls
    assert "consent" in scope.mechanisms[-1]["reason"]


def test_s2_support_readings_declare_the_retrieved_sources(monkeypatch):
    from g6._context_engine import _support as support
    from g6.core import cloud_consent as cloud

    class Item(SimpleNamespace):
        def model_copy(self, *, update):
            return Item(**{**vars(self), **update})

    refs = (cloud.Source.text("knowledge:test", "left", "ledger first"),
            cloud.Source.text("knowledge:test", "right", "ledger second"))
    items = [{"passage_id": name, "source": "test", "path": "ledger.md", "view": {"text": text},
              "contributions": [{}], "checked": {"reread_sha256": "a" * 64}}
             for name, text in (("left", "ledger first"), ("right", "ledger second"))]
    monkeypatch.setattr(support.engine, "search", lambda *args, **kwargs:
                        (SimpleNamespace(payload={"items": items}), refs))
    monkeypatch.setattr(support, "ProjectStore", lambda _: SimpleNamespace(use=lambda *args, **kwargs: (None, [])))
    monkeypatch.setattr(support, "_live_grants", lambda *args: [])
    monkeypatch.setattr(support, "scenario_sha256", lambda _: "b" * 64)
    monkeypatch.setattr(support, "Support", Item)
    monkeypatch.setattr(support, "View", SimpleNamespace)
    monkeypatch.setattr(support, "Checked", SimpleNamespace)
    seen = []

    def observe(*args):
        seen.extend(s.source_id for s in cloud.prompt_sources())
        return False

    monkeypatch.setattr(support, "conflict_signal", observe)
    result = support.support_for(SimpleNamespace(binding=SimpleNamespace(project="test")), {})
    assert len(result) == 2
    assert "knowledge:test" in seen


def test_s3_text_and_candidate_descriptions_are_masked_at_the_seam():
    secret = "sk-" + "a" * 24
    caller = FakeLLM(default='{"value":"simple"}')
    with semantic.request(llm=caller):
        semantic.decide("effort", secret, "simple", [semantic.Candidate("simple", secret)])
    assert secret not in caller.calls[0][1]
    assert json.loads(caller.calls[0][1])["text"] == "[REDACTED]"


@pytest.mark.parametrize("payload", [['password = "synthetic-ladder-cream-913"'],
                                  {"fields": 'api_key = "synthetic-ladder-cream-913"'}])
def test_s3_serialized_source_text_is_masked_before_send(payload):
    caller = FakeLLM(default='{"value":"simple"}')
    with semantic.request(llm=caller):
        semantic.decide("effort", json.dumps(payload), "simple")
    assert "synthetic-ladder-cream-913" not in caller.calls[0][1]


def test_s4_stop_question_and_reviewer_verdict_are_fixed():
    from g6.harness.completion_loop import asks, critic_report

    caller = FakeLLM(default='{"value":false}')
    with semantic.request(llm=caller):
        assert asks("Which file?")
        assert not asks("I have finished.")
        assert critic_report("RULE: totals add up\nNo verdict was provided")["verdict"] == "unreadable"
    assert caller.calls == []


@pytest.mark.parametrize("budget", [0, 1])
def test_s5_plan_budget_also_bounds_and_counts_fusion(monkeypatch, budget):
    from g6._context_engine import _planner as planner
    from g6._context_engine._relations import Limits

    class Store:
        def __init__(self, binding):
            pass

        def published(self):
            return None

        def registrations(self):
            return []

    monkeypatch.setattr(planner, "ProjectStore", Store)
    monkeypatch.setattr(planner, "_record", lambda *args: None)
    monkeypatch.setattr("g6._context_engine._dispatch.routes_for", lambda *args, **kwargs:
                        [(SimpleNamespace(name="exact"), "")])
    monkeypatch.setattr(planner.engine, "search", lambda *args, **kwargs:
                        (semantic.decide("conflict", "passage pair", False) and
                         planner.SearchResponse(request=planner.SearchRequest(query="ledger"), generation=None), ()))
    caller = FakeLLM(default='{"value":true}')
    access = SimpleNamespace(binding=None, local=True)
    with semantic.request(llm=caller):
        _, event, _ = planner.run(access, "ledger", [], limits=Limits(model_calls=budget))
    assert len(caller.calls) == budget
    assert event.costs["model_calls"] == budget


def test_s4_reviewer_receives_exactly_the_shipped_prompt(monkeypatch):
    from g6.harness import completion_loop as loop

    monkeypatch.setattr(loop, "_shown", lambda *args: loop.Shown("PATCH", "PATCH", False))
    monkeypatch.setattr(loop, "_pack", lambda *args: "PATCH")
    monkeypatch.setattr(loop, "_masked_pack", lambda *args: ("PATCH", False))
    reviewer = FakeLLM(default="VERDICT: none")
    loop.run_critic(SimpleNamespace(repo=Path(__file__).parent, sources=("code.py",)), "the task", reviewer,
                    loop.harness().critic, Path(".build/unused-review"), patch="PATCH", system_sources=())
    assert reviewer.calls[0][0] == loop.harness().critic


def test_s2_preview_and_send_name_every_declared_source(monkeypatch):
    from g6.core import cloud_consent as cloud, consent_callers

    caller = FakeLLM(default='{"value":"complex"}')
    refs = tuple(cloud.Source.text(name, "item", "text") for name in ("repository:test", "knowledge:test"))
    granted = {"model_inputs", "repository:test"}
    seen = []
    _cloud_recipient(monkeypatch)
    monkeypatch.setattr(cloud, "is_granted", lambda source, recipient: source in granted)

    class Guarded:
        def complete(self, *args, **kwargs):
            seen.extend(s.source_id for s in cloud.current_sources())
            return caller.complete(*args, **kwargs)

    monkeypatch.setattr(consent_callers, "guard", lambda _: Guarded())
    if hasattr(semantic, "guard"):
        monkeypatch.setattr(semantic, "guard", lambda _: Guarded())
    with cloud.request_sources(refs), semantic.request(llm=caller):
        refused = semantic.decide("effort", "a task", "simple")
        assert refused.by == "floor" and "consent" in refused.reason
        assert not seen
        granted.add("knowledge:test")
        assert semantic.decide("effort", "a task", "simple").value == "complex"
    assert set(seen) == granted


def test_s2_undecodable_consent_state_keeps_the_fixed_result(monkeypatch):
    from g6.core import cloud_consent as cloud

    def broken(*args):
        raise RecursionError("synthetic consent state")

    _cloud_recipient(monkeypatch)
    monkeypatch.setattr(cloud, "is_granted", broken)
    caller = FakeLLM(default='{"value":"complex"}')
    with semantic.request(llm=caller):
        reading = semantic.decide("effort", "a task", "simple")
    assert reading.value == "simple" and reading.reason == "consent state unavailable"
    assert not caller.calls


def test_s6_select_reports_only_ran_stages_and_no_host_fact():
    from g6.core.selector import select

    result = select("is it safe to delete the production database")
    wire = json.dumps(result)
    assert "no model configured" not in wire
    assert "model disabled" not in wire
    assert not {"semantic", "semantic_risk"} & set(result["evidence"][0]["stages_run"])
    assert not any(m.get("kind") in {"risk", "safety_checks"} for m in result["mechanisms"])


def test_s6_cached_selection_still_reports_its_applied_readings():
    from g6.core.selector import select

    def answer(system, user):
        return '{"value":"R3"}' if json.loads(user)["kind"] == "risk" else '{"value":["action_safety"]}'

    caller = FakeLLM(answer)
    with semantic.request(llm=caller):
        select("Nuke the tenant's universe")
        result = select("Nuke the tenant's universe")
    readings = [m for m in result["mechanisms"] if m.get("kind") in {"risk", "safety_checks"}]
    assert len(caller.calls) == 2
    assert {m["kind"] for m in readings} == {"risk", "safety_checks"}
    assert not any(m["ran"] for m in readings)
    assert "semantic" not in result["evidence"][0]["stages_run"]


@pytest.mark.parametrize("answer,expected", [("Low risk is fine", "low"), ("anything but high risk", "unknown")])
def test_s7_a_persons_named_levels_are_not_replaced(answer, expected):
    from g6.intent_engine.elicitor import IntentElicitor

    with semantic.request(llm=FakeLLM(default='{"value":"high"}')):
        session = IntentElicitor().elicit("draft a plan", answers={"risk_tolerance": answer})
    assert session.contract.risk_tolerance == expected
    if expected == "unknown":
        assert any(answer in a.statement for a in session.contract.assumptions)


def test_s7_repeating_the_prior_level_is_a_parsed_answer():
    from g6.intent_engine.elicitor import IntentElicitor
    from g6.intent_engine.schema import IntentContract

    result = IntentElicitor().elicit("draft a plan", prior=IntentContract(goal="draft a plan", risk_tolerance="medium"),
                                    answers={"risk_tolerance": "medium, I guess"})
    assert result.contract.assumptions == []


def _debate():
    from g6.debate import Exchange, Transcript

    return Transcript("Adopt the plan?", exchanges=tuple(
        Exchange(name, "proposer", 1, "The migration plan reduces downtime and cost.") for name in ("Ada", "Bo")))


def test_s8_malformed_judge_leaves_floor_standing():
    from g6.debate import judge_agreement

    caller = FakeLLM(default=json.dumps({"agreement_level": "strong", "dominant_position": "Adopt the plan",
                                        "dissenting_views": [], "rationale": " "}))
    result = judge_agreement(_debate(), caller)
    assert result.judge == "degraded"
    assert result.level == result.floor.level


def test_s8_judge_reads_release_json_and_forwards_tokens(monkeypatch):
    from g6.debate import judge_agreement

    seen = []
    caller = FakeLLM(default='Here is the reply: {"agreement_level":"strong","dominant_position":"Adopt",'
                             '"dissenting_views":[],"rationale":"Both agree"}')
    complete = FakeLLM.complete

    def record(self, system, user, *, max_tokens):
        seen.append(max_tokens)
        return complete(self, system, user, max_tokens=max_tokens)

    monkeypatch.setattr(FakeLLM, "complete", record)
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    result = judge_agreement(_debate(), TimingLLMCaller(caller, lambda *args: None), max_tokens=300)
    assert result.judge == "applied", result.error
    assert seen == [300]


def test_s8_legacy_judge_fields_follow_the_release_reader():
    from g6.debate import judge_agreement

    rationale = "The agents agree on the migration. " * 40
    caller = FakeLLM(default=json.dumps({"agreement_level": " STRONG ", "dominant_position": 7,
                                        "dissenting_views": "one other stance", "rationale": rationale,
                                        "unused": "ignored", "completion_state": "verified"}))
    result = judge_agreement(_debate(), caller)
    assert result.judge == "applied" and result.level == "strong"
    assert result.dominant == "7" and result.dissent == ("one other stance",)
    assert result.rationale == rationale.strip()
    assert result.completion_state == "qualified-draft"


def test_s9_empty_selection_keeps_and_reports_fixed_result():
    caller = FakeLLM(default='{"value":[]}')
    with semantic.request(llm=caller) as scope:
        result = semantic.decide("exemplars", "ledger", ["0"], ("0",))
    assert result.value == ["0"]
    assert result.disagreement
    assert "empty" in scope.mechanisms[0]["reason"]


def test_s10_fixed_risk_vocabulary_and_gate_match_release():
    from g6.core.risk_signals import TIER_TERMS, classify
    from g6.coding_agent_gate.gate import preflight

    assert "password" not in {term for _, terms, _ in TIER_TERMS for term in terms}
    assert classify("fix the password strength meter colours")[0] == "R1"
    assert classify("wipe the whiteboard notes into a summary")[0] == "R0"
    assert preflight("summarise the hiring plan").risk_tier == "medium"


def test_s11_each_report_observes_only_its_own_readings():
    from g6.coding_agent_gate.gate import preflight

    with semantic.request(llm=FakeLLM(default='{"value":"R1"}')):
        first = preflight("update documentation")
        second = preflight("rename a local variable")
    assert first.mechanisms
    assert len(second.mechanisms) == len(first.mechanisms)


def test_s7_two_named_levels_keep_the_words_and_ask_no_model():
    from g6.intent_engine.elicitor import IntentElicitor

    caller = FakeLLM(default='{"value":"high"}')
    with semantic.request(llm=caller):
        session = IntentElicitor().elicit("draft a plan", answers={"risk_tolerance": "low to medium"})
    assert session.contract.risk_tolerance == "unknown"
    assert any("low to medium" in a.statement for a in session.contract.assumptions)
    assert caller.calls == []


def test_s7_an_unparsed_answer_may_be_read_control():
    from g6.intent_engine.elicitor import IntentElicitor

    caller = FakeLLM(default='{"value":"high"}')
    with semantic.request(llm=caller):
        session = IntentElicitor().elicit("draft a plan", answers={"risk_tolerance": "whatever the auditors accept"})
    assert len(caller.calls) == 1 and session.contract.risk_tolerance == "high"


def test_s9_exemplar_bank_lists_the_reading_that_kept_its_fixed_result():
    from g6.metaharness.exemplars import Bank

    bank = Bank([SimpleNamespace(input=f"refund the ledger entry {word}", expected="finance")
                 for word in ("alpha", "beta", "gamma")])
    with semantic.request(llm=FakeLLM(default='{"value":[]}')):
        found = bank.nearest("refund the ledger entry 9", 1)
    assert found, "the fixed rule found no example: the test shows nothing"
    assert any(m["kind"] == "exemplars" and "empty" in m["reason"] for m in bank.mechanisms), bank.mechanisms
