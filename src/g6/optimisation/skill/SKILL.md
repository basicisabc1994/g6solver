---
name: g6-optimisation
description: Use when you are about to make a weekly staff roster or propose a schedule, allocation, assignment, route, flow, packing or production plan that must keep stated rules, call a plan the best, cheapest or fastest, or tune a non-linear formula's inputs by trial and error, and the numbers come from your own working rather than a solver.
---

# G6 optimisation

Solves declarative models with OR-Tools in process; checks answers in pure Python. SciPy searches non-linear
objectives over bounded inputs; these answers are re-evaluated and never called globally optimal.

## When to use it

- A roster, timetable, route or allocation must respect hard rules.
- A draft claims "optimal", "cheapest", "minimal" or "fastest".
- You need LP shadow prices or reduced costs, or a bounded non-linear search.

## When not to use it

- Logical satisfiability or counterexamples: `formal`; symbolic formulas: `algebra`.
- Action permission: `action_gating`; G6 call-plan structure: `g6.navigator.check_plan`.

## Ops

Copy inputs from **Examples** or `examples.<op>` in `g6_invoke("optimisation", "help", "{}")`. Adapt values and
JSON-serialize into `params_json`. The selector reuses these examples; tests run each against the schema and solver.

- `solve_lp`: GLOP linear programme; duals show optimality, least-violation duals infeasibility, a feasible point
  and improving ray unboundedness. If G6 cannot confirm a solver claim, the reply says so.
- `solve_mip`: a mixed-integer programme on SCIP; the answer checked, with the solver's bound and gap.
- `solve_cp`: a constraint model on CP-SAT (integer variables with finite bounds, linear constraints, `all_different`
  groups, an optional objective), checked exactly.
- `solve_knapsack`: most valuable items fitting capacities, multiple weight dimensions.
- `solve_job_shop`: ordered tasks, no machine overlaps; minimise makespan.
- `solve_assignment`: least-cost row/column pairing; `null` forbids a pair; residual-network certificate.
- `solve_max_flow`: source-to-sink flow; equal-capacity cut proves maximality.
- `solve_min_cost_flow`: meet supplies/demands at least cost; residual-network certificate.
- `solve_routing`: visit every node once; optional capacities and time windows; no optimality proof.
- `minimise`: local `L-BFGS-B`, `Nelder-Mead` or `Powell`, from multiple `starts` (`x0` first, others seeded).
- `global_search`: differential evolution, including integers, or a Python-registered `backend`; best point found.

## Reading the result

Linear expressions map variables to coefficients; constraints carry `name`, `terms`, `lb`/`ub`; arcs carry `from`,
`to`, `capacity`, `cost`. `sense` is `minimise` or `maximise`;
`time_limit` is at most 60 seconds. The reply gives `objective`, `solution`, `optimal`, `bound`, `gap`, `certificate`
and `check` (what was checked and any failures).

- `qualified-draft`, `G6_E_OPTIM_SOLVER_ANSWER`: passed the check; never `verified`.
- `qualified-draft`, `G6_E_OPTIM_NOT_PROVEN_OPTIMAL`: feasible and checked, but not proven best; the card names the
  gap, or says there is no bound.
- `blocked-escalated`: `G6_E_OPTIM_INFEASIBLE` and `G6_E_OPTIM_UNBOUNDED` (integer proofs rest on the solver),
  `G6_E_OPTIM_TIME_LIMIT` with no answer, `G6_E_OPTIM_CERTIFICATE_REFUTED` (the check contradicted the solver),
  `G6_E_OPTIM_MODEL_INVALID`.

A draft's code is on `warning_card.code`; the result's own `code` is empty unless it is blocked.

For non-linear ops, finite bounds are required (`lb` defaults to 0). `expression` is a JSON tree, never code: a number,
variable name, or `[operation, argument, ...]` with `+`, `*`, `min`, `max`,
`-`, `/`, `^`, `neg`, `abs`, `sqrt`, `exp`, `log`, `sin`, `cos`, `tan`, `tanh`, `atan`, and `["table", [c0, c1,
...], i]` for an integer choice; at most 2,000 nodes, 50 deep, 50 variables. G6 checks values and bounds; `minimise`
also checks projected gradients and neighbours. `max_evaluations` defaults to 20,000; `solution.converged` and
`evidence[0].search` report progress.

- `qualified-draft`: `G6_E_OPTIM_LOCAL_OPTIMUM` (a local minimum; the card says whether the starts disagreed),
  `G6_E_OPTIM_BEST_FOUND` (the best point a global search found, converged by its own test) or
  `G6_E_OPTIM_NOT_CONVERGED` (not shown to be a minimum: stopped early, or a better point beside it).
- `blocked-escalated`: `G6_E_OPTIM_INPUT_INVALID` (an expression outside the language, a missing bound),
  `G6_E_OPTIM_INPUT_TOO_LARGE`, `G6_E_OPTIM_CERTIFICATE_REFUTED` (the search misreported its value, or left the box),
  `G6_E_OPTIM_NO_SOLUTION`, `G6_E_OPTIM_SCIPY_UNAVAILABLE`.

## Alone and composed

MCP: `g6_invoke("optimisation", "solve_lp", params_json)`. Python: import solving functions from `g6.optimisation`.
`register_backend(name, run)` adds a re-checked `global_search` backend.

Composed:

- For infeasible CP models, read `certificate.infeasibility`: the assumption core, fresh subset solve and each
  single-removal solve. These checks still trust CP-SAT. MIP clashes are not named here; use `solve_cp` when applicable.
- Give `coding_agent_gate.verify_answer` the reply as `log` evidence (caller-declared); gate outward actions with
  `action_gating`.

## Failure modes it catches

- `rule_breaking_plan`: checks bounds, constraints, capacities, conservation, scheduling and routing rules encoded
  in the submitted model. A violation blocks with `G6_E_OPTIM_CERTIFICATE_REFUTED`.
- `unproven_optimum`: names the certificate or solver bound and gap; feasible answers without proof retain
  `G6_E_OPTIM_NOT_PROVEN_OPTIMAL`.
- `wrong_optimiser`: local answers stay local; multiple starts expose different minima, limits expose incomplete
  searches, and re-evaluation catches misreported values.

## Blind spots

- Omitted rules and incorrect coefficients are not detected. Integer proofs trust the solver; continuous checks
  use scaled tolerances. A timeout with no answer is blocked.
- No stochastic models or sensitivity analysis beyond duals/reduced costs. Non-linear searches support bounds
  only; differential evolution can converge locally. Gradients use finite differences, neighbours are sampled;
  nonsmooth minima rely on SciPy's success flag.

## What it needs

- `pip install "g6[optim] @ git+https://github.com/basicisabc1994/g6solver"` for OR-Tools, imported only when an op runs. Without it solving ops are
  `blocked-escalated` with `G6_E_OPTIM_SOLVER_UNAVAILABLE` and the install line.
- `pip install "g6[optim-nonlinear] @ git+https://github.com/basicisabc1994/g6solver"` for SciPy, used by `minimise` and `global_search`; without it they are
  `blocked-escalated` with `G6_E_OPTIM_SCIPY_UNAVAILABLE` and the install line.
- No outside program. No op runs code, writes a file or reaches the network, so none is sensitive.

## Examples

```g6-example op=solve_lp
{"variables": {"doors": {}, "windows": {}}, "constraints": [{"name": "plant1", "terms": {"doors": 1}, "ub": 4}, {"name": "plant2", "terms": {"windows": 2}, "ub": 12}, {"name": "plant3", "terms": {"doors": 3, "windows": 2}, "ub": 18}], "objective": {"doors": 3, "windows": 5}, "sense": "maximise"}
```

`objective` is 36 with 2 doors and 6 windows, `optimal` is true, and `certificate.duals` with `check.certificate`
`duals` show it without trusting the solver.

```g6-example op=solve_mip
{"variables": {"x": {"lb": 0, "ub": 2, "integer": true}}, "constraints": [{"name": "coverage", "terms": {"x": 1}, "lb": 1}], "objective": {"x": 3}, "sense": "minimise"}
```

```g6-example op=solve_cp
{"variables": {"x": {"lb": 0, "ub": 2, "integer": true}}, "constraints": [{"name": "coverage", "terms": {"x": 1}, "lb": 1}], "objective": {"x": 3}, "sense": "minimise"}
```

Both return x = 1, objective 3. Feasibility and the objective are checked; optimality rests on SCIP or CP-SAT,
respectively: "proved optimal by the solver (SCIP), gap 0" or "proved optimal by the solver (CP-SAT), gap 0". Report
the solver's `bound` and `gap` too. For an LP report the dual certificate G6 checked. Keep `completion_state` as
returned; do not replace it with a blanket "verified".

```g6-example op=solve_knapsack
{"values": [3, 4], "weights": [2, 3], "capacities": [3]}
```

```g6-example op=solve_job_shop
{"jobs": [[{"machine": "oven", "duration": 2}], [{"machine": "oven", "duration": 1}]]}
```

```g6-example op=solve_assignment
{"costs": [[1, 3], [4, 2]]}
```

```g6-example op=solve_max_flow
{"arcs": [{"from": "a", "to": "b", "capacity": 3}], "source": "a", "sink": "b"}
```

```g6-example op=solve_min_cost_flow
{"arcs": [{"from": "a", "to": "b", "capacity": 3, "cost": 2}], "supplies": {"a": 3, "b": -3}}
```

```g6-example op=solve_routing
{"distances": [[0, 2, 9, 10], [2, 0, 6, 4], [9, 6, 0, 8], [10, 4, 8, 0]], "time_limit": 1}
```

A route that visits every node once, checked, but `qualified-draft` with `G6_E_OPTIM_NOT_PROVEN_OPTIMAL`: the routing
library gives no bound, so the reply says a better route may exist.

```g6-example op=minimise
{"variables": {"x": {"lb": -2, "ub": 2}}, "expression": ["+", ["^", ["-", ["^", "x", 2], 1], 2], ["*", 0.3, "x"]], "x0": {"x": 1.0}, "starts": 6, "seed": 3}
```

Two wells: the start at `x0` finds the shallow one near 0.96, other starts the deeper one near -1.04. The reply is
`G6_E_OPTIM_LOCAL_OPTIMUM` at x near -1.04, and its card says the starts found 2 different minima.

```g6-example op=global_search
{"variables": {"a": {"ub": 10, "integer": true}, "b": {"ub": 10, "integer": true}}, "expression": ["+", ["^", ["-", ["*", "a", "b"], 12], 2], ["^", ["-", ["+", "a", "b"], 7], 2]]}
```

Two whole numbers whose product is 12 and sum is 7: 3 and 4, objective 0, `G6_E_OPTIM_BEST_FOUND`.

### Weekly staff roster

Five people, seven ordered shifts, two people per shift. Binary `x_p_s` assigns person p to shift s. Named rules
encode coverage, maximum shifts, no back-to-back and availability (person 0 unavailable on shift 0). `ot_p` counts
shifts above two regular shifts: `sum(x_p_s) - ot_p <= 2`; positive costs make overtime exact at an optimum.
Substitute real availability, regular allowances and overtime costs (here 1..5 units/shift). Include the preceding
week's boundary shift if needed.

This builds the same documented `variables` mapping and `terms`/`lb`/`ub` rows used above, with no new input shape:

```python
# weekly-roster
people, shifts = range(5), range(7)
variables = {f"x_{p}_{s}": {"lb": 0, "ub": 1, "integer": True} for p in people for s in shifts}
variables.update({f"ot_{p}": {"lb": 0, "ub": 5, "integer": True} for p in people})
rules = [{"name": f"coverage_{s}", "terms": {f"x_{p}_{s}": 1 for p in people}, "lb": 2, "ub": 2}
         for s in shifts]
for p in people:
    work = {f"x_{p}_{s}": 1 for s in shifts}
    rules.append({"name": f"max_shifts_{p}", "terms": work, "ub": 5})
    rules.extend({"name": f"no_back_to_back_{p}_{s}", "terms": {f"x_{p}_{s}": 1, f"x_{p}_{s+1}": 1}, "ub": 1}
                 for s in range(6))
    rules.append({"name": f"overtime_{p}", "terms": {**work, f"ot_{p}": -1}, "ub": 2})
rules.append({"name": "availability_0_0", "terms": {"x_0_0": 1}, "lb": 0, "ub": 0})
roster = {"variables": variables, "constraints": rules, "objective": {f"ot_{p}": p + 1 for p in people},
          "sense": "minimise"}
```

Send `json.dumps(roster)` to `g6_invoke("optimisation", "solve_cp", params_json)` (or `solve_mip`). From
`solution.values`, list each shift's people with `x_p_s == 1`. Hand over that roster, every named `check.checked`
rule, `objective`, and `warning_card.message` with `bound`/`gap`. Retain "not proven optimal" when applicable.
For a fixed assignment use `g6.optimisation.checks.check_cp(CpProblem.model_validate(roster), values, objective,
bound)` (`CpProblem` from `g6.optimisation.schema`); `failures` names broken rules.

An impossible Monday: both people are needed, but Alice is unavailable.

```python
# impossible-roster
impossible = {
    "variables": {"alice": {"lb": 0, "ub": 1}, "bob": {"lb": 0, "ub": 1}},
    "constraints": [
        {"name": "coverage_monday", "terms": {"alice": 1, "bob": 1}, "lb": 2},
        {"name": "availability_monday", "terms": {"alice": 1}, "ub": 0},
    ],
}
```

Send `json.dumps(impossible)` to `solve_cp`. Report: "These rules cannot all hold together: coverage_monday,
availability_monday; relax one." Say (a) a fresh solve checked this set alone with variable bounds is infeasible;
(b) it is minimal only if removing each rule made it feasible. Keep the solver's own infeasibility claim separate.
The initial solve and explanation share `time_limit`; report partial results and unfinished checks verbatim.
Unnamed rows use zero-based `constraint[index]`; all-different groups use `all_different[index]` and are included
explicitly in the tested set. Prefer names as above.

## The four open problems

- **Learning signals.** Labelled codes and check evidence; no run-ledger recording here.
- **Evaluators the model cannot influence.** Pure-Python checks; callers supply models, never checks; no model calls.
- **Transfer by failure mode.** Certificates apply across instances; cross-task catch rates unmeasured.
- **Enough held-out cases.** Catch/false-alarm rates unmeasured; `g6.metaharness` can evaluate repeated workflows.
