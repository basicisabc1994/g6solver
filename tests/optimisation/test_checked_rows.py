# SPDX-License-Identifier: Apache-2.0
"""Named rows appear in checked evidence only when their activity was evaluated."""
from __future__ import annotations

import pytest

from g6.optimisation import checks
from g6.optimisation.schema import CpProblem


@pytest.mark.parametrize("kind", ["cp", "mip"])
@pytest.mark.parametrize("value", [None, 0.5, 2, 0, 1])
def test_checked_rows_follow_evaluation(kind, value):
    problem = CpProblem.model_validate({
        "variables": {"x": {"lb": 0, "ub": 1, "integer": True}},
        "constraints": [{"name": "coverage", "terms": {"x": 1}, "lb": 1},
                        {"terms": {"x": 1}, "ub": 1}],
    })
    values = {} if value is None else {"x": value}
    result = (checks.check_cp(problem, values, None) if kind == "cp"
              else checks.check_mip(problem, values, 0.0))
    evaluated = value in (0, 1)
    assert result.passed is (value == 1), result.failures
    for i in range(len(problem.constraints)):
        assert (problem.label(i) in result.checked) is evaluated, result.checked
    if value == 0:
        assert any(problem.label(0) in failure for failure in result.failures)
    if value == 0.5:
        assert any("integer" in failure for failure in result.failures)
