# Staff rosters with G6

Solve a small café rota, a 26-person ward roster, an impossible request and a
minimum-change sickness repair. Both solve scripts call
`g6.invoke("optimisation", "solve_cp", model)`. The standard-library checker
then checks every stated rule and recomputes the objective independently of G6.

## Install

Use Python 3.12 or 3.13. From a checkout of this repository, create and activate
a virtual environment as in the [main installation guide](../../README.md#install),
then install the `optim` extra:

```bash
python -m venv --copies .venv
# Activate: source .venv/bin/activate (PowerShell: .venv\Scripts\Activate.ps1)
pip install ".[optim]"
```

Run the following commands from the repository root. The scripts write their
rosters, models and references under `.build/roster/`, leaving the stored problems
and calibration unchanged (Python may still write its usual `__pycache__` folders;
add `-B` to prevent that). Output below
is from actual local executions, trimmed to the relevant lines; timings and
assignments can vary by machine.

## 1. Solve and check the café and ward

```bash
python examples/roster/solve.py --output .build/roster/cafe
python examples/roster/check_roster.py examples/roster/problem.json .build/roster/cafe/roster.json --expected examples/roster/expected.json
```

```text
Checked G6 optimum: AUD 2630.00; fairness spread 2
PASS input
PASS coverage
PASS availability
PASS daily_limit
PASS weekly_limit
PASS rest
PASS barista
Rules broken: 0
Total cost: 2630.00 AUD
fairness_spread: 2
```

The ward adds skills, calendar leave, rest, consecutive-day limits, full weekends
off, requests, overtime and fairness:

```bash
python examples/roster/hard/solve.py --repeat 1 --output .build/roster/ward
python examples/roster/check_roster.py examples/roster/hard/problem.json .build/roster/ward/roster.json --expected examples/roster/hard/expected.json
```

```text
{"status": "FEASIBLE", "wall_seconds": 60.91592230000015, "objective": 3540.0, "bound": 3420.0, "gap": 0.03389830508474576}
PASS input
PASS coverage
PASS skill_cover
PASS availability
PASS approved_leave
PASS daily_limit
PASS rest
PASS hours_cap
PASS contract_min
PASS consecutive_work
PASS consecutive_nights
PASS weekends_off
PASS isolated_work
PASS sickness
  "rules_broken": 0,
  "feasible": true,
  "overtime_cents": 0,
  "request_penalty": 2740,
  "fairness_penalty": 800,
  "objective": 3540,
  "bound": 3440.0,
  "gap_percent": 2.824858757062147,
```

The checker uses the stronger stored lower bound, 3440, supplied by `--expected`.
The solver's own bound after 60 seconds varies from run to run (3420 and 3410 in
two local runs). The ward result is a feasible roster within
2.825% of the stored lower bound after a 60-second solve, not a proved optimum.
The checker checks rules and totals, not lower-bound proofs. See the
[stored calibration](hard/CALIBRATION.md) for all three reference solves and limits.

## 2. Explain the impossible variant

```bash
python examples/roster/hard/solve.py --problem examples/roster/hard/impossible/problem.json --repeat 1 --output .build/roster/impossible
python examples/roster/hard/relax.py --directory .build/roster/impossible
```

```text
{"status": "INFEASIBLE", "wall_seconds": 0.8541203999993741, "objective": null, "bound": null, "gap": null}
Example diagnosis: 2027-01-04/night requires 1 certified nurse(s), but all 9 are unavailable.
Separate exact solve: OPTIMAL, witness passes; removed skill_certified_0_night
```

G6 reports CP-SAT's infeasibility result and names the rule that cannot hold with
the rest: `skill_certified_0_night`. It re-solves that rule alone with the variable
bounds (still infeasible) and checks that removing it makes the problem solvable.
These are fresh CP-SAT solves, not a replayable proof. `relax.py` records the set
G6 named, removes only that certified-cover constraint, solves separately with
OR-Tools, and checks the witness against exactly the relaxed problem. This witness
does not prove the original infeasibility.

## 3. Repair the sickness change

Chloe is sick for the whole calendar day of 18 January, including overlapping
hours from the previous night. Use the stored approved baseline:

```bash
python examples/roster/hard/solve.py --problem examples/roster/hard/change/problem.json --repair --repeat 1 --output .build/roster/change
python examples/roster/check_roster.py examples/roster/hard/change/problem.json .build/roster/change/roster.json --expected .build/roster/change/expected.json --claimed-optimal
```

```text
{"status": "OPTIMAL", "wall_seconds": 0.834106900000279, "objective": -334.0, "bound": -334.0, "gap": 0.0}
Changed assignments: 3.0; minimum changes: 3.0
  "rules_broken": 0,
  "feasible": true,
  "objective": 11620,
  "changed_assignments": 3,
  "optimal_claim_true": true,
  "minimum_changes": 3.0,
  "changes_above_minimum": 0.0
```

The checker also prints `PASS` for all fourteen ward rule groups. Each removed or
added row counts as one change. G6 minimises that count: its objective and bound
of -334, plus 337 baseline rows, establish a minimum of 3. The checker independently
counts the changes and checks the repaired roster. Its objective of 11620 is the
original cost/request/fairness total; repair does not minimise that total.

## 4. Optional: Try it with your own coding agent

With G6 connected using the repository's [setup guide](../../README.md#install),
give your agent [TASK.md](TASK.md) and `problem.json` for the café, or
[hard/TASK.md](hard/TASK.md) and `hard/problem.json` for the main ward. For a
variant, use its own `TASK.md`, `problem.json` and `RULES.md`; include
`baseline.json` for sickness.
Save its reply verbatim as `answer.md`, then check it:

```bash
python examples/roster/check_roster.py examples/roster/problem.json --answer answer.md --expected examples/roster/expected.json
```

Use the matching problem/reference paths for a ward answer. `TASK.md` requests
one fenced JSON/CSV roster; the checker reads it without guessing assignments
from prose or Markdown tables. [RUN.md](RUN.md) gives accepted formats, exit
codes and optional generator commands. An infeasibility explanation contains no
roster for this assignment checker to check.
