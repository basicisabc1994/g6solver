# SPDX-License-Identifier: Apache-2.0
"""Repair 1: discovery and bad inputs use the research door and labelled refusals."""
from __future__ import annotations

import asyncio
import json
import os

import pytest


@pytest.fixture
def listed(monkeypatch, tmp_path):
    # Model the deferred, certificate-bound registry listing, as the lane tests do.
    from g6.core import registry
    from g6.mcp import catalogue

    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    home = tmp_path / "home"
    monkeypatch.setenv("G6_HOME", str(home))
    return home


def mcp_tool(name, arguments):
    from fastmcp import Client
    from g6.mcp import build_server

    async def call():
        async with Client(build_server()) as client:
            reply = await client.call_tool(name, arguments)
            return json.loads(next(part.text for part in reply.content if part.type == "text"))

    return asyncio.run(call())


def invoke(door, op, params):
    params = {**params, "request_id": "repair-request", "run_id": "repair-run"}
    if door == "mcp":
        return mcp_tool("g6_invoke", {"component": "research", "op": op, "params_json": json.dumps(params)})
    import g6
    return g6.invoke("research", op, params)


def refusal(reply, op, code):
    from g6.research import __g6_refusals__

    assert reply["ok"] is False, reply
    assert reply["completion_state"] == "blocked-escalated", reply
    assert reply["warning_card"]["code"] == code, reply
    assert code in __g6_refusals__
    for answer in (reply, reply["result"]):
        assert {"completion_state", "warning_card", "evidence", "request_id", "run_id"} <= answer.keys()
        assert answer["request_id"] and answer["run_id"] == "repair-run"
        assert answer["evidence"]
    assert reply["result"]["request_id"] == "repair-request"
    assert reply["result"]["label"] == "research" and reply["result"]["op"] == op


def test_find_over_mcp_routes_research_through_invoke(listed, declared_mcp_grants):
    hits = mcp_tool("g6_find", {"query": "research claim ledger", "limit": 100})
    row = next(row for row in hits if row["component"] == "research")
    assert row["runnable"] is True and row["via"] == "g6_invoke", row
    assert invoke("mcp", "echa_example", {})["completion_state"] == "qualified-draft"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims"])
@pytest.mark.parametrize("standard", [[], {}, 7, None, "not-a-digest"])
def test_malformed_standard_refused_before_echa(listed, declared_mcp_grants, door, op, standard):
    from g6.core.ledger import ChainLedger

    ledger = ChainLedger()
    ledger.append("standard", "s", {"standard_sha256": standard})
    ledger.append("claim", "c", {})
    text = "".join(json.dumps(row) + "\n" for row in ledger.entries())
    refusal(invoke(door, op, {"ledger_jsonl": text}), op, "G6_E_RESEARCH_LEDGER_BROKEN")


def proposal(cost):
    return {"proposal_id": "p", "proposer": "agent-a", "source_case_ids": ["c"],
            "target_component": "guards", "intended_change": "flag drop", "predicted_benefit": "flag drops",
            "falsifiers": ["miss"], "test_plan": "controls", "candidate_hash": "a" * 64,
            "baseline_hash": "b" * 64, "transfer_hypothesis": "other schemas", "cost_cap": cost,
            "rollback": "remove rule"}


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("cost", [10 ** 400, "one", [], None, True, 0, -1, float("inf"), float("nan")])
def test_invalid_cost_refused_before_proposal(listed, declared_mcp_grants, door, cost):
    op = "ahi_validate_locally"
    refusal(invoke(door, op, {"proposal": proposal(cost)}), op, "G6_E_RESEARCH_INPUT_INVALID")


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize(("op", "params"), [
    ("echa_example", {"claim_ids": "c"}),
    ("echa_verify_ledger", {"ledger_jsonl": []}),
    ("echa_evaluate_claims", {"claim_ids": [1]}),
    ("echa_certificate_view", {"certificate": []}),
    ("mission_validate", {"mission": []}),
    ("mission_replay", {"fixture": "coding", "decisions": [["gate"]]}),
    ("ahi_validate_locally", {"proposal": []}),
    ("ahi_validate_locally", {"proposal": proposal(1), "guard": [{"field": "x", "op": "in", "value": 1}]}),
    ("ahi_validate_locally", {"proposal": {**proposal(1), "source_case_ids": "c"}}),
])
def test_wrong_parameter_types_are_research_refusals(listed, declared_mcp_grants, door, op, params):
    refusal(invoke(door, op, params), op, "G6_E_RESEARCH_INPUT_INVALID")


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_static_scratch_link_returns_research_refusal(listed, declared_mcp_grants, tmp_path, door):
    outside = tmp_path / "outside-home"
    outside.mkdir()
    (listed / "research").mkdir(parents=True)
    link = listed / "research" / "scratch"
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(outside), str(link))
    else:
        link.symlink_to(outside, target_is_directory=True)
    try:
        op = "echa_verify_ledger"
        ledger = invoke("python", "echa_example", {})["result"]["ledger_jsonl"]
        refusal(invoke(door, op, {"ledger_jsonl": ledger}), op, "G6_E_RESEARCH_INPUT_INVALID")
        assert list(outside.iterdir()) == []
    finally:
        if os.name == "nt":
            link.rmdir()
        else:
            link.unlink()
