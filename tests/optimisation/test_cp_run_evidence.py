# SPDX-License-Identifier: Apache-2.0
"""Installed CP-SAT is separate evidence from an actual solver invocation."""
from __future__ import annotations

import pytest

from g6.optimisation import programmes
from g6.optimisation.envelope import TIME_LIMIT


@pytest.mark.parametrize("build_elapsed", [0.0, 1.0, 2.0])
def test_evidence_records_actual_solver_call(monkeypatch, build_elapsed):
    cp_model = programmes.ortools("ortools.sat.python.cp_model")
    clock, calls = [0.0], []
    ordinary_variable, ordinary_solve = cp_model.CpModel.new_int_var, cp_model.CpSolver.solve

    def build(self, *args, **kwargs):
        result = ordinary_variable(self, *args, **kwargs)
        clock[0] = build_elapsed
        return result

    def observed(self, *args, **kwargs):
        calls.append(clock[0])
        return ordinary_solve(self, *args, **kwargs)

    monkeypatch.setattr(programmes, "monotonic", lambda: clock[0])
    monkeypatch.setattr(cp_model.CpModel, "new_int_var", build)
    monkeypatch.setattr(cp_model.CpSolver, "solve", observed)
    result = programmes.solve_cp({"x": {"lb": 0, "ub": 1}}, time_limit=1.0)
    assert result.evidence[0]["engine_version"]
    assert result.evidence[0]["external_solver_ran"] is bool(calls), result.evidence
    if build_elapsed >= 1.0:
        assert calls == [] and result.code == TIME_LIMIT
        assert result.evidence[0]["kind"] == "optimisation_refusal"
    else:
        assert calls == [0.0] and result.check["passed"]
