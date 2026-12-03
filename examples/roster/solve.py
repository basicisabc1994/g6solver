"""Solve the café through G6 and save its roster and full solver reference."""
from __future__ import annotations

import argparse
import hashlib
import json
from decimal import Decimal
from pathlib import Path

import g6

HERE = Path(__file__).resolve().parent


def build_model(problem):
    days, shifts, staff = problem["days"], problem["shifts"], problem["staff"]
    variables, constraints, costs = {}, [], {}
    hours = problem["hours_per_shift"]
    cap = problem["max_shifts_per_week"]

    def x(p, d, s):
        return f"{p}_{d}_{s}"

    def row(name, terms, **bounds):
        constraints.append({"name": name, "terms": terms, **bounds})

    for p, info in staff.items():
        rate = int(Decimal(str(info["hourly_rate"])) * 100)
        all_shifts = {}
        for d in days:
            daily = {}
            for s in shifts:
                name = x(p, d, s)
                variables[name] = {"lb": 0, "ub": int([d, s] not in info["unavailable"])}
                daily[name] = all_shifts[name] = 1
                costs[name] = rate * hours
            row(f"one_per_day_{p}_{d}", daily, ub=1)
        row(f"weekly_{p}", all_shifts, ub=cap)
        for before, after in zip(days, days[1:]):
            row(f"rest_{p}_{before}", {x(p, before, "evening"): 1, x(p, after, "morning"): 1}, ub=1)
        overtime = f"overtime_hours_{p}"
        variables[overtime] = {"lb": 0, "ub": max(0, cap * hours - info["contract_hours"])}
        row(f"overtime_{p}", {**{n: hours for n in all_shifts}, overtime: -1}, ub=info["contract_hours"])
        premium = Decimal(rate) * (Decimal(problem["overtime_multiplier"]) - 1)
        if premium != int(premium):
            raise ValueError("this model requires whole-cent hourly overtime premiums")
        costs[overtime] = int(premium)
        row(f"largest_{p}", {**all_shifts, "largest": -1}, ub=0)
        row(f"smallest_{p}", {**all_shifts, "smallest": -1}, lb=0)
    variables["largest"] = variables["smallest"] = {"lb": 0, "ub": cap}
    for d in days:
        for s in shifts:
            need = problem["demand"][d][s]
            row(f"cover_{d}_{s}", {x(p, d, s): 1 for p in staff}, lb=need, ub=need)
            row(f"barista_{d}_{s}", {x(p, d, s): 1 for p in staff if staff[p]["barista"]}, lb=1)
    # Spread is in [0, cap], so a one-cent cost improvement always wins.
    objective = {name: cost * (cap + 1) for name, cost in costs.items()}
    objective.update(largest=1, smallest=-1)
    return {"variables": variables, "constraints": constraints, "objective": objective,
            "sense": "minimise", "time_limit": 60}, costs


def solve(problem):
    model, costs = build_model(problem)
    reply = g6.invoke("optimisation", "solve_cp", model)
    if not reply.get("ok"):
        raise RuntimeError(f"G6 refused the solve: {reply}")
    result = reply["result"]
    if not result.get("optimal") or not result.get("check", {}).get("passed"):
        raise RuntimeError(f"No checked optimum: {reply}")
    values = result["solution"]["values"]
    cents = sum(cost * values[name] for name, cost in costs.items())
    roster = [{"day": d, "shift": s, "person": p}
              for d in problem["days"] for s in problem["shifts"] for p in problem["staff"]
              if values[f"{p}_{d}_{s}"] == 1]
    return {"optimal_cost": f"{Decimal(cents) / 100:.2f}",
            "optimal_spread": values["largest"] - values["smallest"], "roster": roster,
            "model_notes": "Integer cents. Minimise (weekly cap + 1) * cost_cents + largest - smallest. "
                           "Spread is bounded by the weekly cap; cost strictly takes priority. "
                           "Overtime hours are lower-bounded by worked hours minus contract; positive premiums "
                           "make this bound tight. Optimality rests on CP-SAT's closed bound, not on the checker. "
                           "A single minimum cost value does not imply a unique roster.",
            "invocation": {"component": "optimisation", "op": "solve_cp", "params": model},
            "g6_reply": reply}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE, help="directory for generated files")
    args = parser.parse_args()
    problem_path = HERE / "problem.json"
    expected = solve(json.loads(problem_path.read_text(encoding="utf-8")))
    expected["problem_sha256"] = hashlib.sha256(problem_path.read_bytes()).hexdigest()
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "expected.json").write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8")
    (args.output / "roster.json").write_text(json.dumps(expected["roster"], indent=2) + "\n", encoding="utf-8")
    print(f"Checked G6 optimum: AUD {expected['optimal_cost']}; fairness spread {expected['optimal_spread']}")


if __name__ == "__main__":
    main()
