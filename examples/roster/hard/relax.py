"""Separate exact OR-Tools feasibility solve, removing only the named certified-cover row.

No G6 invocation and no optimisation claim. Uses the published declarative model;
checks the witness with the independent domain checker after that precise relaxation.
"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

from ortools.sat.python import cp_model

from solve import extract, module

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=HERE / "impossible",
                        help="impossible solve's output directory")
    args = parser.parse_args()
    directory = args.directory
    p = json.loads((directory / "problem.json").read_text())
    model_data = json.loads((directory / "model.json").read_text())
    removed = "skill_certified_0_night"
    model = cp_model.CpModel()
    variables = {n: model.new_int_var(v["lb"], v["ub"], n) for n, v in model_data["variables"].items()}
    matches = [r for r in model_data["constraints"] if r["name"] == removed]
    if len(matches) != 1:
        raise ValueError("expected one named conflicting cover row")
    for row in model_data["constraints"]:
        if row["name"] == removed:
            continue
        expression = sum(v * variables[n] for n, v in row["terms"].items())
        if "lb" in row:
            model.add(expression >= row["lb"])
        if "ub" in row:
            model.add(expression <= row["ub"])
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 60
    status = solver.solve(model)
    if status not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
        raise RuntimeError(f"relaxation not shown feasible: {solver.status_name(status)}")
    roster = extract(p, {"result": {"solution": {"values": {n: solver.value(v) for n, v in variables.items()}}}})
    relaxed = copy.deepcopy(p)
    del relaxed["cover"][p["days"][0]]["night"]["skills"]["certified"]
    checker = module("ward_check", HERE.parent / "hard_check.py")
    report = checker.check(relaxed, roster)
    if not report["feasible"]:
        raise RuntimeError(f"relaxed witness rejected: {report}")
    ref_path = directory / "expected.json"
    ref = json.loads(ref_path.read_text())
    ref["clash"] = {"author_identified": True, "g6_named_conflicting_set": False,
                    "removed_row": removed,
                    "explanation": "First night needs one certified nurse, but all certified nurses are unavailable for that shift.",
                    "proof_scope": "G6 preserves CP-SAT INFEASIBLE status/reason, not a replayable proof log or unsat core."}
    ref["relaxed"] = {"status": solver.status_name(status), "wall_seconds": solver.wall_time,
                      "solver_response": solver.response_stats(), "removed_rows": [removed],
                      "roster": roster, "independent": report}
    ref_path.write_text(json.dumps(ref, indent=2) + "\n", encoding="utf-8")
    print(f"Separate exact solve: {solver.status_name(status)}, witness passes; removed {removed}")


if __name__ == "__main__":
    main()
