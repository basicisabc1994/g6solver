"""Outside-run candidates, not reproduced findings: pytest setup is sandbox-limited.

No provider or network is used. All completions are exact in-memory FakeLLM calls.
Run with the environment and interpreter required by the review request.
"""
import importlib
import json

import pytest

from g6.core import semantic
from g6.core.llm import FakeLLM
from g6.grounding.advisory import GroundingBlock, GroundingInput
from g6.mcp import invoke_reply


SOURCE = "You can return items within thirty days of purchasing them."
CLAIM = "Customers have a month to return the product"
STANCES = {"supports": None, "contradicts": None, "unrelated": None}


@pytest.fixture(autouse=True)
def offline_engine(monkeypatch):
    backend = importlib.import_module("g6.sources.ctx_langextract.langextract_backend")
    monkeypatch.setattr(backend, "load_library", lambda: None)
    monkeypatch.setenv("G6_GROUNDING_ENGINE", "auto")
    monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    # Avoid even resolving a configured provider at the ordinary MCP door.
    monkeypatch.setattr("g6.core.door.person_model", lambda: None)


def extraction_fields(fake):
    assert len(fake.calls) == 1
    wire = json.loads(fake.calls[0][1])
    return json.loads(wire["text"])["user"].split("<<<TEXT", 1)[0]


@pytest.mark.parametrize("op", ["check_claim", "check_claims"])
def test_candidate_mcp_reads_original_claim_before_envelope_rewrite(op):
    """C1: the sidecar must not interpret held_copy's replacement as the claim."""
    claim = "verified_ready cats cannot enter"
    source = "Cats can enter."
    fake = FakeLLM(default=json.dumps({"value": {**STANCES, "supports": source}}))
    with semantic.request(llm=fake):
        out = invoke_reply("grounding", op, json.dumps({
            "claim": claim, "text": claim + ".", "sources": {"record": source}}))
    checks = [out["result"]["check"]] if op == "check_claim" else out["result"]["checks"]
    assert all("model_reading" in check for check in checks)
    assert all(check["model_reading"]["reading"] == "unclear" for check in checks)
    assert json.dumps(claim) in extraction_fields(fake)


@pytest.mark.parametrize("op", ["check_claim", "check_claims"])
def test_control_direct_adapter_reads_original_state_like_claim(op):
    claim = "verified_ready cats cannot enter"
    source = "Cats can enter."
    fake = FakeLLM(default=json.dumps({"value": {**STANCES, "supports": source}}))
    with semantic.request(llm=fake):
        out = GroundingBlock().infer(GroundingInput(
            op=op, claim=claim, text=claim + ".", sources={"record": source})).unwrap()
    assert out["completion_state"] == "blocked-escalated"
    checks = [out["check"]] if op == "check_claim" else out["checks"]
    assert all(check["model_reading"]["reading"] == "unclear" for check in checks)
    assert all(check["model_reading"]["reason"] == "NUMBER_OR_NEGATION" for check in checks)
    assert json.dumps(claim) in extraction_fields(fake)


def test_control_mcp_reads_ordinary_original_claim():
    fake = FakeLLM(default=json.dumps({"value": STANCES}))
    with semantic.request(llm=fake):
        invoke_reply("grounding", "check_claim", json.dumps({
            "claim": CLAIM, "sources": {"policy": SOURCE}}))
    assert json.dumps(CLAIM) in extraction_fields(fake)


def row():
    return {"pair_id": "review", "stratum": "paraphrased", "claim": CLAIM,
            "source": SOURCE, "label": "supported"}


def test_candidate_calibration_abstains_with_grounding_engine_disabled(monkeypatch):
    """C2: the documented off switch must not produce a missing-field crash."""
    api = importlib.import_module("validation.grounding.model_reading")
    monkeypatch.setenv("G6_GROUNDING_ENGINE", "lexical")
    fake = FakeLLM(default=json.dumps({"value": {**STANCES, "supports": SOURCE}}))
    report = api.evaluate([row()], llm=fake)
    assert report["sets"]["paraphrase"]["abstentions"] == 1
    assert report["rows"][0]["reading"] == "unclear"
    assert not fake.calls


def test_control_calibration_runs_with_auto_engine():
    api = importlib.import_module("validation.grounding.model_reading")
    fake = FakeLLM(default=json.dumps({"value": {**STANCES, "supports": SOURCE}}))
    report = api.evaluate([row()], llm=fake)
    assert report["sets"]["paraphrase"]["agreement"] == 1
    assert report["sets"]["paraphrase"]["abstentions"] == 0
    assert len(fake.calls) == 1


def test_control_disabled_direct_adapter_has_lexical_guidance(monkeypatch):
    monkeypatch.setenv("G6_GROUNDING_ENGINE", "lexical")
    fake = FakeLLM(default=json.dumps({"value": STANCES}))
    with semantic.request(llm=fake):
        out = GroundingBlock().infer(GroundingInput(
            claim=CLAIM, sources={"policy": SOURCE})).unwrap()
    assert out["check"]["status"] == "not_found"
    assert "model_reading" not in out["check"]
    assert "misses paraphrases" in out["engine_guidance"]["message"]
    assert not fake.calls


@pytest.mark.parametrize("route", ["mcp", "direct", "reader", "registry"])
def test_control_no_ambient_caller_is_resolved(monkeypatch, route):
    fake = FakeLLM(default=json.dumps({"value": {**STANCES, "supports": SOURCE}}))
    monkeypatch.setattr("g6.core.door.person_model", lambda: fake)
    monkeypatch.setattr(semantic, "resolve_caller", lambda: pytest.fail("ambient caller resolution"))
    with semantic.request():
        if route == "mcp":
            invoke_reply("grounding", "check_claim", json.dumps({
                "claim": CLAIM, "sources": {"policy": SOURCE}}))
        elif route == "direct":
            GroundingBlock().infer(GroundingInput(claim=CLAIM, sources={"policy": SOURCE})).unwrap()
        elif route == "reader":
            reader = importlib.import_module("g6.grounding.model_reading")
            reader.model_reading(CLAIM, {"policy": SOURCE})
        else:
            from g6.core.registry import get_registry
            get_registry().invoke("grounding", "check_claim", {
                "claim": CLAIM, "sources": {"policy": SOURCE}}, llm=fake).unwrap()
    assert not fake.calls
