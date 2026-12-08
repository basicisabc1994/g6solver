# SPDX-License-Identifier: Apache-2.0
"""The research component: ``g6.research`` reached through the existing doors (``g6.invoke``, ``g6_invoke``,
``g6_describe``), no new MCP tool.

Each op is a thin adapter over a research function (ECHA's claim rule, ledger check, audit view and worked example;
the mission bridge's graph screen and recorded-value replay; AHI's local validation). Every reply is labelled
research and is ``qualified-draft`` at most. Calling the component is the opt-in for that one call, so neither
``G6_ECHA_RESEARCH`` nor ``G6_MISSION_BRIDGE`` is needed there, while a direct Python import keeps its flag. AHI's
promotion gate is not an op.

Until the registry lists ``research`` as a component (``g6/core/registry.py`` is bound by a certificate, so that
one-line change waits for the 0.5.0 issuance), the ``listed`` fixture reads the registry as it will be. Once the
change lands the fixture changes nothing, and ``test_the_shipped_registry_lists_research`` passes.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from g6.core import registry as registry_module

OPS = {"echa_example", "echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view", "mission_validate",
       "mission_replay", "ahi_validate_locally"}
STATES = {"qualified-draft", "blocked-escalated"}
SHIPPED_EXCLUDES = registry_module._NOT_COMPONENTS   # as the shipped registry has it, read before any fixture runs


@pytest.fixture
def listed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """The registry with ``research`` listed, a fresh G6 home, and neither research flag set."""
    monkeypatch.setattr(registry_module, "_NOT_COMPONENTS", registry_module._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry_module, "_REGISTRY", None)
    from g6.mcp import catalogue

    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    home = tmp_path / "home"
    monkeypatch.setenv("G6_HOME", str(home))
    monkeypatch.delenv("G6_ECHA_RESEARCH", raising=False)
    monkeypatch.delenv("G6_MISSION_BRIDGE", raising=False)
    return home


def _invoke(op: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    import g6

    return g6.invoke("research", op, params or {})


def _mcp(calls: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    from fastmcp import Client

    from g6.mcp import build_server

    async def run() -> list[dict[str, Any]]:
        async with Client(build_server()) as client:
            return [json.loads(next(part.text for part in (await client.call_tool(name, arguments)).content
                                if part.type == "text")) for name, arguments in calls]
    return asyncio.run(run())


def _mcp_invoke(op: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    return _mcp([("g6_invoke", {"component": "research", "op": op, "params_json": json.dumps(params or {})})])[0]


# --- inputs -----------------------------------------------------------------------------------------------------------

def _example_ledger() -> str:
    reply = _invoke("echa_example")
    assert reply["ok"], reply.get("warning_card")
    return reply["result"]["ledger_jsonl"]


def _tampered(text: str) -> str:
    rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    rows[1]["body"]["files"] = 99                       # an edited body no longer matches its hash
    return "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)


def _certificate() -> tuple[dict[str, Any], str, str]:
    """An issuer certificate, the artefact's hash and the issuer's ledger as JSON lines (as tests/research/echa)."""
    from g6.core.ledger import ChainLedger
    from g6.evidence import Artifact, Check, Control, MissionFacts, Receipt, issue, record

    artefact, code, predicate, std = hashlib.sha256(b"the artefact").hexdigest(), "c" * 64, "p", "5" * 64
    facts = MissionFacts(mission_sha="1" * 64, mission_standard_sha=std, standard_sha=std, predicates=(predicate,),
                         standard_predicates=(predicate,))
    control = Control("k1", code, predicate, "g6", 2, True)
    check = Check("c1", (predicate,), "evaluator", "independent_executable", code, 0, (control,))
    receipt = Receipt("r1", "c1", code, artefact, "pass", 3)
    ledger = ChainLedger()
    record(ledger, control, receipt)
    body = issue(facts, Artifact(artefact, "agent", 1), [check], [receipt], ledger=ledger).as_dict()
    jsonl = "".join(json.dumps(entry, sort_keys=True) + "\n" for entry in ledger.entries())
    return json.loads(json.dumps(body)), artefact, jsonl


def _proposal() -> dict[str, Any]:
    return {"proposal_id": "prop-1", "proposer": "agent-a", "source_case_ids": ["case-1"],
            "target_component": "guards", "intended_change": "flag a drop of a table",
            "predicted_benefit": "drops are flagged", "falsifiers": ["a drop passes"], "test_plan": "two controls",
            "candidate_hash": "a" * 64, "baseline_hash": "b" * 64, "transfer_hypothesis": "other schemas",
            "cost_cap": 1.0, "rollback": "remove the rule"}


def _controls() -> list[dict[str, Any]]:
    return [{"name": "drop", "kind": "negative", "case": {"sql": {"verb": "drop"}}, "authored_by": "evaluator-b"},
            {"name": "select", "kind": "positive", "case": {"sql": {"verb": "select"}}, "authored_by": "evaluator-b"}]


#: One call of each op that answers, with the state it answers in.
def _cases() -> list[tuple[str, dict[str, Any], str]]:
    body, artefact, issuer_ledger = _certificate()
    ledger = _example_ledger()
    return [
        ("echa_example", {}, "qualified-draft"),
        ("echa_verify_ledger", {"ledger_jsonl": ledger}, "qualified-draft"),
        ("echa_evaluate_claims", {"ledger_jsonl": ledger}, "qualified-draft"),
        ("echa_certificate_view", {"certificate": body, "artifact_sha256": artefact, "ledger_jsonl": issuer_ledger},
         "qualified-draft"),
        ("mission_validate", {"fixture": "coding"}, "qualified-draft"),
        ("mission_replay", {"fixture": "coding"}, "qualified-draft"),
        ("ahi_validate_locally", {"proposal": _proposal(), "controls": _controls(),
                                  "guard": [{"field": "sql.verb", "op": "equals", "value": "drop"}]},
         "qualified-draft"),
    ]


def _labelled(reply: dict[str, Any], op: str) -> None:
    assert {"completion_state", "warning_card", "evidence", "request_id", "run_id"} <= set(reply), reply
    assert reply["completion_state"] in STATES and reply["completion_state"] != "verified"
    assert reply["result"]["label"] == "research" and reply["result"]["op"] == op
    assert reply["result"]["completion_state"] == reply["completion_state"]
    assert reply["warning_card"]["code"].startswith("G6_E_")


# --- discovery --------------------------------------------------------------------------------------------------------

@pytest.mark.xfail("research" in SHIPPED_EXCLUDES, strict=True,
                   reason="the registry lists research once the bound one-line change lands at the 0.5.0 issuance")
def test_the_shipped_registry_lists_research() -> None:
    assert "research" in registry_module.ComponentRegistry().names()


def test_describe_lists_the_ops_and_the_research_maturity(listed: Path, declared_mcp_grants: object) -> None:
    from g6.mcp import describe_reply

    info = describe_reply("research")
    assert set(info["ops"]) == OPS and info["maturity"] == "experimental"
    assert info["sensitive_ops"] == []
    over_mcp = _mcp([("g6_describe", {"component": "research"}), ("g6_components", {})])
    assert set(over_mcp[0]["ops"]) == OPS and "research" in over_mcp[1]


def test_find_reaches_research(listed: Path) -> None:
    from g6.core import discovery

    found = discovery.find("evaluate claims against a hash-chained evidence ledger", 10)
    assert "research" in [row.get("component", row.get("name")) for row in found], found


def test_ahi_exposes_no_promotion_op(listed: Path) -> None:
    from g6.core import discovery

    assert not [op for op in discovery.ops("research") if "promot" in op or "decide" in op]
    refused = _invoke("ahi_decide_promotion", {"proposal": _proposal()})
    assert refused["ok"] is False and refused["completion_state"] == "blocked-escalated"
    assert "G6_E_INPUT_VALIDATION" in refused["error"]


# --- each op, through both doors --------------------------------------------------------------------------------------

def test_each_op_answers_through_g6_invoke(listed: Path) -> None:
    for op, params, state in _cases():
        reply = _invoke(op, params)
        _labelled(reply, op)
        assert reply["completion_state"] == state, (op, reply["warning_card"])
        assert reply["ok"] is (state != "blocked-escalated")


def test_each_op_answers_through_the_mcp_g6_invoke(listed: Path, declared_mcp_grants: object) -> None:
    for op, params, state in _cases():
        reply = _mcp_invoke(op, params)
        _labelled(reply, op)
        assert reply["completion_state"] == state, (op, reply["warning_card"])


def test_what_each_op_says(listed: Path) -> None:
    example = _invoke("echa_example")["result"]
    assert {c["claim_id"]: c["result"] for c in example["claims"]} == {
        "claim-covered-cases": "supported", "claim-reviewer-consensus": "inconclusive"}
    assert example["ledger_ok"] is True and example["synthetic"] is True
    ledger = example["ledger_jsonl"]

    verified = _invoke("echa_verify_ledger", {"ledger_jsonl": ledger, "expect_head": example["head"]})["result"]
    assert verified["problems"] == [] and verified["head"] == example["head"]
    claims = _invoke("echa_evaluate_claims", {"ledger_jsonl": ledger, "claim_ids": ["claim-covered-cases"]})["result"]
    assert [c["result"] for c in claims["claims"]] == ["supported"]

    body, artefact, issuer_ledger = _certificate()
    view = _invoke("echa_certificate_view", {"certificate": body, "artifact_sha256": artefact,
                                             "ledger_jsonl": issuer_ledger})["result"]["view"]
    assert view["authority"].startswith("g6.evidence.certificate") and view["artifact_sha256"] == artefact

    replay = _invoke("mission_replay", {"fixture": "coding"})["result"]
    assert replay["trace"]["ran_operations"] == 0
    assert {step["status"] for step in replay["trace"]["steps"]} == {"replayed", "decided"}
    screen = _invoke("mission_validate", {"fixture": "coding"})["result"]
    assert screen["findings"] == []


def test_a_broken_input_is_blocked_with_its_reason(listed: Path) -> None:
    ledger = _example_ledger()
    broken = _invoke("echa_verify_ledger", {"ledger_jsonl": _tampered(ledger)})
    assert broken["completion_state"] == "blocked-escalated" and broken["ok"] is False
    assert broken["warning_card"]["code"] == "G6_E_RESEARCH_LEDGER_BROKEN" and broken["result"]["problems"]
    cut = _invoke("echa_evaluate_claims", {"ledger_jsonl": ledger, "expect_head": "0" * 64})
    assert cut["warning_card"]["code"] == "G6_E_RESEARCH_LEDGER_BROKEN"

    mission = _invoke("mission_validate", {"mission": {"mission_id": "m"}})
    assert mission["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID" and mission["result"]["problems"]
    found = _invoke("mission_validate", {"fixture": "engineering", "catalogue": {}})
    assert found["completion_state"] == "blocked-escalated"
    assert found["warning_card"]["code"] == "G6_E_RESEARCH_MISSION_FINDINGS" and found["result"]["findings"]

    missed = _invoke("ahi_validate_locally", {"proposal": _proposal(), "controls": _controls(),
                                              "guard": [{"field": "sql.verb", "op": "equals", "value": "truncate"}]})
    assert missed["warning_card"]["code"] == "G6_E_RESEARCH_NOT_VALIDATED"
    assert missed["result"]["validation"]["status"] == "rejected"
    same = _invoke("ahi_validate_locally", {"proposal": {**_proposal(), "baseline_hash": "a" * 64},
                                            "controls": _controls(), "guard": []})
    assert same["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID"


# --- flags, ceiling, writes -------------------------------------------------------------------------------------------

def test_the_flags_are_not_needed_through_the_component_and_still_needed_from_python(listed: Path) -> None:
    from g6.research import ahi, mission_bridge
    from g6.research.mission_bridge import fixtures

    assert _invoke("mission_validate", {"fixture": "coding"})["ok"] is True
    assert _invoke("ahi_validate_locally", {"proposal": _proposal(), "controls": _controls(),
                                            "guard": [{"field": "sql.verb", "op": "equals", "value": "drop"}]})["ok"]
    with pytest.raises(mission_bridge.ResearchDisabled):
        mission_bridge.MissionIR.from_dict(fixtures.load("coding"))
    with pytest.raises(ahi.flag.ResearchDisabled):
        ahi.validate_locally(ahi.AdaptationProposal(**{**_proposal(), "source_case_ids": ("case-1",),
                                                       "falsifiers": ("a drop passes",)}), lambda case: True, [])


def test_a_verified_claim_is_never_reported(listed: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from g6.research import component

    real = component._answer
    monkeypatch.setattr(component, "_answer", lambda *a, **k: {**real(*a, **k), "completion_state": "verified"})
    reply = _invoke("echa_example")
    assert reply["completion_state"] == "qualified-draft"


def test_the_ledger_ops_write_nothing_outside_g6_home_and_leave_nothing(listed: Path, tmp_path: Path,
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    ledger = _example_ledger()
    for op in ("echa_verify_ledger", "echa_evaluate_claims"):
        assert _invoke(op, {"ledger_jsonl": ledger})["ok"]
    assert list(work.iterdir()) == []
    assert [p for p in listed.rglob("*") if p.is_file()] == []
