"""Solve the ward through G6; the independent checker recomputes its rules and objective."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import platform
import sys
import time
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def build_model(p, *, repair=False):
    days, shifts, staff, rules = (p[k] for k in ("days", "shifts", "staff", "rules"))
    variables, constraints, objective = {}, [], {}

    def var(name, ub=1):
        variables[name] = {"lb": 0, "ub": ub}
        return name

    def row(name, terms, **bounds):
        constraints.append({"name": name, "terms": terms, **bounds})

    def x(n, i, s):
        return f"x{n}_{i}_{s[0]}"

    for n, (person, info) in enumerate(staff.items()):
        for i, d in enumerate(days):
            for s in shifts:
                touched = {d}
                if shifts[s]["start"] + shifts[s]["hours"] > 24:
                    touched.add((date.fromisoformat(d) + timedelta(days=1)).isoformat())
                sick = p.get("sickness", {})
                available = (not touched.intersection(info["leave"]) and [d, s] not in info["unavailable"]
                             and not (sick.get("person") == person and sick.get("day") in touched))
                var(x(n, i, s), int(available))
        hours = {x(n, i, s): shifts[s]["hours"] for i in range(len(days)) for s in shifts}
        row(f"hours_{n}", hours, lb=info["minimum_hours"], ub=rules["max_hours"])
        ot = var(f"ot{n}", rules["max_hours"])
        row(f"overtime_{n}", {**hours, ot: -1}, ub=info["contract_hours"])
        objective[ot] = info["overtime_cents_per_hour"]
        for i in range(len(days)):
            row(f"daily_{n}_{i}", {x(n, i, s): 1 for s in shifts}, ub=1)
            if i + 1 < len(days):
                for after, details in shifts.items():
                    blocked = [s for s, before in shifts.items()
                               if 24 + details["start"] - before["start"] - before["hours"] < rules["rest_hours"]]
                    if blocked:
                        row(f"rest_{n}_{i}_{after}", {**{x(n, i, s): 1 for s in blocked}, x(n, i + 1, after): 1}, ub=1)
            cap = rules["max_work_days"]
            if i + cap < len(days):
                row(f"consecutive_{n}_{i}", {x(n, j, s): 1 for j in range(i, i + cap + 1) for s in shifts}, ub=cap)
            cap = rules["max_nights"]
            if i + cap < len(days):
                row(f"nights_{n}_{i}", {x(n, j, "night"): 1 for j in range(i, i + cap + 1)}, ub=cap)
            if rules["no_isolated"]:
                terms = {x(n, i, s): 1 for s in shifts}
                for j in [i - 1, i + 1]:
                    if 0 <= j < len(days):
                        terms.update({x(n, j, s): -1 for s in shifts})
                row(f"isolated_{n}_{i}", terms, ub=0)
        # Integer OR for any shift overlapping a weekend, including Friday night.
        weekend_vars = {}
        for w, saturday in enumerate(i for i, d in enumerate(days) if date.fromisoformat(d).weekday() == 5):
            weekend = var(f"w{n}_{w}")
            weekend_vars[weekend] = 1
            touched = {x(n, j, s): 1 for j in [saturday - 1, saturday, saturday + 1]
                       if 0 <= j < len(days) for s in shifts
                       if j != saturday - 1 or shifts[s]["start"] + shifts[s]["hours"] > 24}
            row(f"weekend_on_{n}_{w}", {**touched, weekend: -len(touched)}, ub=0)
            row(f"weekend_off_{n}_{w}", {**touched, weekend: -1}, lb=0)
        row(f"weekends_{n}", weekend_vars, ub=len(weekend_vars) - rules["weekends_off"])
        row(f"fair_nights_{n}", {**{x(n, i, "night"): 1 for i in range(len(days))}, "max_nights": -1}, ub=0)
        row(f"fair_weekends_{n}", {**weekend_vars, "max_weekends": -1}, ub=0)
    var("max_nights", len(days))
    var("max_weekends", 4)
    objective.update(max_nights=p["fairness"]["night_weight"], max_weekends=p["fairness"]["weekend_weight"])
    for i, d in enumerate(days):
        for s in shifts:
            need = p["cover"][d][s]
            row(f"cover_{i}_{s}", {x(n, i, s): 1 for n in range(len(staff))}, lb=need["total"])
            for skill, count in need["skills"].items():
                row(f"skill_{skill}_{i}_{s}", {x(n, i, s): 1 for n, info in enumerate(staff.values()) if skill in info["skills"]}, lb=count)
    for k, request in enumerate(p["requests"]):
        n, i = list(staff).index(request["person"]), days.index(request["day"])
        penalty = var(f"r{k}")
        if request["shift"] == "off":
            row(f"request_{k}", {**{x(n, i, s): 1 for s in shifts}, penalty: -1}, ub=0)
        else:
            row(f"request_{k}", {x(n, i, request["shift"]): 1, penalty: 1}, lb=1)
        objective[penalty] = request["penalty"]
    if repair:
        baseline = {(r["day"], r["shift"], r["person"]) for r in p["baseline"]}
        # Actual differences = |baseline| + this linear objective (negative for kept rows).
        objective = {x(n, i, s): -1 if (d, s, person) in baseline else 1
                     for n, person in enumerate(staff) for i, d in enumerate(days) for s in shifts}
    model = {"variables": variables, "constraints": constraints, "objective": objective, "sense": "minimise", "time_limit": 60}
    if len(variables) > 5000 or len(constraints) > 5000 or sum(len(c["terms"]) for c in constraints) > 100000:
        raise ValueError("model exceeds G6 solving limits")
    return model


def extract(p, reply):
    values = reply.get("result", {}).get("solution", {}).get("values", {})
    return [{"day": d, "shift": s, "person": person}
            for i, d in enumerate(p["days"]) for s in p["shifts"] for n, person in enumerate(p["staff"])
            if values.get(f"x{n}_{i}_{s[0]}") == 1]


def invoke(p, model):
    import g6
    start = time.perf_counter()
    reply = g6.invoke("optimisation", "solve_cp", model)
    wall = time.perf_counter() - start
    result = reply.get("result", {})
    # No bypass/retry after refusal; caller saves and stops the affected operation.
    roster = extract(p, reply)
    return {"wall_seconds": wall, "objective": result.get("objective"), "bound": result.get("bound"),
            "gap": result.get("check", {}).get("details", {}).get("relative_gap"),
            "reply": reply, "roster": roster}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--problem", type=Path, default=HERE / "problem.json")
    parser.add_argument("--repeat", type=int, choices=[1, 2, 3], default=3)
    parser.add_argument("--repair", action="store_true")
    parser.add_argument("--output", type=Path, help="directory for generated files (default: beside problem)")
    args = parser.parse_args()
    p = json.loads(args.problem.read_text(encoding="utf-8"))
    model = build_model(p, repair=args.repair)
    output = args.output if args.output is not None else args.problem.parent
    output.mkdir(parents=True, exist_ok=True)
    if args.output is not None:
        (output / "problem.json").write_bytes(args.problem.read_bytes())
    (output / "model.json").write_text(json.dumps(model, separators=(",", ":")) + "\n", encoding="utf-8")
    checker = module("ward_check", HERE.parent / "hard_check.py")
    runs = []
    for _ in range(args.repeat):
        run = invoke(p, model)
        if run["roster"]:
            report = checker.check(p, run["roster"])
            if not report["feasible"]:
                raise RuntimeError(f"Independent checker disagrees: {report}")
            if not args.repair and report["objective"] != run["objective"]:
                raise RuntimeError("model objective disagrees with independent objective")
            run["independent"] = report
            run["gap"] = (run["objective"] - run["bound"]) / max(1, abs(run["objective"]))
        runs.append(run)
        (output / "calibration.json").write_text(json.dumps(runs, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": run["reply"].get("result", {}).get("status"),
                          **{k: run[k] for k in ("wall_seconds", "objective", "bound", "gap")}}), flush=True)
        if run["reply"].get("result", {}).get("status") == "INFEASIBLE":
            # This instance's clash is a domain diagnosis, not a G6 conflict-core result.
            for day in p["days"]:
                for shift, need in p["cover"][day].items():
                    for skill, count in need["skills"].items():
                        eligible = [s for s in p["staff"].values() if skill in s["skills"]]
                        if count > 0 and all([day, shift] in s["unavailable"] for s in eligible):
                            print(f"Example diagnosis: {day}/{shift} requires {count} {skill} nurse(s), "
                                  f"but all {len(eligible)} are unavailable.")
        if not run["reply"].get("ok"):
            break
    feasible = [r for r in runs if r["roster"]]
    best = min(feasible, key=lambda r: r["objective"]) if feasible else runs[-1]
    bounds = [r["bound"] for r in runs if r["bound"] is not None]
    ref = {"problem_sha256": hashlib.sha256(args.problem.read_bytes()).hexdigest(),
           "roster": best["roster"], "objective": best["objective"], "bound": max(bounds) if bounds else None,
           "calibration": runs, "reply": best["reply"],
           "python": sys.version, "platform": platform.platform(),
           "payload_bytes": len(json.dumps(model, separators=(",", ":")).encode())}
    if args.repair and feasible:
        ref["best_changes"] = best["objective"] + len(p["baseline"])
        ref["minimum_changes"] = ref["best_changes"] if best["reply"]["result"]["optimal"] else None
        ref["change_bound"] = ref["bound"] + len(p["baseline"])
        main_ref = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
        ref["original_bound"] = main_ref["bound"]
        ref["baseline_sha256"] = hashlib.sha256(json.dumps(p["baseline"], sort_keys=True).encode()).hexdigest()
    (output / "expected.json").write_text(json.dumps(ref, indent=2) + "\n", encoding="utf-8")
    if feasible:
        (output / "roster.json").write_text(json.dumps(ref["roster"], indent=2) + "\n", encoding="utf-8")
    if args.repair and feasible:
        print(f"Changed assignments: {ref['best_changes']}; minimum changes: {ref['minimum_changes']}")


if __name__ == "__main__":
    main()
