# SPDX-License-Identifier: Apache-2.0
"""Linear programmes on GLOP and mixed-integer programmes on SCIP, both through OR-Tools' MathOpt, and constraint models
on CP-SAT; each answer checked by :mod:`g6.optimisation.checks` before it is reported.

MathOpt rather than the older ``pywraplp`` interface: through ``pywraplp``, GLOP's presolve reported an unbounded
programme as INFEASIBLE, while MathOpt says it cannot tell (``INFEASIBLE_OR_UNBOUNDED``). Either way G6 decides: when
GLOP finds no optimum, G6 solves the least-violation programme and checks its duals (infeasible), or checks a feasible
point and an improving ray (unbounded). A linear optimum is checked against its duals; an integer optimum's
feasibility and objective are checked, and its optimality rests on the solver's bound, reported with the gap.
"""
from __future__ import annotations

import math
from datetime import timedelta
from time import monotonic
from typing import Any

from g6.optimisation import checks
from g6.optimisation.engine import DEFAULT_TIME_LIMIT_S, at_most, ortools, parse, run, version
from g6.optimisation.engine import time_limit as _seconds
from g6.optimisation.envelope import (
    CERTIFICATE_REFUTED,
    INFEASIBLE,
    INFEASIBLE_OR_UNBOUNDED,
    INPUT_INVALID,
    MODEL_INVALID,
    NO_SOLUTION,
    SOLVER_ERROR,
    TIME_LIMIT,
    UNBOUNDED,
    Refusal,
)
from g6.optimisation.schema import CpProblem, LinearProblem, OptimResult

MAX_VARIABLES = 5_000
MAX_CONSTRAINTS = 5_000
MAX_NONZEROS = 100_000
GLOP = "OR-Tools GLOP (through MathOpt)"
SCIP = "OR-Tools SCIP (through MathOpt)"
CP_SAT = "OR-Tools CP-SAT"
_NO_OPTIMUM = ("INFEASIBLE", "UNBOUNDED", "INFEASIBLE_OR_UNBOUNDED")


def _sized(problem: LinearProblem, seconds: float) -> dict[str, Any]:
    nonzeros = sum(len(row.terms) for row in problem.constraints)
    at_most(len(problem.variables), MAX_VARIABLES, "variables")
    at_most(len(problem.constraints), MAX_CONSTRAINTS, "constraints")
    at_most(nonzeros, MAX_NONZEROS, "nonzero coefficients")
    return {"variables": len(problem.variables), "constraints": len(problem.constraints), "nonzeros": nonzeros,
            "integer_variables": sum(v.integer for v in problem.variables.values()), "sense": problem.sense,
            "time_limit_s": seconds}


def _inf(bound: float | None, side: int) -> float:
    return side * math.inf if bound is None else bound


def _mathopt(problem: LinearProblem, solver: str, seconds: float) -> dict[str, Any]:
    """One MathOpt solve: the termination, the bounds, the values and (for GLOP) the duals and reduced costs."""
    mathopt = ortools("ortools.math_opt.python.mathopt")
    model = mathopt.Model(name="g6")
    var = {name: model.add_variable(lb=_inf(v.lb, -1), ub=_inf(v.ub, 1), is_integer=v.integer, name=name)
           for name, v in problem.variables.items()}
    rows = []
    for i, row in enumerate(problem.constraints):
        constraint = model.add_linear_constraint(lb=_inf(row.lb, -1), ub=_inf(row.ub, 1), name=row.name or f"c{i}")
        for name, coefficient in row.terms.items():
            constraint.set_coefficient(var[name], coefficient)
        rows.append(constraint)
    model.objective.is_maximize = problem.maximise
    for name, coefficient in problem.objective.items():
        model.objective.set_linear_coefficient(var[name], coefficient)
    result = mathopt.solve(model, getattr(mathopt.SolverType, solver),
                           params=mathopt.SolveParameters(time_limit=timedelta(seconds=seconds)))
    termination = result.termination
    raw: dict[str, Any] = {"status": termination.reason.name, "limit": termination.limit.name if termination.limit
                           else "", "detail": termination.detail, "bound": termination.objective_bounds.dual_bound}
    if result.has_primal_feasible_solution():
        values = result.variable_values()
        raw |= {"values": {name: float(values[v]) for name, v in var.items()},
                "objective": float(result.objective_value())}
    if solver == "GLOP" and result.has_dual_feasible_solution():
        duals, reduced = result.dual_values(), result.reduced_costs()
        raw |= {"duals": [float(duals[r]) for r in rows],
                "reduced_costs": {name: float(reduced[v]) for name, v in var.items()}}
    return raw


def _no_answer(raw: dict[str, Any], engine: str) -> dict[str, Any]:
    """The outcome of a solve that ended with no answer to check and no claim about feasibility."""
    status = raw["status"]
    if status in ("NO_SOLUTION_FOUND", "UNKNOWN") and raw.get("limit", "TIME") == "TIME":
        return {"code": TIME_LIMIT, "reason": f"{engine} stopped at the time limit with no answer ({status}); that is "
                                              "not a proof that none exists"}
    if status == "NO_SOLUTION_FOUND":
        return {"code": NO_SOLUTION, "reason": f"{engine} stopped ({raw.get('limit')}) with no answer; that is not a "
                                               "proof that none exists"}
    return {"code": SOLVER_ERROR, "reason": f"{engine} ended with {status}: {raw.get('detail', '')}".strip(": ")}


def _classify(problem: LinearProblem, said: str, seconds: float) -> dict[str, Any]:
    """GLOP found no optimum (``said``). Decide, with certificates G6 checks, whether ``problem`` is infeasible or
    unbounded; when neither can be shown, report the solver's word as its own, uncertified."""
    note = "" if said in ("INFEASIBLE", "UNBOUNDED") else f" (the solver said {said})"
    least = _mathopt(checks.elastic(problem), "GLOP", seconds)
    claimed = {"INFEASIBLE": INFEASIBLE, "UNBOUNDED": UNBOUNDED}.get(said, INFEASIBLE_OR_UNBOUNDED)
    uncertified = {"code": claimed, "reason": f"GLOP reported {said}, and G6 could not confirm it with a check of "
                                              "its own"}
    if least["status"] != "OPTIMAL" or "duals" not in least:
        return uncertified
    infeasible = checks.check_infeasible(problem, least["values"], least["objective"], least["duals"])
    if infeasible.passed:
        return {"code": INFEASIBLE, "check": infeasible,
                "reason": f"no point meets every constraint: the least total violation is "
                          f"{infeasible.details['least_violation']:g}, shown by the duals of the least-violation "
                          f"programme, which G6 checked{note}"}
    point = {name: least["values"][f"x:{name}"] for name in problem.variables}
    if not checks.check_feasible(problem, point).passed:
        return uncertified
    ray = _mathopt(checks.ray_problem(problem), "GLOP", seconds)
    if ray["status"] == "OPTIMAL" and "values" in ray:
        unbounded = checks.check_unbounded(problem, point, ray["values"])
        if unbounded.passed:
            side = "upper" if problem.maximise else "lower"
            return {"code": UNBOUNDED, "check": unbounded,
                    "certificate": {"feasible_point": point, "ray": ray["values"]},
                    "reason": f"the objective has no {side} limit: G6 checked a feasible point and a direction that "
                              f"keeps every constraint while the objective improves without end{note}"}
    return {"code": CERTIFICATE_REFUTED, "certificate": {"feasible_point": point},
            "reason": f"GLOP reported {said}, but G6 found a feasible point and no improving ray, so an optimum exists"}


def _linear(problem: LinearProblem, seconds: float) -> dict[str, Any]:
    if any(v.integer for v in problem.variables.values()):
        raise Refusal(INPUT_INVALID, "solve_lp solves continuous programmes and would drop integrality; use "
                                     "solve_mip for integer variables")
    summary = _sized(problem, seconds)
    raw = _mathopt(problem, "GLOP", seconds)
    out: dict[str, Any] = {"engine_version": version(), "status": raw["status"], "problem": summary}
    if raw["status"] in _NO_OPTIMUM:
        return out | _classify(problem, raw["status"], seconds)
    if "values" not in raw:
        return out | _no_answer(raw, "GLOP")
    values, objective, bound = raw["values"], raw["objective"], raw.get("bound")
    answer = {"objective": objective, "bound": bound, "solution": {"values": values}}
    if raw["status"] == "OPTIMAL" and "duals" in raw:
        check = checks.check_lp(problem, values, objective, raw["duals"], raw.get("reduced_costs"))
        return out | answer | {"optimal": True, "check": check,
                               "certificate": {"duals": raw["duals"], "reduced_costs": raw.get("reduced_costs", {})}}
    # No duals to certify it (or no optimum claimed): the answer is checked, and any optimality rests on the bound.
    optimal = raw["status"] == "OPTIMAL" and _gap_closed(objective, bound)
    return out | answer | {"optimal": optimal, "check": checks.check_mip(problem, values, objective, bound)}


def _gap_closed(objective: float, bound: float | None) -> bool:
    return bound is not None and math.isfinite(bound) and abs(objective - bound) <= checks.OPTIMALITY_TOL * max(
        1.0, abs(objective))


def _integer(problem: LinearProblem, seconds: float) -> dict[str, Any]:
    summary = _sized(problem, seconds)
    raw = _mathopt(problem, "GSCIP", seconds)
    out: dict[str, Any] = {"engine_version": version(), "status": raw["status"], "problem": summary}
    status = raw["status"]
    if status == "INFEASIBLE":
        return out | {"code": INFEASIBLE, "reason": "SCIP reports that no point meets every constraint (its proof, "
                                                    "which G6 does not re-check). The clash is not named for MIP "
                                                    "in this version; use solve_cp for integer models with finite "
                                                    "bounds and integer coefficients to name clashing rules."}
    if status == "UNBOUNDED":
        return out | {"code": UNBOUNDED, "reason": "SCIP reports that the objective improves without end (its "
                                                   "proof, which G6 does not re-check)"}
    if status == "INFEASIBLE_OR_UNBOUNDED":
        return out | {"code": INFEASIBLE_OR_UNBOUNDED,
                      "reason": "SCIP could not tell whether the model is infeasible or unbounded"}
    if "values" not in raw:
        return out | _no_answer(raw, "SCIP")
    values = {name: float(round(x)) if problem.variables[name].integer and abs(x - round(x)) <= checks.INTEGRALITY_TOL
              else x for name, x in raw["values"].items()}
    objective, bound = raw["objective"], raw.get("bound")
    check = checks.check_mip(problem, values, objective, bound)
    optimal = status == "OPTIMAL" and _gap_closed(objective, bound)
    return out | {"objective": objective, "bound": bound, "solution": {"values": values}, "optimal": optimal,
                  "check": check}


def _cp_sat(problem: CpProblem, seconds: float, *, assumptions: bool = False,
            deadline: float | None = None) -> dict[str, Any]:
    """One CP-SAT solve: the status, the values, the objective and the bound."""
    started = monotonic()
    if deadline is None:
        deadline = started + seconds
    cp_model = ortools("ortools.sat.python.cp_model")
    model = cp_model.CpModel()
    var = {name: model.new_int_var(math.ceil(v.lb), math.floor(v.ub), name) for name, v in problem.variables.items()}

    def linear(terms: dict[str, float]) -> Any:
        names = list(terms)
        return cp_model.LinearExpr.weighted_sum([var[n] for n in names], [int(terms[n]) for n in names])

    literals = {}
    for i, row in enumerate(problem.constraints):
        guard = model.new_bool_var(f"rule_{i}") if assumptions else None
        if guard is not None:
            model.add_assumption(guard)
            literals[guard.index] = i
        expression = linear(row.terms)
        if row.lb is not None:
            lower = model.add(expression >= math.ceil(row.lb))
            if guard is not None:
                lower.only_enforce_if(guard)
        if row.ub is not None:
            upper = model.add(expression <= math.floor(row.ub))
            if guard is not None:
                upper.only_enforce_if(guard)
    for group in problem.all_different:
        model.add_all_different([var[n] for n in group])
    if problem.objective:
        (model.maximize if problem.maximise else model.minimize)(linear(problem.objective))
    solver = cp_model.CpSolver()
    remaining = deadline - monotonic()
    if remaining <= 0:
        return {"status": "UNKNOWN", "limit": "TIME", "solver_ran": False}
    solver.parameters.max_time_in_seconds = remaining
    if assumptions:
        solver.parameters.num_search_workers = 1
    status = solver.solve(model)
    raw: dict[str, Any] = {"status": solver.status_name(status), "solver_ran": True}
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raw["values"] = {name: int(solver.value(v)) for name, v in var.items()}
        if problem.objective:
            raw |= {"objective": float(solver.objective_value), "bound": float(solver.best_objective_bound)}
    elif status == cp_model.MODEL_INVALID:
        raw["detail"] = model.validate()
    elif status == cp_model.INFEASIBLE and assumptions:
        raw["core"] = [literals[index] for index in solver.sufficient_assumptions_for_infeasibility()]
    return raw


def _cp_infeasibility(problem: CpProblem, deadline: float) -> dict[str, Any]:
    """A sufficient core, then fresh satisfaction solves of only that set and each single removal.

    All-different cannot be guarded in CP-SAT. Keep its groups during extraction, explicitly report all of them
    alongside the extracted rows, and include them in every subsequent check. Objectives never enter these solves.
    These are solver checks, not independent proof certificates or the pure-Python assignment checker.
    """
    explanation: dict[str, Any] = {
        "constraints": [], "core_status": "NOT_RUN", "subset_status": "NOT_RUN", "subset_infeasible": False,
        "removals": [], "minimal": False, "unfinished": [], "time_limit_reached": False,
    }

    def solve(subset: CpProblem, *, assumptions: bool = False) -> dict[str, Any]:
        remaining = deadline - monotonic()
        if remaining <= 0:
            explanation["time_limit_reached"] = True
            return {"status": "NOT_RUN"}
        raw = _cp_sat(subset, remaining, assumptions=assumptions, deadline=deadline)
        if raw["status"] == "UNKNOWN":
            explanation["time_limit_reached"] = True
        return raw

    satisfaction = problem.model_copy(update={"objective": {}})
    core = solve(satisfaction, assumptions=True)
    explanation["core_status"] = core["status"]
    if core["status"] != "INFEASIBLE" or "core" not in core:
        explanation["unfinished"] = ["assumption core extraction", "fresh subset infeasibility check",
                                     "all single-removal checks"]
        return explanation
    members = [{"kind": "constraint", "index": i, "name": problem.constraints[i].name or f"constraint[{i}]"}
               for i in core["core"]]
    members += [{"kind": "all_different", "index": i, "name": f"all_different[{i}]"}
                for i in range(len(problem.all_different))]
    explanation["constraints"] = members

    def subset(items: list[dict[str, Any]]) -> CpProblem:
        return satisfaction.model_copy(update={
            "constraints": [problem.constraints[m["index"]] for m in items if m["kind"] == "constraint"],
            "all_different": [problem.all_different[m["index"]] for m in items if m["kind"] == "all_different"],
        })

    checked = solve(subset(members))
    explanation["subset_status"] = checked["status"]
    explanation["subset_infeasible"] = checked["status"] == "INFEASIBLE"
    if not explanation["subset_infeasible"]:
        explanation["unfinished"] = ["fresh subset infeasibility check", "all single-removal checks"]
        return explanation
    for i, member in enumerate(members):
        trial = solve(subset(members[:i] + members[i + 1:]))
        if trial["status"] == "NOT_RUN":
            explanation["unfinished"].extend(f"removal of {m['name']}" for m in members[i:])
            break
        explanation["removals"].append({"constraint": member, "status": trial["status"]})
        if trial["status"] not in ("OPTIMAL", "FEASIBLE", "INFEASIBLE"):
            explanation["unfinished"].append(f"removal of {member['name']} ({trial['status']})")
    explanation["minimal"] = (len(explanation["removals"]) == len(members)
                              and all(r["status"] in ("OPTIMAL", "FEASIBLE") for r in explanation["removals"]))
    return explanation


def _cp_conflict_reason(explanation: dict[str, Any]) -> str:
    reason = "CP-SAT reports INFEASIBLE (the solver's own proof, which G6 does not independently re-derive). "
    names = ", ".join(m["name"] for m in explanation["constraints"])
    if explanation["subset_infeasible"]:
        reason += f"These rules cannot all hold together: {names}; relax one. "
        reason += "(a) A fresh solve of this set alone with variable bounds was INFEASIBLE. "
    else:
        reason += f"Candidate clashing rules: {names or 'not yet named'}. "
        reason += "(a) This set alone with variable bounds was not shown infeasible by a fresh solve "
        reason += f"({explanation['subset_status']}). "
    if explanation["minimal"]:
        reason += "(b) minimal: removing each member made the set feasible in a fresh solve within the time limit."
    else:
        reason += "(b) not shown minimal: not every single removal was shown feasible within the time limit."
    if explanation["unfinished"]:
        why = "time limit reached; " if explanation["time_limit_reached"] else ""
        reason += f" Explanation partial: {why}unfinished: {', '.join(explanation['unfinished'])}."
    return reason


def _constraint(problem: CpProblem, seconds: float) -> dict[str, Any]:
    deadline = monotonic() + seconds
    summary = _sized(problem, seconds) | {"all_different": len(problem.all_different)}
    at_most(sum(len(g) for g in problem.all_different), MAX_VARIABLES, "variables across all_different groups")
    for name, v in problem.variables.items():
        if math.ceil(v.lb) > math.floor(v.ub):
            raise Refusal(INFEASIBLE, f"no integer lies within the bounds of {name!r} ([{v.lb:g}, {v.ub:g}])")
    raw = _cp_sat(problem, max(0.0, deadline - monotonic()), deadline=deadline)
    out: dict[str, Any] = {"engine_version": version(), "status": raw["status"], "problem": summary,
                           "external_solver_ran": raw["solver_ran"]}
    status = raw["status"]
    if status == "INFEASIBLE":
        explanation = _cp_infeasibility(problem, deadline)
        return out | {"code": INFEASIBLE, "reason": _cp_conflict_reason(explanation),
                      "certificate": {"infeasibility": explanation}}
    if status == "MODEL_INVALID":
        return out | {"code": MODEL_INVALID, "reason": f"CP-SAT rejected the model: {raw.get('detail', '')}"}
    if "values" not in raw:
        return out | _no_answer(raw, "CP-SAT")
    objective, bound = raw.get("objective"), raw.get("bound")
    check = checks.check_cp(problem, raw["values"], objective, bound)
    optimal = None if not problem.objective else status == "OPTIMAL" and _gap_closed(objective, bound)
    return out | {"objective": objective, "bound": bound, "solution": {"values": raw["values"]}, "optimal": optimal,
                  "check": check}


def solve_lp(variables: dict[str, Any], constraints: list[Any] = (), objective: dict[str, float] | None = None,
             sense: str = "minimise", *, time_limit: float = DEFAULT_TIME_LIMIT_S, request_id: str = "",
             run_id: str = "") -> OptimResult:
    """A linear programme on GLOP: an optimum whose duals bound every feasible point's objective at the answer's, or
    infeasibility or unboundedness shown by a check G6 runs."""
    data = {"variables": variables, "constraints": list(constraints), "objective": objective or {}, "sense": sense}
    return run("solve_lp", GLOP, lambda: _linear(parse(LinearProblem, data), _seconds(time_limit)),
               request_id=request_id, run_id=run_id)


def solve_mip(variables: dict[str, Any], constraints: list[Any] = (), objective: dict[str, float] | None = None,
              sense: str = "minimise", *, time_limit: float = DEFAULT_TIME_LIMIT_S, request_id: str = "",
              run_id: str = "") -> OptimResult:
    """A mixed-integer programme on SCIP: a checked answer with the solver's bound and gap."""
    data = {"variables": variables, "constraints": list(constraints), "objective": objective or {}, "sense": sense}
    return run("solve_mip", SCIP, lambda: _integer(parse(LinearProblem, data), _seconds(time_limit)),
               request_id=request_id, run_id=run_id)


def solve_cp(variables: dict[str, Any], constraints: list[Any] = (), objective: dict[str, float] | None = None,
             sense: str = "minimise", *, all_different: list[list[str]] = (), time_limit: float = DEFAULT_TIME_LIMIT_S,
             request_id: str = "", run_id: str = "") -> OptimResult:
    """A constraint model on CP-SAT: integer variables, linear constraints, all-different groups, an optional linear
    objective; checked exactly."""
    data = {"variables": variables, "constraints": list(constraints), "objective": objective or {}, "sense": sense,
            "all_different": [list(g) for g in all_different]}
    return run("solve_cp", CP_SAT, lambda: _constraint(parse(CpProblem, data), _seconds(time_limit)),
               request_id=request_id, run_id=run_id)


__all__ = ["CP_SAT", "GLOP", "MAX_CONSTRAINTS", "MAX_NONZEROS", "MAX_VARIABLES", "SCIP", "solve_cp", "solve_lp",
           "solve_mip"]
