# SPDX-License-Identifier: Apache-2.0
"""The ``cost`` op: path totals and the cheapest route over a graph whose edge costs may be unknown.

An edge's cost is a non-negative number, or unknown: given as ``null``, or not given at all. An unknown cost is never
counted as zero and never guessed. A path through an unknown edge has an unknown total; because costs are not
negative, its known edges give a lower bound (``at_least``), and that bound alone decides a limit only when it is
already above it. The cheapest route from ``start`` to ``goal`` lies between two exact sums: the cheapest route with
every unknown edge at its least possible cost, zero (``bounds[0]``), and the cheapest route over known edges only
(``bounds[1]``). It is known only when they meet. Arithmetic is exact (fractions), so a total is the sum the caller's
costs give, not a rounded one.
"""
from __future__ import annotations

import heapq
import itertools
import time
from collections.abc import Mapping
from fractions import Fraction
from typing import Any

from g6.graph_reasoning.envelope import INPUT_INVALID, INPUT_TOO_LARGE, UNKNOWN_EDGE, UNKNOWN_NODE, Refusal, finish
from g6.graph_reasoning.language import MAX_EDGES, MAX_NODES, _json_edge, _json_graph, _json_name, _json_number, show
from g6.graph_reasoning.schema import GraphReasoningResult

#: The most paths one ``cost`` call prices.
MAX_PATHS = 1_000

Edge = tuple[str, str]


def _name(edge: Edge) -> str:
    return f"{edge[0]} -> {edge[1]}"


def _read(graph: Any, costs: Any) -> tuple[set[str], dict[str, list[Edge]], dict[Edge, Fraction | None], set[Edge]]:
    """The nodes, each node's outgoing edges, each edge's cost (``None`` unknown) and the edges given as null."""
    json_nodes, json_edges = _json_graph(graph)
    if not json_edges:
        raise Refusal(INPUT_INVALID, "graph has no edges: give graph={nodes: [...], edges: [[source, target], ...]}")
    nodes = set(json_nodes) | {n for e in json_edges for n in e}
    if len(nodes) > MAX_NODES or len(json_edges) > MAX_EDGES:
        raise Refusal(INPUT_TOO_LARGE, f"at most {MAX_NODES} nodes and {MAX_EDGES} edges are priced in one call")
    known: dict[Edge, Fraction | None] = dict.fromkeys(json_edges)
    out: dict[str, list[Edge]] = {n: [] for n in nodes}
    for edge in known:
        out[edge[0]].append(edge)
    if not isinstance(costs, list):
        raise Refusal(INPUT_INVALID, "costs is a list of {edge: [source, target], cost: number or null}")
    given, nulls = set(), set()
    for i, item in enumerate(costs):
        where = f"costs[{i}]"
        if not isinstance(item, Mapping) or set(item) != {"edge", "cost"}:
            raise Refusal(INPUT_INVALID, f"{where}: a cost is an object with edge [source, target] and cost (a number, "
                                         "or null when unknown)")
        edge = _json_edge(item["edge"], where)
        if edge not in known:
            raise Refusal(UNKNOWN_EDGE, f"{where}: {_name(edge)} is not an edge of the graph")
        if edge in given:
            raise Refusal(INPUT_INVALID, f"{where}: {_name(edge)} has a cost already; give each edge one cost")
        given.add(edge)
        if item["cost"] is None:
            nulls.add(edge)
            continue
        value = _json_number(item["cost"], where)
        if value < 0:
            raise Refusal(INPUT_INVALID, f"{where}: the cost {show(value)} is negative; a cost is at least 0")
        known[edge] = value
    return nodes, out, known, nulls


#: Said wherever a total is unknown, so no reader takes the missing cost for zero.
NEVER_ZERO = "an unknown cost is never counted as zero or guessed"


def _unknown(edges: list[Edge], nulls: set[Edge]) -> str:
    parts = [f"{_name(e)} ({'given as unknown' if e in nulls else 'no cost was given'})" for e in edges]
    return f"{', '.join(parts)} {'has' if len(edges) == 1 else 'have'} no known cost"


def _limit(at_least: Fraction, at_most: Fraction | None, limit: Fraction | None) -> str | None:
    if limit is None:
        return None
    if at_least > limit:
        return "exceeded"
    return "within" if at_most is not None and at_most <= limit else "unknown"


def _price(path: Any, i: int, nodes: set[str], known: dict[Edge, Fraction | None], nulls: set[Edge],
           limit: Fraction | None) -> dict[str, Any]:
    where = f"paths[{i}]"
    if not isinstance(path, list) or len(path) < 2:
        raise Refusal(INPUT_INVALID, f"{where}: a path is a list of at least two node names")
    names = [_json_name(n, f"{where}[{j}]") for j, n in enumerate(path)]
    for name in names:
        if name not in nodes:
            raise Refusal(UNKNOWN_NODE, f"{where}: {name} is not a node of the graph")
    steps = list(itertools.pairwise(names))
    for step in steps:
        if step not in known:
            raise Refusal(UNKNOWN_EDGE, f"{where}: {_name(step)} is not an edge of the graph")
    unknown = [s for s in steps if known[s] is None]
    at_least = sum((known[s] for s in steps if known[s] is not None), Fraction(0))
    total = None if unknown else at_least
    decided = _limit(at_least, total, limit)
    if unknown:
        because = (f"{_unknown(unknown, nulls)}, so the total is unknown ({NEVER_ZERO}); its known edges sum to "
                   f"{show(at_least)}, so it is at least that")
        if decided == "exceeded":
            because += (f", already above the limit {show(limit)}, so the path exceeds it whatever the unknown costs "
                        "are")
    else:
        because = f"every edge's cost is given; they sum to {show(at_least)}"
    return {"path": names, "status": "unknown" if unknown else "known",
            "total": None if total is None else float(total), "at_least": float(at_least),
            "unknown_edges": [list(s) for s in unknown], "limit": decided, "because": because}


def _cheapest(out: dict[str, list[Edge]], known: dict[Edge, Fraction | None], source: str, target: str,
              unknown_at_zero: bool) -> tuple[Fraction, list[str]] | None:
    """Dijkstra over exact costs: every unknown edge at zero, or left out."""
    best: dict[str, Fraction] = {source: Fraction(0)}
    back: dict[str, str] = {}
    order = itertools.count()
    queue: list[tuple[Fraction, int, str]] = [(Fraction(0), next(order), source)]
    done: set[str] = set()
    while queue:
        spent, _, node = heapq.heappop(queue)
        if node in done:
            continue
        done.add(node)
        if node == target:
            path = [node]
            while path[-1] != source:
                path.append(back[path[-1]])
            return spent, path[::-1]
        for edge in out[node]:
            price = known[edge]
            if price is None and not unknown_at_zero:
                continue
            reach = spent + (price or 0)
            if edge[1] not in best or reach < best[edge[1]]:
                best[edge[1]], back[edge[1]] = reach, node
                heapq.heappush(queue, (reach, next(order), edge[1]))
    return None


def _route(out: dict[str, list[Edge]], nodes: set[str], known: dict[Edge, Fraction | None], nulls: set[Edge],
           source: str, target: str, limit: Fraction | None) -> dict[str, Any]:
    for role, name in (("start", source), ("goal", target)):
        if name not in nodes:
            raise Refusal(UNKNOWN_NODE, f"{role} {name} is not a node of the graph")
    low = _cheapest(out, known, source, target, unknown_at_zero=True)
    if low is None:
        return {"from": source, "to": target, "status": "no_path", "total": None, "limit": None,
                "because": f"no route leads from {source} to {target}"}
    high = _cheapest(out, known, source, target, unknown_at_zero=False)
    if high is not None and high[0] == low[0]:
        return {"from": source, "to": target, "status": "known", "path": high[1], "total": float(high[0]),
                "bounds": [float(high[0]), float(high[0])], "limit": _limit(high[0], high[0], limit),
                "because": f"the cheapest route over known costs, {show(high[0])}, is no dearer than any route "
                           "through an unknown edge could be, since costs are not negative"}
    hidden = [e for e in itertools.pairwise(low[1]) if known[e] is None]
    answer: dict[str, Any] = {
        "from": source, "to": target, "status": "unknown", "total": None,
        "bounds": [float(low[0]), None if high is None else float(high[0])],
        "could_be_cheaper": {"path": low[1], "at_least": float(low[0]), "unknown_edges": [list(e) for e in hidden]},
        "limit": _limit(low[0], None if high is None else high[0], limit),
    }
    because = (f"the cheapest total is unknown ({NEVER_ZERO}): a route through "
               f"{', '.join(_name(e) for e in hidden)} costs at least {show(low[0])}, and {_unknown(hidden, nulls)}")
    if high is None:
        because += f"; no route of known costs alone reaches {target}"
    else:
        answer["best_known"] = {"path": high[1], "total": float(high[0])}
        because += f"; the cheapest route of known costs alone costs {show(high[0])}"
    answer["because"] = because + "."
    return answer


def cost(*, graph: Mapping[str, Any] | None = None, costs: list[Mapping[str, Any]] | None = None,
         paths: list[list[str]] | None = None, start: str = "", goal: str = "", limit: float | None = None,
         request_id: str = "", run_id: str = "") -> GraphReasoningResult:
    """Each of ``paths`` priced, and the cheapest route from ``start`` to ``goal``, with unknown costs kept
    unknown. A refusal (an edge not in the graph, a negative cost, nothing asked) is ``blocked-escalated``."""
    started = time.perf_counter()
    state: dict[str, Any] = {}
    try:
        nodes, out, known, nulls = _read(graph or {}, costs or [])
        state["model"] = {"nodes": len(nodes), "edges": len(known),
                          "unknown_costs": sum(1 for v in known.values() if v is None)}
        bound = None if limit is None else _json_number(limit, "limit")
        if bound is not None and bound < 0:
            raise Refusal(INPUT_INVALID, f"limit {show(bound)} is negative; a limit is at least 0")
        if bool(start) != bool(goal):
            raise Refusal(INPUT_INVALID, "give both start and goal for the cheapest route, or neither")
        if not paths and not start:
            raise Refusal(INPUT_INVALID, "nothing to price: give paths (lists of nodes), or start and goal")
        if paths is not None and (not isinstance(paths, list) or len(paths) > MAX_PATHS):
            raise Refusal(INPUT_INVALID, f"paths is a list of at most {MAX_PATHS} paths")
        answer: dict[str, Any] = {}
        if paths:
            answer["paths"] = [_price(p, i, nodes, known, nulls, bound) for i, p in enumerate(paths)]
        if start:
            answer["cheapest"] = _route(out, nodes, known, nulls, start, goal, bound)
        state["answer"] = answer
    except Refusal as refusal:
        state |= {"code": refusal.code, "reason": refusal.reason}
    return finish("cost", elapsed_s=round(time.perf_counter() - started, 6), request_id=request_id, run_id=run_id,
                  **state)


__all__ = ["MAX_PATHS", "NEVER_ZERO", "cost"]
