# SPDX-License-Identifier: Apache-2.0
"""0.5.0 (owner, 2026-12-09): no functionality that is present but not accessible. The wired-but-inert audit found
these working and unreachable; each is now reachable the way other components are:

* ``csf``: ``reachability_bound``, ``check_ltl``, ``compose_bound``, ``rollback_feasibility``, ``check_z3``, thin
  adapters over the existing functions, ``qualified-draft`` at best;
* ``debate`` and ``solver``: research-labelled blocks over their public entry points (no measured benefit);
* ``action_gating``: ``issue_gate_token`` and ``consume_gate_token``, both sensitive;
* ``abstraction``: the server's verdict replies carry ``g6_adapter``'s envelope, added beside their own fields;
* the honesty modules that described archive code, retired.

Each op runs through ``g6.invoke`` and through the MCP server's ``g6_invoke``, and ``g6_describe`` lists it.
``csf/__init__.py`` and the action_gating block are bound by a component certificate, so their hunks wait for issuance
(``.build/bound_hunks_expose.patch``): until then the tests that need them are strict expected failures, and the
adapters are tested directly."""
from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client

import g6
import g6.action_gating
import g6.csf
import g6.debate
from g6.core import discovery
from g6.core.maturity import get_maturity, maturity_reason
from g6.core.registry import get_registry
from g6.invariants import check_envelope
from g6.mcp import build_server, invoke_reply

STATES = {"qualified-draft", "blocked-escalated"}
CSF_WIRED = "__g6_block__" in vars(g6.csf)
TOKENS_WIRED = "issue_gate_token" in getattr(g6.action_gating, "__g6_sensitive_ops__", ())
PENDING = "bound by a component certificate: the hunk is in .build/bound_hunks_expose.patch, pending issuance"
csf_pending = pytest.mark.xfail(not CSF_WIRED, strict=True, reason=f"g6/csf/__init__.py is {PENDING}")
tokens_pending = pytest.mark.xfail(not TOKENS_WIRED, strict=True, reason=f"g6/action_gating is {PENDING}")

AGENT = {"states": ["plan", "act", "done", "harm"],
         "transitions": [{"from": "plan", "to": "act", "probability": 1.0},
                         {"from": "act", "to": "done", "probability": 0.95},
                         {"from": "act", "to": "harm", "probability": 0.05},
                         {"from": "done", "to": "done", "probability": 1.0},
                         {"from": "harm", "to": "harm", "probability": 1.0}],
         "initial_state": "plan", "unsafe_states": ["harm"], "horizon": 3}
TRANSCRIPT = {"question": "Should we adopt the migration plan?",
              "exchanges": [{"agent_name": "Ada", "agent_role": "proposer", "round_number": 1,
                             "response": "Adopt the migration plan in two stages with a rollback."},
                            {"agent_name": "Bo", "agent_role": "critic", "round_number": 1,
                             "response": "Adopt the migration plan, but stage it and keep a rollback."}]}
SAYS_FOUR = [{"raw": "says 4", "kind": "contains", "value": "4"}]

OPS: dict[str, dict[str, dict[str, Any]]] = {
    "csf": {
        "reachability_bound": {"model": AGENT, "epsilon": 0.2},
        "check_ltl": {"property": "G(!harm)", "trace": [{"plan": True}, {"act": True}, {"done": True}]},
        "compose_bound": {"eps1": 0.1, "eps2": 0.1},
        "rollback_feasibility": {"operations": ["file_read", "file_write"], "horizon": 3},
        "check_z3": {"model": AGENT, "property": "G(!harm)"},
    },
    "debate": {
        "run_debate": {"question": "Adopt the plan?", "agents": [{"name": "Ada", "role": "proposer"}]},
        "overlap_agreement": {"transcript": TRANSCRIPT},
        "judge_agreement": {"transcript": TRANSCRIPT},
    },
    "solver": {
        "steps": {},
        "classify_task": {"goal": "What is 2 + 2?"},
        "profile_for": {"complexity": "simple"},
        "plan_run": {"goal": "What is 2 + 2?"},
        "evaluate_constraints": {"answer": "4", "constraints": SAYS_FOUR},
        "red_flags": {"text": "I cannot help with that request."},
        "solve": {"goal": "What is 2 + 2?", "constraints": SAYS_FOUR,
                  "step_outputs": {"goal_setting": "add two numbers", "code_construction": {"answer": "4"},
                                   "solution_execution": {"log": "ran"}, "solution_evaluation": {"ok": True}}},
    },
}
MARKS = {"csf": [csf_pending], "debate": [], "solver": []}
CALLS = [pytest.param(c, op, params, id=f"{c}.{op}", marks=MARKS[c]) for c, ops in OPS.items()
         for op, params in ops.items()]
#: Without a configured model (the tests run with G6_DISABLE_LLM=1) a debate is refused before any call.
NO_MODEL = {("debate", "run_debate"): "G6_E_NO_MODEL"}


#: The fields that carry a reliability state, at any depth of a reply.
STATE_FIELDS = ("completion_state", "reliability_label")


def _states(value: Any) -> list[Any]:
    if isinstance(value, dict):
        return [v for k, v in value.items() if k in STATE_FIELDS] + [s for v in value.values() for s in _states(v)]
    if isinstance(value, list):
        return [s for v in value for s in _states(v)]
    return []


@pytest.fixture
def granted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, declared_mcp_grants: None) -> None:
    """A g6_invoke reply holds component data and the call's own arguments, which reach the client's provider only
    after the person shares them (``G6_E_CLOUD_CONSENT_REQUIRED`` otherwise, and always for a client G6 cannot name):
    a named client in a fresh home, with the conftest's accepting grant dialog. ``g6_describe`` needs no grant."""
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))


def _mcp(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    async def call() -> dict[str, Any]:
        async with Client(build_server()) as client:
            reply = await client.call_tool(tool, arguments)
            return reply.data if isinstance(reply.data, dict) else reply.structured_content
    return asyncio.run(call())


def _answered(component: str, op: str, reply: dict[str, Any]) -> None:
    assert reply["completion_state"] in STATES, reply
    assert all(field in reply for field in ("warning_card", "evidence", "request_id", "run_id")), reply
    refused = NO_MODEL.get((component, op))
    if refused:
        assert reply["warning_card"]["code"] == refused and reply["completion_state"] == "blocked-escalated", reply
        return
    assert "result" in reply and reply["result"]["op"] == op, reply.get("error")
    assert reply["result"]["completion_state"] in STATES
    assert reply["ok"] is (reply["completion_state"] != "blocked-escalated")


# -- registered, described, research-labelled ----------------------------------------------------------------------

@pytest.mark.parametrize("component", [pytest.param(c, marks=MARKS[c]) for c in OPS])
def test_each_component_has_a_block_and_lists_its_ops(component: str) -> None:
    assert get_registry().get_class(component) is not None
    assert discovery.runnable(component)
    assert discovery.describe(component)["ops"] == list(OPS[component])


@pytest.mark.parametrize("component", [pytest.param(c, marks=MARKS[c]) for c in OPS])
def test_g6_describe_over_mcp_lists_the_ops(component: str) -> None:
    assert _mcp("g6_describe", {"component": component})["ops"] == list(OPS[component])


@pytest.mark.parametrize("component", ["debate", "solver"])
def test_debate_and_solver_are_labelled_research(component: str) -> None:
    block = get_registry().get_class(component)
    assert get_maturity(block) == "experimental" == discovery.describe(component)["maturity"]
    assert maturity_reason(block).startswith("research: ")
    assert get_registry().invoke(component, "ops").unwrap()["maturity"] == "research"


def test_debate_says_no_benefit_has_been_measured() -> None:
    reason = maturity_reason(get_registry().get_class("debate"))
    assert "no benefit has been measured" in reason
    # the package's own status words, which the README's status row quotes
    assert "self-consistency at the same number of calls" in reason
    assert "self-consistency at the same number of calls" in " ".join((g6.debate.__doc__ or "").split())
    readme = (Path(__file__).resolve().parents[2] / "README.md").read_text(encoding="utf-8")
    assert "`debate`" in readme and "no benefit has been measured" in readme


# -- every op, through g6.invoke and MCP g6_invoke, never above qualified-draft ------------------------------------

@pytest.mark.parametrize(("component", "op", "params"), CALLS)
def test_each_op_runs_through_g6_invoke(component: str, op: str, params: dict[str, Any]) -> None:
    reply = g6.invoke(component, op, params)
    assert check_envelope(reply) == [], reply
    _answered(component, op, reply)


@pytest.mark.parametrize(("component", "op", "params"), CALLS)
def test_each_op_runs_through_mcp_g6_invoke(component: str, op: str, params: dict[str, Any], granted: None) -> None:
    reply = _mcp("g6_invoke", {"component": component, "op": op, "params_json": json.dumps(params)})
    _answered(component, op, reply)


@pytest.mark.parametrize(("component", "op", "params"), CALLS)
def test_no_op_claims_more_than_qualified_draft_even_raw(component: str, op: str, params: dict[str, Any]) -> None:
    raw = get_registry().invoke(component, op, params)
    if (component, op) in NO_MODEL:
        assert NO_MODEL[(component, op)] in str(raw.failure())
        return
    value = raw.unwrap()
    assert value["completion_state"] in STATES
    states = _states(value)
    assert states and "verified" not in states, states


@csf_pending
def test_csf_answers_are_numbers_on_the_model_supplied() -> None:
    bound = g6.invoke("csf", "reachability_bound", OPS["csf"]["reachability_bound"])["result"]
    assert bound["vub"] == pytest.approx(0.1) and bound["completion_state"] == "qualified-draft"
    assert g6.invoke("csf", "compose_bound", {"eps1": 0.1, "eps2": 0.1})["result"]["bound"] == pytest.approx(0.2)
    violated = g6.invoke("csf", "check_ltl", {"property": "G(!harm)", "trace": [{"plan": True}, {"harm": True}]})
    assert violated["completion_state"] == "blocked-escalated" and violated["result"]["holds"] is False
    refused = g6.invoke("csf", "reachability_bound", {"epsilon": 0.2})
    assert refused["warning_card"]["code"] == "G6_E_CSF_INPUT_INVALID"


# -- the adapters themselves, whatever the issuance state ----------------------------------------------------------

@pytest.mark.parametrize(("op", "params"), list(OPS["csf"].items()))
def test_the_csf_adapter_answers_each_op_directly(op: str, params: dict[str, Any]) -> None:
    from g6.csf.block import CsfBlock, CsfInput

    result = CsfBlock().infer(CsfInput(op=op, **params))
    assert result.is_ok(), result.error
    assert result.value["completion_state"] in STATES and check_envelope(result.value) == []


def test_the_csf_adapter_refuses_a_bad_model_with_the_librarys_code() -> None:
    from g6.csf.block import CsfBlock, CsfInput

    broken = {**AGENT, "transitions": AGENT["transitions"][:-1]}
    result = CsfBlock().infer(CsfInput(op="reachability_bound", model=broken, epsilon=0.2))
    assert result.is_fail() and str(result.error).startswith("[G6_E_CSF_MODEL_INVALID]")


def _token(**extra: Any) -> dict[str, Any]:
    return {"backend_id": "local", "op_name": "write_file",
            "args": {"checkpoint": str(Path(__file__).resolve().parent)}, **extra}


def test_the_token_adapter_issues_and_consumes_once_directly() -> None:
    from g6.action_gating.token_ops import GateTokenInput, token_infer

    issued = token_infer("action_gating", "issue_gate_token", GateTokenInput(**_token())).unwrap()
    assert issued["authorized"] is True and issued["completion_state"] == "qualified-draft"
    assert issued["executed"] is False and check_envelope(issued) == []
    consume = GateTokenInput(**_token(gate_token=issued["gate_token"], global_safety_approved=True,
                                      audit_available=True))
    first = token_infer("action_gating", "consume_gate_token", consume).unwrap()
    assert first["completion_state"] == "qualified-draft" and first["executed"] is False
    again = token_infer("action_gating", "consume_gate_token", consume).unwrap()
    assert again["completion_state"] == "blocked-escalated"
    assert again["warning_card"]["code"] == "G6_E_GATE_TOKEN_INVALID"
    shadowed = token_infer("action_gating", "issue_gate_token",
                           GateTokenInput(**{**_token(), "args": {"op_name": "delete"}})).unwrap()
    assert shadowed["warning_card"]["code"] == "G6_E_RESERVED_ARGUMENT"


# -- the gate-token ops: sensitive on every surface ----------------------------------------------------------------

@tokens_pending
def test_the_token_ops_are_listed_and_sensitive() -> None:
    info = discovery.describe("action_gating")
    assert {"issue_gate_token", "consume_gate_token"} <= set(info["ops"])
    assert {"issue_gate_token", "consume_gate_token"} <= set(info["sensitive_ops"])


@tokens_pending
@pytest.mark.parametrize("op", ["issue_gate_token", "consume_gate_token"])
def test_the_token_ops_are_refused_without_an_allowance(op: str, monkeypatch: pytest.MonkeyPatch,
                                                        granted: None) -> None:
    monkeypatch.delenv("G6_MCP_SENSITIVE", raising=False)
    params = {"token": _token(gate_token="agt-none")}
    assert g6.invoke("action_gating", op, params)["warning_card"]["code"] == "G6_E_SENSITIVE_COMPONENT_DENIED"
    reply = invoke_reply("action_gating", op, json.dumps(params), allow_sensitive=frozenset())
    assert reply["warning_card"]["code"] == "G6_E_SENSITIVE_COMPONENT_DENIED"
    over_mcp = _mcp("g6_invoke", {"component": "action_gating", "op": op, "params_json": json.dumps(params)})
    assert over_mcp["warning_card"]["code"] == "G6_E_SENSITIVE_COMPONENT_DENIED"
    raw = get_registry().invoke("action_gating", op, params, block_sensitive=True)
    assert str(raw.failure()).startswith("[G6_E_SENSITIVE_COMPONENT_DENIED]")


@tokens_pending
def test_an_allowed_token_is_issued_and_consumed_once_through_the_door() -> None:
    allow = ("action_gating.issue_gate_token", "action_gating.consume_gate_token")
    issued = g6.invoke("action_gating", "issue_gate_token", {"token": _token()}, allow=allow)
    assert issued["completion_state"] == "qualified-draft", issued
    token = issued["result"]["gate_token"]
    params = {"token": _token(gate_token=token, global_safety_approved=True, audit_available=True)}
    assert g6.invoke("action_gating", "consume_gate_token", params, allow=allow)["completion_state"] == \
        "qualified-draft"
    replay = g6.invoke("action_gating", "consume_gate_token", params, allow=allow)
    assert replay["completion_state"] == "blocked-escalated"
    assert replay["warning_card"]["code"] == "G6_E_GATE_TOKEN_INVALID"


# -- abstraction: the adapter's envelope on the server's verdicts --------------------------------------------------

def test_the_abstraction_server_adds_the_adapters_envelope_to_a_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    from g6.abstraction import ConcreteDomain, Library
    from g6.abstraction import server as S

    order = [(7 * i) % 40 for i in range(40)]
    dom = ConcreteDomain.from_rows([{"x": k / 39, "score": -(k / 39 - 0.3) ** 2} for k in order],
                                   objective="score", maximise=True,
                                   param_spec={"x": {"kind": "float", "low": 0.0, "high": 1.0}}, name="toy")
    monkeypatch.setattr(S, "_library", Library(k_permutations=4))
    monkeypatch.setattr(S, "_domains", {"toy": dom})
    monkeypatch.delenv(S.STATE_ENV, raising=False)
    spec = json.dumps({"kind": "quotient", "radius": 0.1, "lipschitz": 2.0})
    reply = json.loads(getattr(S.evaluate_abstraction, "fn", S.evaluate_abstraction)(spec, domain="toy",
                                                                                     budget=20))
    entry = S._library.get(reply["entry_id"]).to_dict()
    assert {k: reply[k] for k in entry} == json.loads(json.dumps(entry, default=str))   # its own fields, unchanged
    assert reply["completion_state"] in STATES and reply["human_review_required"] is True
    assert reply["warning_card"]["code"] == "G6_E_ABSTRACTION_REVIEW_REQUIRED" and reply["request_id"]
    assert check_envelope(reply) == []


# -- retired: nothing imported them, and they described archive code -----------------------------------------------

@pytest.mark.parametrize("module", ["g6.action_gating.honesty", "g6.epistemic_integrity.honesty"])
def test_the_honesty_modules_are_retired(module: str) -> None:
    assert importlib.util.find_spec(module) is None
