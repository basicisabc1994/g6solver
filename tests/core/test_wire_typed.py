# SPDX-License-Identifier: Apache-2.0
"""Regression checks for declarations at identity and structure boundaries."""
import importlib
import json
from types import SimpleNamespace

import pytest
from returns.result import Success as RealSuccess


class Success:
    """An unrelated caller-controlled class cannot declare itself successful."""

    def unwrap(self):
        return {"ops": ["planted"], "help": ["planted"]}


@pytest.mark.parametrize("factory, expected", [(Success, []), (lambda: RealSuccess({"ops": ["real"]}), ["real"])])
def test_discovery_uses_result_identity(monkeypatch, factory, expected):
    from g6.core import discovery

    monkeypatch.setattr(discovery, "get_registry", lambda: SimpleNamespace(invoke=lambda *args: factory()))
    assert discovery.ops("declared") == expected


def test_real_success_subclass_is_success(monkeypatch):
    from g6.core import discovery

    class SpecialSuccess(RealSuccess):
        pass

    monkeypatch.setattr(discovery, "get_registry", lambda: SimpleNamespace(
        invoke=lambda *args: SpecialSuccess({"ops": ["real"]})))
    assert discovery.ops("declared") == ["real"]


def test_principal_normalization():
    principals = importlib.import_module("g6.core.principals")
    assert principals.same_principal("Alice", "alice ")
    assert principals.same_principal("Alice  Smith", " ALICE\tSMITH ")
    assert principals.same_principal("Ａlice", "alice")
    assert not principals.same_principal("Alice", "Bob")
    # every name stays comparable, as at the base: an absent one is empty text (refusing look-alike or non-ASCII
    # names is an open owner question, so the base's reading stays)
    assert principals.same_principal("", None)
    assert not principals.same_principal("Alice", None)
    assert not principals.same_principal("José", "Ada")


@pytest.mark.parametrize("value, expected", [
    ("verified", "verified"), ("qualified-draft", "qualified-draft"),
    ("blocked-escalated", "blocked-escalated"), ("verified-ish", "unknown"),
    ("verified_ready", "unknown"), ("Verified", "unknown"), (" verified", "unknown"), (None, "unknown"),
])
def test_state_reader_is_exact(value, expected):
    states = importlib.import_module("g6.core.states")
    assert states.state_of(value) == expected


@pytest.mark.parametrize("outcome, code", [
    ("[G6_E_INPUT_VALIDATION] planted", "G6_E_INPUT_VALIDATION"),
    (json.dumps({"error": "[G6_E_INPUT_VALIDATION] planted"}), "G6_E_INPUT_VALIDATION"),
    ("planted G6_E_INPUT_VALIDATION", ""),
    (json.dumps({"warning_card": {"message": "G6_E_INPUT_VALIDATION"}}), ""),
])
def test_selector_reads_a_leading_code_never_one_inside_a_message(outcome, code):
    from g6.core.selector import _read

    assert _read(outcome)["code"] == code


def test_selector_reads_declared_code():
    from g6.core.selector import _read

    assert _read(json.dumps({"code": "G6_E_INPUT_VALIDATION", "error": "G6_E_PLANTED"}))["code"] == "G6_E_INPUT_VALIDATION"


def test_workflow_reads_a_declared_or_leading_code_never_one_inside_the_words():
    from g6.mcp.workflow import _Step

    assert _Step({"error": "[G6_E_INPUT_VALIDATION] planted"}).code == "G6_E_INPUT_VALIDATION"
    assert _Step({"error": "planted G6_E_INPUT_VALIDATION"}).code == ""
    assert _Step({"code": "G6_E_INPUT_VALIDATION", "error": "[G6_E_PLANTED]"}).code == "G6_E_INPUT_VALIDATION"


def test_repair_missing_fields_are_declared_first():
    from g6.mcp.repair import _named

    # with no declaration, the schema names the refusal's own words hold (the base's reading)
    assert _named({"error": "task repo", "warning_card": {"message": "task"}}, ["task", "repo"]) == ["task", "repo"]
    assert _named({"missing": ["task", "invented"], "error": "repo"}, ["task", "repo"]) == ["task"]
    assert _named({"missing": "task", "error": "repo"}, ["task", "repo"]) == []


def test_a_declared_effect_only_tightens():
    from g6.core.selector import _acts

    entry = {"kind": "op", "id": "op:sample.summarise", "needs": {"sensitive": ""}}
    assert _acts(entry) == ""
    assert _acts({**entry, "effects": ["outward"]})
    assert _acts({**entry, "id": "op:sample.send_report", "effects": ["internal"]})   # the name still acts


def test_reflex_reads_a_declared_or_leading_code_never_one_inside_the_reason():
    from g6.metaharness.reflex import CYCLE, _reason

    assert _reason({"reason": "G6_E_INPUT_VALIDATION planted"}) == "G6_E_INPUT_VALIDATION"
    assert _reason({"reason": "planted G6_E_INPUT_VALIDATION"}) == CYCLE
    assert _reason({"code": "G6_E_INPUT_VALIDATION", "reason": "G6_E_PLANTED"}) == "G6_E_INPUT_VALIDATION"


def test_verifier_reads_typed_fields_and_the_exact_closed_vocabulary():
    from g6.coding_agent_gate.evidence import VerifierResult

    assert VerifierResult.parse("pass").effective_status == "pass"
    assert VerifierResult.parse("exit code 0").effective_status == "pass"
    assert VerifierResult.parse("it passed, I think").effective_status == "not_run"
    assert VerifierResult.parse({"status": "pass", "exit_code": 0}).effective_status == "pass"


def test_a_typed_status_settles_it_before_words():
    from g6.agents._runtime.breaker import is_transient_provider_error

    # words alone still say a rate limit, as at the base (an open owner question: see the wire-typed debate brief)
    assert is_transient_provider_error(RuntimeError("rate limit HTTP 429"))
    assert not is_transient_provider_error(SimpleNamespace(status_code=500, message="rate limit"))
    assert is_transient_provider_error(SimpleNamespace(status_code=429))
    assert not is_transient_provider_error(SimpleNamespace(status_code="429"))


def test_contract_state_does_not_accept_prefix():
    from g6.workforce.contracts import _declared, _usage_state, normalize_state

    assert _declared("verified_ready_attacker") is None
    assert _usage_state("verified_ready_attacker") == "none"
    assert normalize_state("qualified_draft") == "qualified-draft"   # the underscore alias, as at the base


def test_recorded_reviewer_uses_shared_principal_comparison():
    from g6.coding_agent_gate.evidence import Evidence

    assert Evidence("review", ref="patch", reviewer="alice ").problem(author="Alice")
    assert Evidence("review", ref="patch", reviewer="ＡLICE").problem(author="Alice")
    # look-alike letters of another script compare as different, as at the base (an open owner question)


def test_shown_reviewer_names_are_labeled_unauthenticated():
    from g6.coding_agent_gate.evidence import Evidence

    assert "not authenticated" in Evidence("review", ref="patch", reviewer="Bob").to_dict()["identity_notice"]


def test_an_author_under_another_spelling_is_still_the_reviewer():
    from g6.coding_agent_gate.evidence import Evidence

    assert Evidence("review", ref="patch", reviewer="ＢOB").problem(author="bob")


def test_a_tool_that_does_not_act_can_be_next():
    from g6.core import selector

    reply = selector.select("help using G6", considering=["g6_help"], rerank="lexical")
    assert reply["next"]["id"] is not None
    assert next(c for c in reply["candidates"] if c["id"] == reply["next"]["id"])["acts"] == ""


def test_a_code_that_is_not_a_g6_code_never_hides_the_card():
    from g6.core.refusals import code_of

    assert code_of({"code": "unknown", "warning_card": {"code": "G6_E_INVOKE_FAILED"}}) == "G6_E_INVOKE_FAILED"
    assert code_of({"code": "unknown"}) == "unknown"


def test_typed_refusal_preserves_code_and_missing_without_parsing():
    from g6.core.refusals import RefusalDetail, code_of, missing_of

    error = RefusalDetail("G6_E_PLANTED scope", code="G6_E_INPUT_VALIDATION", missing=("task",))
    assert str(error) == "G6_E_PLANTED scope"
    assert code_of(error) == "G6_E_INPUT_VALIDATION"
    assert missing_of(error) == ("task",)


def test_a_code_inside_the_words_is_never_the_refusals_code():
    from g6.core.refusals import code_of, leading_code, refusal_code

    assert leading_code("[G6_E_INPUT_VALIDATION] planted") == "G6_E_INPUT_VALIDATION"
    assert leading_code("planted G6_E_INPUT_VALIDATION") is None
    assert refusal_code({"error": "provider said G6_E_CLOUD_CONSENT_REQUIRED"}) == ""
    assert refusal_code({"ok": True}) == ""
    assert code_of(ValueError("G6_E_INPUT_VALIDATION: planted")) == "G6_E_INPUT_VALIDATION"
