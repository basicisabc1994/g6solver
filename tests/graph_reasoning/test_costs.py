# SPDX-License-Identifier: Apache-2.0
"""The ``cost`` op of g6.graph_reasoning (0.3.0 deferral 7a, unknown costs in graph reasoning): an edge whose cost is
not given is unknown, never zero or a guess; a path through it has an unknown total unless a bound decides it; and the
reply says so. Reached the way a person reaches it: ``g6_invoke`` over MCP."""
from __future__ import annotations

import asyncio
import json

import pytest

from g6.graph_reasoning import cost
from g6.graph_reasoning.envelope import COST_UNKNOWN, COSTS_KNOWN, INPUT_INVALID, UNKNOWN_EDGE, UNKNOWN_NODE
from g6.invariants import check_envelope
from g6.mcp import invoke_reply

#: Two routes from home to work: by the road (2 + 3, both known) or by the ferry (1, then a crossing whose fare
#: nobody gave). The ferry's known part (1) is below the road's 5, so which is cheaper is unknown.
GRAPH = {"nodes": ["home", "road", "pier", "work"],
         "edges": [["home", "road"], ["road", "work"], ["home", "pier"], ["pier", "work"]]}
COSTS = [{"edge": ["home", "road"], "cost": 2}, {"edge": ["road", "work"], "cost": 3},
         {"edge": ["home", "pier"], "cost": 1}, {"edge": ["pier", "work"], "cost": None}]
ROAD, FERRY = ["home", "road", "work"], ["home", "pier", "work"]


def test_a_path_through_an_unknown_edge_has_an_unknown_total_never_zero() -> None:
    result = cost(graph=GRAPH, costs=COSTS, paths=[FERRY, ROAD])
    ferry, road = result.answer["paths"]
    assert ferry["status"] == "unknown" and ferry["total"] is None
    assert ferry["at_least"] == 1.0 and ferry["unknown_edges"] == [["pier", "work"]]
    assert "pier -> work" in ferry["because"] and "never counted as zero" in ferry["because"]
    assert road == {**road, "status": "known", "total": 5.0, "unknown_edges": []}
    assert result.completion_state == "qualified-draft" and result.code == ""
    assert result.warning_card["code"] == COST_UNKNOWN and "pier -> work" in result.warning_card["message"]


def test_an_edge_with_no_cost_given_is_unknown_like_an_explicit_null() -> None:
    given = [c for c in COSTS if c["edge"] != ["pier", "work"]]
    result = cost(graph=GRAPH, costs=given, paths=[FERRY])
    [ferry] = result.answer["paths"]
    assert ferry["status"] == "unknown" and ferry["total"] is None and ferry["unknown_edges"] == [["pier", "work"]]
    assert "no cost was given" in ferry["because"]


@pytest.mark.parametrize(("limit", "ferry", "road"), [
    (0.5, "exceeded", "exceeded"),   # the ferry's known part alone (1) is over 0.5: the bound decides it
    (4, "unknown", "exceeded"),      # 1 + unknown may or may not stay within 4
    (5, "unknown", "within"),
])
def test_a_limit_is_decided_only_where_a_bound_decides_it(limit: float, ferry: str, road: str) -> None:
    found = cost(graph=GRAPH, costs=COSTS, paths=[FERRY, ROAD], limit=limit).answer["paths"]
    assert [p["limit"] for p in found] == [ferry, road]
    if ferry == "exceeded":
        assert "whatever the unknown costs are" in found[0]["because"]


def test_the_cheapest_route_is_unknown_while_an_unknown_edge_could_beat_the_known_one() -> None:
    result = cost(graph=GRAPH, costs=COSTS, start="home", goal="work", limit=4)
    cheapest = result.answer["cheapest"]
    assert cheapest["status"] == "unknown" and cheapest["total"] is None
    assert cheapest["bounds"] == [1.0, 5.0] and cheapest["best_known"] == {"path": ROAD, "total": 5.0}
    assert cheapest["could_be_cheaper"] == {"path": FERRY, "at_least": 1.0, "unknown_edges": [["pier", "work"]]}
    assert cheapest["limit"] == "unknown" and "unknown" in cheapest["because"]
    assert result.warning_card["code"] == COST_UNKNOWN


def test_a_bound_can_decide_the_cheapest_route_despite_an_unknown_edge() -> None:
    dear = [c if c["edge"] != ["home", "pier"] else {"edge": ["home", "pier"], "cost": 7} for c in COSTS]
    result = cost(graph=GRAPH, costs=dear, start="home", goal="work")
    cheapest = result.answer["cheapest"]
    assert cheapest["status"] == "known" and cheapest["total"] == 5.0 and cheapest["path"] == ROAD
    assert result.warning_card["code"] == COSTS_KNOWN


def test_every_cost_known_gives_exact_totals_and_says_they_are_the_callers() -> None:
    known = [c if c["cost"] is not None else {**c, "cost": 0.1} for c in COSTS]
    result = cost(graph=GRAPH, costs=known, paths=[FERRY], start="home", goal="work")
    assert result.answer["paths"][0]["total"] == 1.1
    assert result.answer["cheapest"] == {**result.answer["cheapest"], "status": "known", "path": FERRY, "total": 1.1}
    assert result.warning_card["code"] == COSTS_KNOWN and "costs you gave" in result.warning_card["message"]


def test_no_route_says_so() -> None:
    result = cost(graph=GRAPH, costs=COSTS, start="work", goal="home")
    assert result.answer["cheapest"]["status"] == "no_path" and result.answer["cheapest"]["total"] is None


@pytest.mark.parametrize(("params", "code"), [
    ({"costs": [{"edge": ["home", "office"], "cost": 1}], "paths": [ROAD]}, UNKNOWN_EDGE),
    ({"costs": [{"edge": ["home", "road"], "cost": -1}], "paths": [ROAD]}, INPUT_INVALID),
    ({"costs": [{"edge": ["home", "road"], "cost": 1}, {"edge": ["home", "road"], "cost": 2}], "paths": [ROAD]},
     INPUT_INVALID),
    ({"costs": COSTS, "paths": [["home", "work"]]}, UNKNOWN_EDGE),
    ({"costs": COSTS, "start": "home", "goal": "moon"}, UNKNOWN_NODE),
    ({"costs": COSTS}, INPUT_INVALID),
    ({"costs": COSTS, "paths": [ROAD], "limit": -2}, INPUT_INVALID),
])
def test_bad_input_is_refused_not_guessed(params: dict, code: str) -> None:
    result = cost(graph=GRAPH, **params)
    assert result.completion_state == "blocked-escalated" and result.code == code and result.answer == {}


def test_g6_invoke_reaches_the_cost_op_inside_the_envelope() -> None:
    params = {"graph": GRAPH, "costs": COSTS, "paths": [FERRY], "start": "home", "goal": "work",
              "request_id": "req-c", "run_id": "run-c"}
    reply = invoke_reply("graph_reasoning", "cost", json.dumps(params))
    assert check_envelope(reply) == [] and reply["ok"] is True, reply.get("error")
    result = reply["result"]
    assert (result["component"], result["op"]) == ("graph_reasoning", "cost")
    assert reply["warning_card"]["code"] == COST_UNKNOWN and result["answer"]["paths"][0]["total"] is None
    assert (result["request_id"], result["run_id"]) == ("req-c", "run-c")


def test_a_person_reaches_unknown_costs_over_the_mcp_server(tmp_path, monkeypatch, declared_mcp_grants) -> None:
    """A cloud client that has granted the sharing scopes (the conftest's real accepting dialog) asks over MCP."""
    pytest.importorskip("fastmcp")
    from fastmcp import Client

    from g6.mcp import build_server

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    params = {"graph": GRAPH, "costs": COSTS, "start": "home", "goal": "work", "limit": 4}

    async def run() -> dict:
        async with Client(build_server()) as session:
            reply = await session.call_tool("g6_invoke", {"component": "graph_reasoning", "op": "cost",
                                                          "params_json": json.dumps(params)})
            return json.loads(next(part.text for part in reply.content if part.type == "text"))

    reply = asyncio.run(run())
    assert reply["ok"] is True and reply["completion_state"] == "qualified-draft", reply
    cheapest = reply["result"]["answer"]["cheapest"]
    assert cheapest["status"] == "unknown" and cheapest["total"] is None and cheapest["limit"] == "unknown"
    assert reply["warning_card"]["code"] == COST_UNKNOWN
    assert "never counted as zero" in reply["warning_card"]["message"]
