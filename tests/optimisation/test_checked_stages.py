# SPDX-License-Identifier: Apache-2.0
"""Skipped checker stages must never appear as evidence; failed evaluations still do."""
from __future__ import annotations

import pytest

from g6.optimisation import checks
from g6.optimisation.schema import (
    AssignmentProblem,
    CpProblem,
    JobShopProblem,
    KnapsackProblem,
    LinearProblem,
    MaxFlowProblem,
    MinCostFlowProblem,
    RoutingProblem,
)


def _linear():
    return LinearProblem.model_validate({
        "variables": {"x": {"ub": 1, "integer": True}},
        "constraints": [{"name": "coverage", "terms": {"x": 1}, "lb": 1}],
        "objective": {"x": 1},
    })


@pytest.mark.parametrize("value", [None, 0.5, 2, 0, 1])
def test_feasible_stages_stop_after_variable_validation(value):
    result = checks.check_feasible(_linear(), {} if value is None else {"x": value})
    expected = ["the variable within its bounds and integer where declared"]
    if value in (0, 1):
        expected += ["constraint 'coverage'"]
    assert result.checked == tuple(expected)
    assert result.passed is (value == 1)


@pytest.mark.parametrize("kind", ["cp", "mip"])
@pytest.mark.parametrize("case", ["missing", "fractional", "bounds", "row", "group", "objective", "bound", "full"])
def test_integer_stages_follow_actual_execution(kind, case):
    problem = CpProblem.model_validate({
        "variables": {"x": {"ub": 1, "integer": True}, "y": {"ub": 1, "integer": True}},
        "constraints": [{"name": "coverage", "terms": {"x": 1}, "lb": 1}],
        "all_different": [["x", "y"]], "objective": {"x": 1},
    })
    values = {"x": 1, "y": 0}
    if case == "missing":
        values.pop("x")
    elif case in ("fractional", "bounds", "row"):
        values["x"] = {"fractional": 0.5, "bounds": 2, "row": 0}[case]
    elif case == "group":
        values["y"] = 1
    result = (checks.check_cp if kind == "cp" else checks.check_mip)(
        problem, values, 2 if case == "objective" else 1, 2 if case == "bound" else 1)
    expected = ["each of the 2 variables an integer within its bounds" if kind == "cp" else
                "each of the 2 variables within its bounds and integer where declared"]
    if case not in ("missing", "fractional", "bounds"):
        expected += ["constraint 'coverage'"]
        if kind == "cp":
            expected += ["the all-different group"]
        if kind == "cp" or case != "row":
            expected += ["the objective recomputed", "the bound on the right side of the answer"]
    assert result.checked == tuple(expected)
    assert result.passed is (case == "full" or kind == "mip" and case == "group")


@pytest.mark.parametrize("kind", ["cp", "mip"])
@pytest.mark.parametrize(("objective", "bound"), [(1, None), (1, float("nan")), (None, 1)])
def test_missing_bound_inputs_do_not_claim_a_bound_comparison(kind, objective, bound):
    problem = CpProblem.model_validate({"variables": {"x": {"ub": 1}}, "objective": {"x": 1}})
    result = (checks.check_cp if kind == "cp" else checks.check_mip)(problem, {"x": 1}, objective, bound)
    variable = "the variable an integer within its bounds" if kind == "cp" else "the variable within its bounds"
    assert result.checked == (variable, "the objective recomputed")
    assert result.passed is (objective is not None)


@pytest.mark.parametrize(("value", "objective", "duals", "reduced", "stages", "passed"), [
    (None, 1, [1], None, 0, False),
    (2, 1, [1], None, 0, False),
    (0, 0, [1], None, 0, False),
    (1, 1, [], None, 0, False),
    (1, 2, [1], None, 1, False),
    (1, 1, [1], {"x": 1}, 3, False),
    (1, 1, [-1], None, 3, False),
    (1, 1, [0], None, 4, False),
    (1, 1, [1], None, 4, True),
])
def test_lp_stages_stop_at_each_proof_gate(value, objective, duals, reduced, stages, passed):
    result = checks.check_lp(_linear(), {} if value is None else {"x": value}, objective, duals, reduced)
    expected = ["the variable within its bounds and integer where declared"]
    if value in (0, 1):
        expected += ["constraint 'coverage'"]
    expected += ["the objective recomputed", "the reduced costs recomputed as c - A^T y",
                 "dual feasibility", "no duality gap"][:stages]
    assert result.checked == tuple(expected)
    assert result.passed is passed


@pytest.mark.parametrize(("case", "expected"), [
    ("variable", ()), ("row", ()), ("dual-count", ()), ("objective", ()), ("dual", ()),
    ("gap", ("the least-violation programme's optimum, bounded from below by its duals",)),
    ("tolerance", ("the least-violation programme's optimum, bounded from below by its duals",
                   "a total violation above the tolerance")),
    ("full", ("the least-violation programme's optimum, bounded from below by its duals",
              "a total violation above the tolerance")),
])
def test_infeasible_stages_follow_inner_proof_and_tolerance_gate(case, expected):
    problem = LinearProblem.model_validate({
        "variables": {"x": {"ub": 0}},
        "constraints": [{"terms": {"x": 1}, "lb": 0 if case == "tolerance" else 1}],
    })
    values = {"x:x": 0, "over:0": 0, "under:0": 0 if case in ("row", "tolerance") else 1}
    if case == "variable":
        values.pop("x:x")
    objective = 0 if case in ("row", "tolerance") else 2 if case == "objective" else 1
    duals = [] if case == "dual-count" else [-1] if case == "dual" else [0] if case in ("gap", "tolerance") else [1]
    result = checks.check_infeasible(problem, values, objective, duals)
    assert result.checked == expected
    assert result.passed is (case == "full")


@pytest.mark.parametrize("kind", ["ray", "unbounded"])
@pytest.mark.parametrize("case", ["point", "bounds", "row", "gain", "full"])
def test_ray_and_unbounded_evaluate_all_their_independent_stages(kind, case):
    problem = LinearProblem.model_validate({
        "variables": {"x": {}, "y": {}},
        "constraints": [{"terms": {"x": 1, "y": -1}, "ub": 0}],
        "objective": {"x": 1}, "sense": "maximise",
    })
    direction = {"x": -1, "y": -1} if case == "bounds" else {"x": 1, "y": 0} if case == "row" else {
        "x": 0, "y": 0} if case == "gain" else {"x": 1, "y": 1}
    point = {"x": -1, "y": 0} if case == "point" else {"x": 0, "y": 0}
    result = (checks.check_ray(problem, direction) if kind == "ray" else
              checks.check_unbounded(problem, point, direction))
    expected = (["a feasible point"] if kind == "unbounded" else []) + [
        "the ray keeps every bound", "the ray keeps every constraint", "the ray improves the objective"]
    assert result.checked == tuple(expected)
    assert result.passed is (case == "full" or kind == "ray" and case == "point")


@pytest.mark.parametrize("chosen", [[2], [0, 0], [0, 1], [0]])
def test_knapsack_skips_capacity_and_value_only_for_invalid_items(chosen):
    problem = KnapsackProblem(values=[3, 4], weights=[[1, 2], [2, 1]], capacities=[2, 2])
    result = checks.check_knapsack(problem, chosen, 3)
    assert result.checked == (() if chosen in ([2], [0, 0]) else
                              ("each of the 2 capacities", "the value recomputed"))
    assert result.passed is (chosen == [0])


@pytest.mark.parametrize("starts", [[], [[0, 1]], [[-1]], [[0]]])
def test_job_shop_shape_exit_skips_all_schedule_stages(starts):
    problem = JobShopProblem(jobs=[[{"machine": "m", "duration": 1}]])
    result = checks.check_job_shop(problem, starts, 1, 1)
    expected = (("the schedule's shape",) if starts in ([], [[0, 1]]) else
                ("each job's tasks in order", "no machine running two tasks at once", "the makespan recomputed"))
    assert result.checked == expected
    assert result.passed is (starts == [[0]])


@pytest.mark.parametrize("pairs", [[(2, 0)], [(0, 0), (0, 1)], [(0, 0)], [(0, 1), (1, 0)], [(0, 0), (1, 1)]])
def test_assignment_validation_exits_skip_cost_and_residual_network(pairs):
    problem = AssignmentProblem(costs=[[1, None], [2, 1]])
    result = checks.check_assignment(problem, pairs, 2)
    expected = ["no row or column assigned twice, only allowed pairs"]
    if pairs == [(0, 0), (1, 1)]:
        expected += ["the cost recomputed", "no negative cycle in the residual network"]
    assert result.checked == tuple(expected)
    assert result.passed is (len(expected) == 3)


@pytest.mark.parametrize("kind", ["max", "min"])
@pytest.mark.parametrize("flows", [[], [2], [0.5], [0], [1]])
def test_flow_shape_and_capacity_gates_skip_only_dependent_stages(kind, flows):
    arc = {"from": "s", "to": "t", "capacity": 1, "cost": 2}
    if kind == "max":
        result = checks.check_max_flow(MaxFlowProblem(source="s", sink="t", arcs=[arc]), flows, 1, ["s"])
    else:
        result = checks.check_min_cost_flow(MinCostFlowProblem(supplies={"s": 1, "t": -1}, arcs=[arc]), flows, 2)
    expected = ["each arc's flow within its capacity"] if flows else []
    if flows in ([0], [1]):
        expected += (["conservation at every node", "the flow's value"] if kind == "max" else
                     ["every supply and demand met", "the cost recomputed", "no negative cycle in the residual network"])
    if kind == "max":
        expected += ["a cut whose capacity equals the flow"]
    assert result.checked == tuple(expected)
    assert result.passed is (flows == [1])


@pytest.mark.parametrize("case", ["count", "depot", "customer", "visits", "load", "window", "distance", "full"])
def test_routes_skip_unevaluated_load_window_and_distance_stages(case):
    problem = RoutingProblem.model_validate({
        "distances": [[0, 1], [1, 0]], "demands": [0, 1], "capacities": [0 if case == "load" else 1],
        "time_windows": [[0, 10], [0, 0 if case == "window" else 10]],
    })
    routes = {"count": [], "depot": [[1, 0]], "customer": [[0, 2, 0]], "visits": [[0, 0]]}.get(case, [[0, 1, 0]])
    result = checks.check_routes(problem, routes, 3 if case == "distance" else 2)
    if case == "count":
        expected = {"one route per vehicle"}
    else:
        expected = {"one route per vehicle from and back to the depot", "every node visited exactly once"}
        if case not in ("depot", "customer"):
            expected |= {"each vehicle's load within its capacity", "the earliest arrival at each node within its window"}
        if case in ("distance", "full"):
            expected.add("the distance recomputed")
    assert set(result.checked) == expected
    assert len(result.checked) == len(expected)
    assert result.passed is (case == "full")


@pytest.mark.parametrize("bad_route", [0, 1])
def test_partial_routes_do_not_claim_every_vehicle_load_or_window_was_checked(bad_route):
    problem = RoutingProblem.model_validate({
        "distances": [[0, 1], [1, 0]], "vehicles": 2, "demands": [0, 1], "capacities": [1, 1],
        "time_windows": [[0, 10], [0, 10]],
    })
    routes = [[0, 1, 0], [0, 0]]
    routes[bad_route] = [1, 0]
    result = checks.check_routes(problem, routes, 2)
    assert set(result.checked) == {"one route per vehicle from and back to the depot", "every node visited exactly once"}
    assert not result.passed
