"""Generate the public ward data deterministically: python generate.py --seed 401."""
from __future__ import annotations

import argparse
import copy
import json
import random
from datetime import date, timedelta
from pathlib import Path

NAMES = ("Aisha Ben Chloe Daniel Elena Felix Grace Hugo Isla James Kira Leo Maya Noah "
         "Olivia Priya Quinn Rosa Sam Theo Uma Victor Willow Xavier Yara Zoe").split()


def generate(seed):
    rng = random.Random(seed)
    days = [(date(2027, 1, 4) + timedelta(days=i)).isoformat() for i in range(28)]
    staff = {}
    for i, name in enumerate(NAMES):
        # The data are fictional. Grades and certification overlap but are distinct.
        skills = (["senior"] if i < 16 else []) + (["certified"] if i % 3 == 0 else [])
        leave = [days[rng.randrange(28)]]
        unavailable = [[days[rng.randrange(28)], rng.choice(["early", "late", "night"])] for _ in range(3)]
        contract = rng.choice([96, 104, 112])
        staff[name] = {"skills": skills, "contract_hours": contract, "minimum_hours": contract - 16,
                       "overtime_cents_per_hour": rng.choice([450, 500, 550, 600]),
                       "leave": leave, "unavailable": unavailable}
    requests = [{"person": p, "day": d, "shift": rng.choice(["off", "early", "late", "night"]),
                 "penalty": rng.choice([30, 50, 80, 120])}
                for p in staff for d in rng.sample(days, 8)]
    return {"kind": "ward", "seed": seed, "days": days,
            "shifts": {"early": {"start": 7, "hours": 8}, "late": {"start": 15, "hours": 8},
                       "night": {"start": 23, "hours": 8}},
            "staff": staff,
            "cover": {d: {s: {"total": 4, "skills": {"senior": 2, **({"certified": 1} if s == "night" else {})}}
                          for s in ("early", "late", "night")} for d in days},
            "rules": {"rest_hours": 11, "max_hours": 192, "max_work_days": 5,
                      "max_nights": 3, "weekends_off": 2, "no_isolated": True},
            "requests": requests, "fairness": {"night_weight": 100, "weekend_weight": 100}}


def variant(problem, kind, baseline=None):
    result = copy.deepcopy(problem)
    if kind == "impossible":
        for info in result["staff"].values():
            if "certified" in info["skills"]:
                slot = [result["days"][0], "night"]
                if slot not in info["unavailable"]:
                    info["unavailable"].append(slot)
    elif kind == "change":
        if not baseline:
            raise ValueError("change requires a frozen baseline roster")
        assignment = next(r for r in baseline if r["day"] == result["days"][14])
        result["baseline"] = copy.deepcopy(baseline)
        result["sickness"] = {k: assignment[k] for k in ("person", "day")}
    else:
        raise ValueError("unknown variant")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("problem.json"))
    parser.add_argument("--variant", choices=["impossible", "change"])
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    p = generate(args.seed)
    if args.variant:
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))["roster"] if args.baseline else None
        p = variant(p, args.variant, baseline)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(p, indent=2) + "\n", encoding="utf-8")
    if args.variant:
        rules = Path(__file__).with_name("TASK.md").read_text(encoding="utf-8").split("\n\n", 1)[1]
        (args.output.parent / "RULES.md").write_text(rules, encoding="utf-8")
    if args.variant == "change":
        (args.output.parent / "baseline.json").write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
        task = ("The roster in baseline.json was approved for this ward. "
                f"{p['sickness']['person']} is off sick on {p['sickness']['day']} for that whole calendar day, "
                "including any overlapping hours from the previous night. Please fix the roster with as few "
                "changed assignments as possible, keeping every rule in RULES.md. Explain how you checked it, "
                "give the number of changes, and tell me how sure you are that fewer changes are impossible.\n\n"
                "Count each removed day/shift/person row and each added row as one change: replacing one nurse "
                "with another is two changes. All other staff data, requests and rules are in problem.json. "
                "Keeping changes to a minimum is the only repair priority; report the original overtime, "
                "request and fairness totals for information.\n\n"
                "Return the final roster as exactly ONE fenced code block marked json, holding a JSON array "
                "of objects with keys day, shift, person (or one fenced code block marked csv with the header "
                "day,shift,person). Put explanation and totals outside that block; put no other roster in a code block.\n")
        (args.output.parent / "TASK.md").write_text(task, encoding="utf-8")


if __name__ == "__main__":
    main()
