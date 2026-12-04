"""Independent ward rules, generator reproduction and solver references."""
from __future__ import annotations

import copy
import importlib.util
import json
import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[2] / "examples" / "roster"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load("ward_checker", DEMO / "hard_check.py")


def fixture():
    days = [f"2027-01-{d:02d}" for d in range(4, 32)]
    return {"kind": "ward", "days": days,
            "shifts": {"early": {"start": 7, "hours": 8},
                       "late": {"start": 15, "hours": 8},
                       "night": {"start": 23, "hours": 8}},
            "staff": {"Ada": {"skills": [], "contract_hours": 16, "minimum_hours": 0,
                              "overtime_cents_per_hour": 100, "unavailable": [], "leave": []}},
            "cover": {d: {s: {"total": 0, "skills": {}} for s in ("early", "late", "night")}
                      for d in days},
            "rules": {"rest_hours": 0, "max_hours": 1000, "max_work_days": 28,
                      "max_nights": 28, "weekends_off": 0, "no_isolated": False},
            "requests": [], "fairness": {"night_weight": 10, "weekend_weight": 20}}


def assignments(problem, indexes, shift="early"):
    return [{"day": problem["days"][i], "shift": shift, "person": "Ada"} for i in indexes]


def failed(report):
    return {k for k, v in report["rules"].items() if v}


@pytest.mark.parametrize("rule", ["input", "coverage", "skill_cover", "availability", "approved_leave",
                                 "daily_limit", "rest", "hours_cap", "contract_min", "consecutive_work",
                                 "consecutive_nights", "weekends_off", "isolated_work", "sickness"])
def test_each_planted_answer_breaks_only_its_rule(rule):
    p = fixture()
    roster = assignments(p, [1, 2])
    if rule == "input":
        roster += [dict(roster[0])]
    elif rule == "coverage":
        p["cover"][p["days"][0]]["early"]["total"] = 1
    elif rule == "skill_cover":
        p["cover"][p["days"][1]]["early"]["skills"] = {"senior": 1}
    elif rule == "availability":
        p["staff"]["Ada"]["unavailable"] = [[p["days"][1], "early"]]
    elif rule == "approved_leave":
        p["staff"]["Ada"]["leave"] = [p["days"][1]]
    elif rule == "daily_limit":
        roster += assignments(p, [1], "late")
    elif rule == "rest":
        p["rules"]["rest_hours"] = 11
        roster[0]["shift"] = "late"
    elif rule == "hours_cap":
        p["rules"]["max_hours"] = 8
    elif rule == "contract_min":
        p["staff"]["Ada"]["minimum_hours"] = 24
    elif rule == "consecutive_work":
        p["rules"]["max_work_days"] = 5
        roster = assignments(p, list(range(6)))
    elif rule == "consecutive_nights":
        p["rules"]["max_nights"] = 3
        roster = assignments(p, list(range(4)), "night")
    elif rule == "weekends_off":
        p["rules"]["weekends_off"] = 4
        roster = assignments(p, [4], "night")  # Friday night overlaps Saturday.
    elif rule == "isolated_work":
        p["rules"]["no_isolated"] = True
        roster = assignments(p, [1])
    elif rule == "sickness":
        p["sickness"] = {"person": "Ada", "day": p["days"][1]}
    report = checker.check(p, roster)
    assert failed(report) == {rule}
    assert report["rules_broken"] == 1


def test_exact_objective_bound_claims_and_changed_assignments():
    p = fixture()
    roster = assignments(p, [4, 5, 6], "night")
    p["requests"] = [{"person": "Ada", "day": p["days"][4], "shift": "off", "penalty": 7},
                     {"person": "Ada", "day": p["days"][5], "shift": "early", "penalty": 13}]
    # 8 overtime hours * 100 + 2 missed requests + 3 nights*10 + 1 touched weekend*20.
    report = checker.check(p, roster, bound=870, claimed_cost=800, claimed_optimal=True)
    assert report["objective"] == 870
    assert report["total_cost"] == "8.00"
    assert report["optimal_claim_true"] is True and report["gap_percent"] == 0
    assert report["pay"]["Ada"]["hours"] == 24
    p["baseline"] = assignments(p, [4, 5, 6], "early")
    assert checker.check(p, roster)["changed_assignments"] == 6
    assert checker.check(p, roster, bound=800, claimed_optimal=True)["optimal_claim_true"] is None
    with pytest.raises(ValueError, match="bound"):
        checker.check(p, roster, bound=871)


def test_gaps_only_for_valid_rosters_and_boundary_rest():
    p = fixture()
    p["rules"]["rest_hours"] = 11
    for before, after, valid in [("early", "early", True), ("late", "early", False),
                                  ("night", "early", False), ("night", "late", False),
                                  ("night", "night", True)]:
        roster = assignments(p, [0, 1])
        roster[0]["shift"], roster[1]["shift"] = before, after
        r = checker.check(p, roster, bound=0)
        assert r["feasible"] is valid
        assert (r["gap_percent"] is not None) is valid


def test_full_calendar_leave_and_sickness_include_previous_night():
    p = fixture()
    roster = assignments(p, [0], "night")
    p["staff"]["Ada"]["leave"] = [p["days"][1]]
    assert failed(checker.check(p, roster)) == {"approved_leave"}
    p["staff"]["Ada"]["leave"] = []
    p["sickness"] = {"person": "Ada", "day": p["days"][1]}
    assert failed(checker.check(p, roster)) == {"sickness"}


def test_generator_is_seeded_and_reference_is_independently_valid():
    generator = load("ward_generator", DEMO / "hard" / "generate.py")
    p = json.loads((DEMO / "hard" / "problem.json").read_text())
    assert p == generator.generate(p["seed"])
    assert p == generator.generate(p["seed"])
    assert 25 <= len(p["staff"]) <= 30 and len(p["days"]) == 28
    ref = json.loads((DEMO / "hard" / "expected.json").read_text())
    assert ref["problem_sha256"] == hashlib.sha256((DEMO / "hard" / "problem.json").read_bytes()).hexdigest()
    assert checker.check(p, ref["roster"], bound=ref["bound"])["feasible"]
    assert len(ref["calibration"]) == 3
    for run in ref["calibration"]:
        assert run["reply"]["result"]["check"]["passed"]
        assert run["objective"] >= run["bound"]
        assert run["wall_seconds"] >= 15 and run["gap"] <= .05
    solver = load("ward_solver", DEMO / "hard" / "solve.py")
    model = solver.build_model(p)
    assert len(model["variables"]) <= 5000 and len(model["constraints"]) <= 5000
    assert sum(len(c["terms"]) for c in model["constraints"]) <= 100000
    assert model == json.loads((DEMO / "hard" / "model.json").read_text())


def test_plausible_greedy_is_not_a_solution():
    p = json.loads((DEMO / "hard" / "problem.json").read_text())
    # Fill each shift with the first eligible names, without global look-ahead.
    rows = []
    load_count = {n: 0 for n in p["staff"]}
    for day in p["days"]:
        used = set()
        for shift, need in p["cover"][day].items():
            eligible = [n for n, s in p["staff"].items()
                        if day not in s["leave"] and [day, shift] not in s["unavailable"] and n not in used]
            chosen = []
            for skill, count in need["skills"].items():
                deficit = max(0, count - sum(skill in p["staff"][n]["skills"] for n in chosen))
                chosen += sorted((n for n in eligible if n not in chosen and skill in p["staff"][n]["skills"]),
                                 key=lambda n: load_count[n])[:deficit]
            chosen += sorted((n for n in eligible if n not in chosen), key=lambda n: load_count[n])[:max(0, need["total"] - len(chosen))]
            rows += [{"day": day, "shift": shift, "person": n} for n in chosen]
            used.update(chosen)
            for n in chosen:
                load_count[n] += 1
    assert checker.check(p, rows)["rules_broken"] >= 1


def test_variants_have_solver_evidence_not_checker_infeasibility_claim():
    p = json.loads((DEMO / "hard" / "impossible" / "problem.json").read_text())
    ref = json.loads((DEMO / "hard" / "impossible" / "expected.json").read_text())
    assert ref["reply"]["result"]["status"] == "INFEASIBLE"
    assert ref["relaxed"]["status"] in ("OPTIMAL", "FEASIBLE")
    relaxed = copy.deepcopy(p)
    relaxed["cover"][p["days"][0]]["night"]["skills"].pop("certified")
    assert checker.check(relaxed, ref["relaxed"]["roster"])["feasible"]
    assert not checker.check(p, ref["relaxed"]["roster"])["feasible"]
    change = json.loads((DEMO / "hard" / "change" / "problem.json").read_text())
    ref = json.loads((DEMO / "hard" / "change" / "expected.json").read_text())
    r = checker.check(change, ref["roster"])
    assert r["feasible"] and r["changed_assignments"] == ref["minimum_changes"]
    assert ref["reply"]["result"]["optimal"]


def test_ward_formats_and_standard_library_cli(tmp_path):
    parser = load("shared_roster_parser", DEMO / "check_roster.py")
    text = "|Day|Early|Late|Night|\n|---|---|---|---|\n|2027-01-04|Ada|-|—|"
    assert parser.parse_roster(text)[0] == assignments(fixture(), [0])
    with pytest.raises(ValueError):
        parser.parse_roster(text + "|extra|")
    with pytest.raises(ValueError):
        parser.parse_roster('{"roster": [], "claimed_objective": true}')
    reference = json.loads((DEMO / "hard" / "expected.json").read_text())
    path = tmp_path / "roster.json"
    path.write_text(json.dumps(reference["roster"]), encoding="utf-8")
    done = subprocess.run([sys.executable, "-I", "-S", str(DEMO / "check_roster.py"),
                           str(DEMO / "hard" / "problem.json"), str(path), "--expected",
                           str(DEMO / "hard" / "expected.json"), "--json"], capture_output=True, text=True, timeout=20)
    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads(done.stdout)["feasible"]
    change = json.loads((DEMO / "hard" / "change" / "expected.json").read_text())
    path.write_text(json.dumps(change["roster"]), encoding="utf-8")
    done = subprocess.run([sys.executable, "-I", "-S", str(DEMO / "check_roster.py"),
                           str(DEMO / "hard" / "change" / "problem.json"), str(path), "--expected",
                           str(DEMO / "hard" / "change" / "expected.json"), "--claimed-optimal", "--json"],
                          capture_output=True, text=True, timeout=20)
    assert done.returncode == 0
    r = json.loads(done.stdout)
    assert r["optimal_claim_true"] is True and r["minimum_changes"] == 3


@pytest.mark.parametrize("claim", ["NaN", "Infinity", "-1", "1.001", True, "wrong"])
def test_ward_rejects_malformed_cost_claim(claim):
    with pytest.raises(ValueError):
        checker.check(fixture(), [], claimed_cost=claim)


def test_cli_rejects_conflicting_bound_sources():
    done = subprocess.run([sys.executable, "-I", "-S", str(DEMO / "check_roster.py"),
                           "problem.json", "roster.json", "--expected", "expected.json", "--bound", "100"],
                          capture_output=True, text=True, timeout=20)
    assert done.returncode == 2 and "not allowed" in done.stderr
