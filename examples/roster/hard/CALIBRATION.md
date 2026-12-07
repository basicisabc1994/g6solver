# Stored ward calibration, seed 401

Generate with `generate.py --seed 401`, then `solve.py --repeat 3`. The stored
calibration used OR-Tools 9.15.6755, Python 3.12.11, Windows; interpreter and
platform strings are in `expected.json`. These are local CP-SAT calls through
G6, with no model/provider request. Search workers use G6's default policy;
there is no worker or search-seed setting here. Results and timings vary by machine.

The problem has 26 staff (16 seniors, 9 certified), 28 days, 84 shifts and minimum
coverage of 336 assignments. Skills overlap. Each person has contract and minimum
hours, availability, approved leave and eight soft requests. Rest, leave and
weekends use actual hour intervals, including Friday-night overlap. The stored
best roster has 337 assignments because coverage is a minimum.

|Repeat|G6 end-to-end seconds|Solver-stage seconds|Status|Objective|Lower bound|Gap %|
|---|---:|---:|---|---:|---:|---:|
|1|61.077746|60.825857|FEASIBLE|3550|3410|3.943662|
|2|60.339709|60.315429|FEASIBLE|3540|3410|3.672316|
|3|60.387272|60.357865|FEASIBLE|3540|3440|2.824859|

Every call set `time_limit=60`, G6's `MAX_TIME_LIMIT_S`. Construction, extraction
and checks make elapsed time slightly greater than that search limit. The shared
machine had other processes; this is not an isolated performance benchmark.
The ward result is a feasible roster within 2.825% of the stored lower bound after
a 60-second solve, not a proved optimum. That gap is not a guarantee for future solves.

Best stored original-objective bound: 3440. Best feasible objective: 3540,
comprising 0 overtime cents, 2740 request penalties and 800 fairness penalties
(6 maximum nights, 2 maximum weekends touched). Gap is
`(objective - bound) / max(1, abs(objective))`. The independent domain checker
recomputes all fourteen rule groups and these totals from assignments.

Full G6 replies, warning cards, model checks and rosters remain in `calibration.json`
and `expected.json`; the declarative model is `model.json`. The completion state
is `qualified-draft`. Bounds and infeasibility rely on CP-SAT's assertion about
that model. The domain checker establishes neither lower bounds nor general
infeasibility.

`calibration-history.json` retains superseded exploratory solves that used leave
on shift-start dates. The current problem instead excludes every shift overlapping
calendar leave. No current bound or result is taken from those earlier solves.

## Model size and coding-agent use

- 2524 variables, 4850 constraints, 36786 nonzero coefficients.
- G6 limits: 5000 variables, 5000 constraints, 100000 nonzeros.
- `STRUCTURAL_LIMIT`: 100000 items per relevant list/mapping; names fit the
  200-character limit. Coefficients and bounds are finite integers.
- Compact model JSON: 727582 UTF-8 bytes before newline translation.

An agent can read the smaller problem data and build the declarative model in
Python, then call `g6.invoke("optimisation", "solve_cp", model)`. The equivalent
MCP call is `g6_invoke(component="optimisation", op="solve_cp",
params_json=json.dumps(model))`. Client transport/context limits are not
established by this local calibration; prefer a short Python script for this
model size. This example makes no claim about a particular coding-agent client.

## Impossible and sickness references

The impossible problem's first night needs a certified nurse, while all nine
certified nurses are unavailable for that shift. G6 returns `blocked-escalated`,
`G6_E_OPTIM_INFEASIBLE`, `INFEASIBLE`. It preserves CP-SAT's infeasibility assertion
and names the clashing set, `skill_certified_0_night`: a fresh solve of that rule alone
with the variable bounds was infeasible, and removing it made the problem feasible
(`minimal: true`). These are fresh CP-SAT solves, not a replayable proof log.
`relax.py` records that set, removes only `skill_certified_0_night` and runs a
separate exact OR-Tools feasibility solve. The stored result is `OPTIMAL` in
0.268792 seconds, and its witness passes every remaining domain rule. This
checks feasibility after exactly that relaxation, not the original infeasibility.

For sickness, Chloe is off on 2027-01-18, including overlapping hours from the
previous night. The stored baseline has 337 rows. The repair objective and bound
are both -334; adding the constant 337 gives 3 changes, the minimum. The stored
solve took 0.974631 seconds end to end. The independent checker counts those
changes and checks all rules. Its original objective, 11620, is descriptive:
repair minimises changes with no secondary cost objective. Original and repair
bounds are retained separately.
