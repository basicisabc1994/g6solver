# SPDX-License-Identifier: Apache-2.0
"""CP-SAT must retain the caller's deadline across hand-off and construction."""
from __future__ import annotations

import pytest

from g6.optimisation import programmes
from g6.optimisation.schema import CpProblem


def _problem():
    return CpProblem.model_validate({
        "variables": {"x": {"lb": 0, "ub": 1}},
        "constraints": [{"name": "coverage", "terms": {"x": 1}, "lb": 1},
                        {"name": "availability", "terms": {"x": 1}, "ub": 0}],
    })


@pytest.mark.parametrize("delay", [0.0, 0.25, 1.0, 2.0])
@pytest.mark.parametrize("explanation", [False, True])
def test_deadline_survives_solver_handoff(monkeypatch, delay, explanation):
    cp_model = programmes.ortools("ortools.sat.python.cp_model")
    clock, starts, budgets = [0.0], [], []
    ordinary_cp_sat, ordinary_solve = programmes._cp_sat, cp_model.CpSolver.solve

    def handoff(*args, **kwargs):
        clock[0] = delay
        return ordinary_cp_sat(*args, **kwargs)

    def observed(self, *args, **kwargs):
        starts.append(clock[0])
        budgets.append(self.parameters.max_time_in_seconds)
        return ordinary_solve(self, *args, **kwargs)

    monkeypatch.setattr(programmes, "monotonic", lambda: clock[0])
    monkeypatch.setattr(programmes, "_cp_sat", handoff)
    monkeypatch.setattr(cp_model.CpSolver, "solve", observed)
    result = (programmes._cp_infeasibility(_problem(), deadline=1.0) if explanation
              else programmes._constraint(_problem(), seconds=1.0))
    assert all(start < 1.0 for start in starts), f"solver started at {starts} with deadline 1.0"
    assert all(budget <= 1.0 - start for budget, start in zip(budgets, starts)), budgets
    if delay >= 1.0:
        assert not starts
        if explanation:
            assert result["time_limit_reached"] and result["unfinished"]
            assert not result["minimal"] and not result["subset_infeasible"]
        else:
            assert result["code"] == programmes.TIME_LIMIT
    else:
        assert len(starts) == (4 if explanation else 5)
        clash = result if explanation else result["certificate"]["infeasibility"]
        assert clash["minimal"] and clash["subset_infeasible"] and not clash["unfinished"]
