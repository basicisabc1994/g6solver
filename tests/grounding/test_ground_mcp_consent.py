# SPDX-License-Identifier: Apache-2.0
"""0.5.0 ground: the advisory reading over the registered MCP tool, with its consent guards.

A person reaches the reading through ``g6_invoke("grounding", "check_claim" | "check_claims", ...)``. The
reading is reported beside the lexical result as ``model_reading`` and never changes ``status``; a lexical
miss stays ``not_found``. Only a caller the host supplies may read, and a cloud recipient without a grant
is refused before any send.
"""
import asyncio
import importlib
import json

import pytest

from g6.core import semantic
from g6.core.llm import FakeLLM

CLAIM = "Customers have a month to return the product"
SOURCE = "You can return items within thirty days of purchasing them."
REFUSAL = "All sales are final."


def answer(stance, quote):
    fields = dict.fromkeys(("supports", "contradicts", "unrelated"))
    fields[stance] = quote
    return json.dumps({"value": fields})


@pytest.fixture(autouse=True)
def builtin_engine(monkeypatch):
    backend = importlib.import_module("g6.sources.ctx_langextract.langextract_backend")
    monkeypatch.setattr(backend, "load_library", lambda: None)
    monkeypatch.setenv("G6_GROUNDING_ENGINE", "auto")


def call(op, params):
    from fastmcp import Client
    from g6.mcp import build_server

    async def go():
        async with Client(build_server()) as client:
            response = await client.call_tool("g6_invoke", {
                "component": "grounding", "op": op, "params_json": json.dumps(params)})
            return response.data
    return asyncio.run(go())


def test_mcp_contradicting_reading_leaves_a_lexical_miss_not_found(monkeypatch, declared_mcp_grants):
    fake = FakeLLM(default=answer("contradicts", REFUSAL))
    monkeypatch.setattr("g6.core.door.person_model", lambda: None)
    with semantic.request(llm=fake):
        out = call("check_claim", {"claim": CLAIM, "sources": {"policy": REFUSAL}})
    check = out["result"]["check"]
    assert check["status"] == "not_found"
    assert out["completion_state"] == "blocked-escalated"
    assert out["warning_card"]["code"] == "G6_E_GROUNDING_NOT_FOUND"
    reading = check["model_reading"]
    assert reading["reading"] == "contradicts" and reading["quote"] == REFUSAL
    assert reading["quote_found"] is True and reading["lexical_on_quote"]["status"] == "not_found"
    assert len(fake.calls) == 1


def test_mcp_cloud_caller_without_grant_is_refused_before_send(monkeypatch, declared_mcp_grants):
    from g6.core.consent_callers import Destination

    fake = FakeLLM(default=answer("supports", SOURCE))
    monkeypatch.setattr("g6.core.door.person_model", lambda: None)
    monkeypatch.setattr("g6.core.consent_callers.destination", lambda caller: Destination("cloud:unknown", False))
    with semantic.request(llm=fake):
        out = call("check_claim", {"claim": CLAIM, "sources": {"policy": SOURCE}})
    assert not fake.calls
    check = out["result"]["check"]
    assert check["status"] == "not_found"
    assert check["model_reading"]["reading"] == "unclear"
    assert check["model_reading"]["model_ran"] is False
    assert check["model_reading"]["reason"] == "consent not given"
    assert out["result"]["engine_guidance"]["message"]


def test_mcp_configured_model_without_host_caller_never_reads(monkeypatch, declared_mcp_grants):
    fake = FakeLLM(default=answer("supports", SOURCE))
    monkeypatch.setattr("g6.core.door.person_model", lambda: fake)
    out = call("check_claims", {"text": CLAIM + ".", "sources": {"policy": SOURCE}})
    assert not fake.calls
    check = out["result"]["checks"][0]
    assert check["status"] == "not_found"
    assert check["model_reading"]["model_ran"] is False
    assert check["model_reading"]["reading"] == "unclear"
    assert out["result"]["engine_guidance"]["suggested_action"]
