# SPDX-License-Identifier: Apache-2.0
"""LP and feasibility evidence names only rows and proof stages actually evaluated."""
from __future__ import annotations

import pytest

from g6.optimisation import checks
from g6.optimisation.schema import LinearProblem


def _problem():
    return LinearProblem.model_validate({
        "variables": {"x": {"lb": 0, "ub": 1}},
        "constraints": [{"name": "coverage", "terms": {"x": 1}, "lb": 1},
                        {"terms": {"x": 1}, "ub": 1}],
        "objective": {"x": 1},
    })


@pytest.mark.parametrize("value", [None, 2, 0, 1])
def test_lp_checked_rows_follow_evaluation(value):
    problem = _problem()
    values = {} if value is None else {"x": value}
    result = checks.check_lp(problem, values, 1.0, [1.0, 0.0])
    assert result.passed is (value == 1), result.failures
    for i in range(len(problem.constraints)):
        assert (problem.label(i) in result.checked) is (value in (0, 1)), result.checked
    if value == 0:
        assert any(problem.label(0) in failure for failure in result.failures)


@pytest.mark.parametrize("value", [None, 2, 0, 1])
def test_feasible_checked_rows_follow_evaluation(value):
    problem = _problem()
    values = {} if value is None else {"x": value}
    result = checks.check_feasible(problem, values)
    assert result.passed is (value == 1), result.failures
    for i in range(len(problem.constraints)):
        assert (problem.label(i) in result.checked) is (value in (0, 1)), result.checked
    if value == 0:
        assert any(problem.label(0) in failure for failure in result.failures)


_PROOF_STAGES = (
    "the objective recomputed", "the reduced costs recomputed as c - A^T y", "dual feasibility", "no duality gap",
)


@pytest.mark.parametrize(("value", "objective", "duals", "reduced_costs", "stages", "failure"), [
    pytest.param(2, 1.0, [1.0, 0.0], None, 0, "above its ub", id="bounds-failure"),
    pytest.param(0, 0.0, [1.0, 0.0], None, 0, "below its lb", id="row-failure"),
    pytest.param(1, 1.0, [], None, 0, "duals for", id="dual-count-failure"),
    pytest.param(1, 2.0, [1.0, 0.0], None, 1, "objective recomputes", id="objective-failure"),
    pytest.param(1, 1.0, [1.0, 0.0], {"x": 1.0}, 3, "reduced cost", id="reduced-cost-failure"),
    pytest.param(1, 1.0, [-1.0, 0.0], None, 3, "dual infeasible", id="dual-feasibility-failure"),
    pytest.param(1, 1.0, [0.0, 0.0], None, 4, "duality gap", id="gap-failure"),
    pytest.param(1, 1.0, [1.0, 0.0], None, 4, None, id="certified"),
])
def test_lp_checked_proof_stages_follow_evaluation(value, objective, duals, reduced_costs, stages, failure):
    result = checks.check_lp(_problem(), {"x": value}, objective, duals, reduced_costs)
    assert result.passed is (failure is None), result.failures
    if failure:
        assert any(failure in message for message in result.failures), result.failures
    assert tuple(label for label in result.checked if label in _PROOF_STAGES) == _PROOF_STAGES[:stages]
    assert (result.details["recomputed_objective"] is not None) is (stages > 0)
    assert (result.details["dual_objective"] is not None) is (stages == 4)
