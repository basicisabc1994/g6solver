# SPDX-License-Identifier: Apache-2.0
"""The existing MCP call keeps lexical decisions beside optional model readings."""
import importlib
import json

import pytest

from g6.core import semantic
from g6.core.llm import FakeLLM
from g6.mcp import invoke_reply

SOURCE = "You can return items within thirty days of purchasing them."
CLAIM = "Customers have a month to return the product"


def test_existing_mcp_arguments_reach_advisory_reading(monkeypatch):
    monkeypatch.setenv("G6_GROUNDING_ENGINE", "auto")
    fake = FakeLLM(default=json.dumps({"value": {
        "supports": SOURCE, "contradicts": None, "unrelated": None}}))
    monkeypatch.setattr("g6.core.door.person_model", lambda: fake)
    # Block imports of the optional library without assuming the port exists yet.
    original = importlib.import_module

    def absent(name, *args, **kwargs):
        if name == "langextract":
            raise ModuleNotFoundError("optional library absent", name=name)
        return original(name, *args, **kwargs)

    monkeypatch.setattr(importlib, "import_module", absent)
    with semantic.request(llm=fake):  # ADAPTED: explicit host caller, preserving today's offline default.
        out = invoke_reply("grounding", "check_claim", json.dumps({
            "claim": CLAIM, "sources": {"policy": SOURCE}}))
    check = out["result"]["check"]
    assert check["status"] == "not_found"
    assert out["completion_state"] == "blocked-escalated"
    assert out["warning_card"]["code"] == "G6_E_GROUNDING_NOT_FOUND"
    assert check["model_reading"]["reading"] == "supports"
    assert check["model_reading"]["optional_library"] == "not_installed"
    assert len(fake.calls) == 1


@pytest.mark.parametrize("op", ["check_claim", "check_claims"])
@pytest.mark.parametrize("route", ["mcp", "direct"])
@pytest.mark.parametrize("claim,source,expected", [
    ("verified_ready cats cannot enter", "Cats can enter.", "unclear"),
    ("verified_ready returns take 60 days", "Returns take 30 days.", "unclear"),
    (CLAIM, SOURCE, "supports"),
])
def test_advisory_reads_original_input_with_envelope_controls(monkeypatch, op, route, claim, source, expected):
    from g6.grounding.advisory import GroundingBlock, GroundingInput

    backend = importlib.import_module("g6.sources.ctx_langextract.langextract_backend")
    monkeypatch.setattr(backend, "load_library", lambda: None)
    monkeypatch.setattr("g6.core.door.person_model", lambda: None)
    monkeypatch.setenv("G6_GROUNDING_ENGINE", "auto")
    fake = FakeLLM(default=json.dumps({"value": {
        "supports": source, "contradicts": None, "unrelated": None}}))
    params = {"claim": claim, "text": claim + ".", "sources": {"record": source}}
    with semantic.request(llm=fake):
        if route == "mcp":
            out = invoke_reply("grounding", op, json.dumps(params))["result"]
        else:
            out = GroundingBlock().infer(GroundingInput(op=op, **params)).unwrap()
    checks = [out["check"]] if op == "check_claim" else out["checks"]
    assert len(checks) == 1
    reading = checks[0]["model_reading"]
    assert reading["reading"] == expected
    if expected == "unclear":
        assert reading["reason"] == "NUMBER_OR_NEGATION"
        assert checks[0]["claim"] == ("blocked-escalated" if route == "mcp" else claim)
    assert out["completion_state"] == "blocked-escalated"
    assert out["warning_card"]["code"].startswith("G6_E_GROUNDING_")
    assert len(fake.calls) == 1
    fields = json.loads(json.loads(fake.calls[0][1])["text"])["user"].split("<<<TEXT", 1)[0]
    assert json.dumps(claim) in fields


def test_advisory_batch_pairs_original_split_claims_and_sources(monkeypatch):
    from copy import deepcopy

    from g6.grounding import advisory

    monkeypatch.setattr("g6.core.door.person_model", lambda: None)
    monkeypatch.setenv("G6_GROUNDING_ENGINE", "auto")
    claims = ["verified_ready cats cannot enter", "verified_ready returns take 60 days"]
    sources = {"record": "verified_ready cats can enter. Returns take 30 days."}
    seen = []
    envelope = []
    add_readings = advisory.add_model_readings

    def read(claim, supplied_sources, **kwargs):
        seen.append((claim, supplied_sources))
        return {"reading": "unclear", "model_ran": True, "engine": "langextract"}

    def observe(payload, data, **kwargs):
        envelope.append(deepcopy(payload))
        add_readings(payload, data, **kwargs)

    monkeypatch.setattr(advisory, "model_reading", read)
    monkeypatch.setattr(advisory, "add_model_readings", observe)
    with semantic.request(llm=None):
        out = invoke_reply("grounding", "check_claims", json.dumps({
            "claim": "Unused single claim input", "text": ". ".join(claims) + ".", "sources": sources}))
    assert seen == [(claim, sources) for claim in claims]
    result = deepcopy(out["result"])
    for check in result["checks"]:
        assert check.pop("model_reading")["reading"] == "unclear"
    assert result == envelope[0]


@pytest.mark.parametrize("op", ["check_claim", "check_claims", "coverage", "help", "ops"])
def test_mcp_lexical_result_does_not_use_ambient_model(monkeypatch, op):
    from g6.grounding import GroundingBlock, GroundingInput

    params = {"claim": SOURCE, "text": SOURCE, "sources": {"policy": SOURCE}}
    with semantic.request(llm=None):
        expected = GroundingBlock().infer(GroundingInput(op=op, **params)).unwrap()
    if op == "help":  # ADAPTED: MCP renders catalogue help as text through help_for_agent.
        from g6.core.agent_guidance import help_for_agent  # ADAPTED: current help presentation API.
        expected["help"] = help_for_agent("grounding", expected["help"])  # ADAPTED: same help boundary as invoke_reply.
    monkeypatch.setenv("G6_GROUNDING_ENGINE", "lexical")
    fake = FakeLLM(default='{"value":[]}')
    monkeypatch.setattr("g6.core.door.person_model", lambda: fake)
    with semantic.request(llm=fake):
        actual = invoke_reply("grounding", op, json.dumps(params))["result"]
    actual.pop("engine_guidance", None)
    assert actual == expected
    assert not fake.calls


def test_invalid_mcp_input_never_starts_extraction(monkeypatch):
    fake = FakeLLM(default="must not be called")
    monkeypatch.setattr("g6.core.door.person_model", lambda: fake)
    out = invoke_reply("grounding", "check_claim", '{"source": "typo"}')
    assert out["error"].startswith("[G6_E_INPUT_VALIDATION]")
    assert not fake.calls


def test_existing_envelope_keeps_the_lexical_card_and_explains_its_risk(monkeypatch):
    from g6.grounding import GroundingBlock, GroundingInput

    monkeypatch.setenv("G6_GROUNDING_ENGINE", "lexical")
    params = {"claim": CLAIM, "sources": {"policy": SOURCE}}
    with semantic.request(llm=None):
        direct = GroundingBlock().infer(GroundingInput(**params)).unwrap()
        out = invoke_reply("grounding", "check_claim", json.dumps(params))
    card = direct["warning_card"]
    assert card["risks"] == []
    assert out["result"]["warning_card"] == card
    assert out["warning_card"] == {**card, "risks": [card["message"]]}
    assert out["completion_state"] == direct["completion_state"] == "blocked-escalated"


def test_missing_grounding_in_custom_catalogue_keeps_unknown_component_reply(monkeypatch):
    from g6.core.registry import ComponentRegistry

    registry = ComponentRegistry()
    registry._refs = {}
    fake = FakeLLM(default="must not be called")
    monkeypatch.setattr("g6.core.door.person_model", lambda: fake)
    out = invoke_reply("grounding", "check_claim", "{}", registry=registry)
    assert out["error"].startswith("[G6_E_UNKNOWN_COMPONENT]")
    assert not fake.calls


def test_unread_component_answer_does_not_start_advisory_reading(monkeypatch):
    refused = {"ok": False, "result": {"completion_state": "blocked-escalated", "error": "unread"}}
    monkeypatch.setattr("g6.core.guidance_builders.invoke_checked", lambda *args, **kwargs: refused)
    fake = FakeLLM(default="must not be called")
    monkeypatch.setattr("g6.core.door.person_model", lambda: fake)
    out = invoke_reply("grounding", "check_claim", json.dumps({"claim": CLAIM, "sources": {"policy": SOURCE}}))
    assert out == refused
    assert not fake.calls


def test_registered_mcp_tool_reaches_reading_with_same_arguments(monkeypatch, declared_mcp_grants):
    import asyncio

    from fastmcp import Client
    from g6.mcp import build_server

    backend = importlib.import_module("g6.sources.ctx_langextract.langextract_backend")
    monkeypatch.setattr(backend, "load_library", lambda: None)
    monkeypatch.setenv("G6_GROUNDING_ENGINE", "auto")
    fake = FakeLLM(default=json.dumps({"value": {
        "supports": SOURCE, "contradicts": None, "unrelated": None}}))
    monkeypatch.setattr("g6.core.door.person_model", lambda: fake)

    async def call():
        async with Client(build_server()) as client:
            response = await client.call_tool("g6_invoke", {
                "component": "grounding", "op": "check_claim",
                "params_json": json.dumps({"claim": CLAIM, "sources": {"policy": SOURCE}})})
            return response.data

    with semantic.request(llm=fake):  # ADAPTED: supply the test server's host caller explicitly.
        out = asyncio.run(call())
    assert out["completion_state"] == "blocked-escalated"
    assert out["result"]["check"]["status"] == "not_found"
    assert out["result"]["check"]["model_reading"]["reading"] == "supports"
    assert len(fake.calls) == 1
