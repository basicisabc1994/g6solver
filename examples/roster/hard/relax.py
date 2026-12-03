"""Separate exact OR-Tools feasibility solve, removing only the named certified-cover row.

No G6 invocation and no optimisation claim. Uses the published declarative model;
checks the witness with the independent domain checker after that precise relaxation.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from ortools.sat.python import cp_model

from solve import extract, module

HERE = Path(__file__).resolve().parent


def clash_from_reply(reply):
    evidence = reply.get("result", {}).get("certificate", {}).get("infeasibility", {})
    members = copy.deepcopy(evidence.get("constraints", []))
    return {"author_identified": True, "g6_named_conflicting_set": bool(members),
            "named_members": members,
            **{key: copy.deepcopy(evidence[key]) for key in
               ("subset_status", "subset_infeasible", "minimal", "removals", "unfinished", "time_limit_reached")
               if key in evidence},
            "removed_row": "skill_certified_0_night",
            "explanation": "First night needs one certified nurse, but all certified nurses are unavailable for that shift.",
            "proof_scope": "G6's returned subset and removal checks use fresh CP-SAT solves with variable bounds; "
                           "this is not a replayable proof log or an independent derivation of CP-SAT's proof."}


def main():
    directory = HERE / "impossible"
    p = json.loads((directory / "problem.json").read_text())
    model_data = json.loads((directory / "model.json").read_text())
    removed = "skill_certified_0_night"
    ref_path = directory / "expected.json"
    ref = json.loads(ref_path.read_text())
    ref["clash"] = clash_from_reply(ref["reply"])
    expected_members = [{"kind": "constraint", "index": i, "name": removed}
                        for i, row in enumerate(model_data["constraints"]) if row["name"] == removed]
    if ref["clash"]["named_members"] and ref["clash"]["named_members"] != expected_members:
        ref_path.write_text(json.dumps(ref, indent=2) + "\n", encoding="utf-8")
        raise ValueError(f"unexpected G6 conflicting set: {ref['clash']['named_members']!r}; recorded, stopped")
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
    ref["relaxed"] = {"status": solver.status_name(status), "wall_seconds": solver.wall_time,
                      "solver_response": solver.response_stats(), "removed_rows": [removed],
                      "roster": roster, "independent": report}
    ref_path.write_text(json.dumps(ref, indent=2) + "\n", encoding="utf-8")
    print(f"Separate exact solve: {solver.status_name(status)}, witness passes; removed {removed}")


if __name__ == "__main__":
    main()
