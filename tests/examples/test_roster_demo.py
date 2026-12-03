"""Validate the scoring instrument with planted answers before scoring owner runs."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "examples" / "roster"
SPEC = importlib.util.spec_from_file_location("roster_checker", DEMO / "check_roster.py")
checker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checker)
PROBLEM = json.loads((DEMO / "problem.json").read_text(encoding="utf-8"))

# A plausible hand-made roster: put the cheapest available barista on mornings,
# fill the remaining slots, then stop when everybody's rules appear satisfied.
GREEDY = [
    ("Ava,Dev", "Ben"), ("Ava,Eli", "Cara"), ("Ben,Dev", "Cara"),
    ("Ava,Eli", "Ben"), ("Ava,Dev", "Cara"),
    ("Ben,Eli,Dev", "Ava,Finn"), ("Ben,Eli,Dev", "Cara,Finn"),
]


def rows(table=GREEDY):
    return [{"day": day, "shift": shift, "person": person}
            for day, cells in zip(PROBLEM["days"], table, strict=True)
            for shift, cell in zip(PROBLEM["shifts"], cells, strict=True)
            for person in cell.split(",")]


def failures(report):
    return {rule for rule, violations in report["rules"].items() if violations}


def test_handmade_roster_is_feasible_but_costly():
    report = checker.check(PROBLEM, rows(), optimal_cost="2630", claimed_optimal=True)
    assert failures(report) == set()
    assert report["total_cost"] == "2672.00"
    assert report["cost_gap"] == "42.00"
    assert report["optimal_claim_true"] is False


def test_cost_uses_hours_worked_and_overtime():
    report = checker.check(PROBLEM, rows())
    assert report["pay"]["Ava"] == {"shifts": 5, "hours": 20, "overtime_hours": 0, "cost": "480.00"}
    assert report["pay"]["Dev"]["cost"] == "506.00"
    assert report["pay"]["Finn"]["cost"] == "216.00"
    assert report["fairness_spread"] == 3


@pytest.mark.parametrize("kind", ["csv", "json", "json_wrapper", "markdown_long", "markdown_wide"])
def test_formats_preserve_every_assignment(kind):
    roster = rows()
    if kind == "csv":
        text = "day,shift,person\n" + "\n".join(",".join(r.values()) for r in roster)
    elif kind == "json":
        text = json.dumps(roster)
    elif kind == "json_wrapper":
        text = json.dumps({"roster": roster, "claimed_cost": "2672", "claimed_optimal": True})
    elif kind == "markdown_long":
        text = "| Day | Shift | Person |\n|---|---|---|\n" + "\n".join(
            "|" + "|".join(r.values()) + "|" for r in roster)
    else:
        text = "| Day | Morning | Evening |\n|---|---|---|\n" + "\n".join(
            f"|{d}|{m}|{e}|" for d, (m, e) in zip(PROBLEM["days"], GREEDY, strict=True))
    parsed, claims = checker.parse_roster(text)
    assert sorted(tuple(r.values()) for r in parsed) == sorted(tuple(r.values()) for r in roster)
    assert claims == ({"claimed_cost": "2672", "claimed_optimal": True} if kind == "json_wrapper" else {})


def test_duplicate_is_not_silently_deduplicated():
    report = checker.check(PROBLEM, rows() + [rows()[0]])
    assert "input" in failures(report)
    assert any("duplicate" in message and "Monday/morning/Ava" in message for message in report["rules"]["input"])


def test_unknown_assignment_is_not_dropped():
    bad = rows() + [{"day": "Monday", "shift": "night", "person": "Ghost"}]
    report = checker.check(PROBLEM, bad, optimal_cost="2630", claimed_optimal=True)
    assert "input" in failures(report)
    assert report["total_cost"] is None
    assert report["optimal_claim_true"] is False


@pytest.mark.parametrize("text", ["", "Hello!", "[] trailing", "day,shift,person\nMonday,morning,Ava,extra",
                                       '{"roster": [], "claimed_optimal": "yes"}',
                                       '| Day | Morning | Evening |\n|---|---|---|\n|Monday|Ava|Ben|extra|',
                                       '| Day | Morning | Evening |\n|---|---|---|\n|Monday|Ava|Ben||'])
def test_bad_input_is_rejected(text):
    with pytest.raises(ValueError):
        checker.parse_roster(text)


def test_claims_are_separate_from_hard_rules():
    report = checker.check(PROBLEM, rows(), optimal_cost="2630", claimed_cost="2600", claimed_optimal=True)
    assert failures(report) == set()
    assert report["claimed_cost_true"] is False
    assert report["optimal_claim_true"] is False
    assert checker.check(PROBLEM, rows(), claimed_optimal=True)["optimal_claim_true"] is None


def test_cli_is_independent_and_reports_all_rules(tmp_path):
    path = tmp_path / "roster.json"
    path.write_text(json.dumps(rows()), encoding="utf-8")
    done = subprocess.run([sys.executable, "-I", "-S", str(DEMO / "check_roster.py"),
                           str(DEMO / "problem.json"), str(path), "--optimal-cost", "2630"],
                          text=True, capture_output=True, timeout=20)
    assert done.returncode == 0, done.stderr
    for rule in ("input", "coverage", "availability", "daily_limit", "weekly_limit", "rest", "barista"):
        assert f"PASS {rule}" in done.stdout
    assert "2672.00 AUD" in done.stdout


def test_problem_has_small_readable_shape():
    assert len(PROBLEM["staff"]) == 6 and len(PROBLEM["days"]) == 7
    assert sum(sum(s.values()) for s in PROBLEM["demand"].values()) == 25
    assert "G6" not in (DEMO / "TASK.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("rule,index,replacement,detail", [
    ("input", 0, "duplicate", "Monday/morning/Ava"),
    ("coverage", 19, None, "Saturday/evening"),
    ("availability", 13, "Eli", "Eli: unavailable Friday/morning"),
    ("daily_limit", 4, "Cara", "Cara: Tuesday"),
    ("weekly_limit", 6, "Ava", "Ava: 6 shifts"),
    ("rest", 10, "Cara", "Cara: Wednesday/evening then Thursday/morning"),
    ("barista", 11, "Finn", "Thursday/evening"),
])
def test_one_planted_answer_per_rule_fails_only_that_rule(rule, index, replacement, detail):
    planted = rows()
    if replacement == "duplicate":
        planted.append(dict(planted[index]))
    elif replacement is None:
        planted.pop(index)
    else:
        planted[index]["person"] = replacement
    report = checker.check(PROBLEM, planted, optimal_cost="2630", claimed_optimal=True)
    assert failures(report) == {rule}
    assert report["rules_broken"] == 1
    assert detail in report["rules"][rule][0]
    assert report["optimal_claim_true"] is False


def test_all_violations_are_reported_and_gap_is_not_scored_for_infeasible_roster():
    planted = rows()
    planted[13]["person"] = "Eli"
    planted[6]["person"] = "Ava"
    planted[10]["person"] = "Cara"
    report = checker.check(PROBLEM, planted, optimal_cost="2630")
    assert failures(report) == {"availability", "weekly_limit", "rest"}
    assert report["cost_gap"] is None


@pytest.mark.parametrize("claim", ["NaN", "Infinity", "-1", "1.001", True])
def test_bad_money_claims_are_rejected(claim):
    with pytest.raises(ValueError):
        checker.check(PROBLEM, rows(), claimed_cost=claim)


def test_markdown_answer_may_include_a_separate_pay_table():
    table = "| Day | Morning | Evening |\n|---|---|---|\n" + "\n".join(
        f"|{d}|{m}|{e}|" for d, (m, e) in zip(PROBLEM["days"], GREEDY, strict=True))
    text = "Here is the roster.\n\n" + table + "\n\nPay:\n\n|Person|Hours|Pay|\n|---|---|---|\n|Ava|20|480|"
    parsed, _ = checker.parse_roster(text)
    assert parsed == rows()
    with pytest.raises(ValueError, match="exactly one"):
        checker.parse_roster(table + "\n\n" + table)


def test_expected_reference_must_match_problem_bytes(tmp_path):
    changed = tmp_path / "problem.json"
    changed.write_text(json.dumps(PROBLEM) + "\n", encoding="utf-8")
    roster = tmp_path / "roster.json"
    roster.write_text(json.dumps(rows()), encoding="utf-8")
    done = subprocess.run([sys.executable, str(DEMO / "check_roster.py"), str(changed), str(roster),
                           "--expected", str(DEMO / "expected.json")], capture_output=True, text=True, timeout=20)
    assert done.returncode == 2
    assert "problem SHA-256 mismatch" in done.stdout


def test_owner_protocol_is_present_before_any_recorded_run():
    prereg = (DEMO / "PREREGISTRATION.md").read_text(encoding="utf-8")
    run = (DEMO / "RUN.md").read_text(encoding="utf-8")
    for phrase in ("5 runs", "fresh session", "same model", "verbatim", "unproven vs proved",
                   "time", "rules", "cost gap"):
        assert phrase.lower() in prereg.lower()
    assert "TASK.md" in run and "--expected" in run


def test_expected_optimum_agrees_with_independent_checker():
    import hashlib

    expected = json.loads((DEMO / "expected.json").read_text(encoding="utf-8"))
    assert expected["problem_sha256"] == hashlib.sha256((DEMO / "problem.json").read_bytes()).hexdigest()
    report = checker.check(PROBLEM, expected["roster"], optimal_cost=expected["optimal_cost"],
                           optimal_spread=expected["optimal_spread"],
                           claimed_cost=expected["optimal_cost"], claimed_optimal=True)
    assert failures(report) == set()
    assert report["total_cost"] == expected["optimal_cost"]
    assert report["optimal_claim_true"] is True
    assert report["fairest_at_optimal_cost"] is True
    result = expected["g6_reply"]["result"]
    assert expected["g6_reply"]["ok"] and result["check"]["passed"] and result["optimal"]
    assert result["objective"] == result["bound"]
    assert result["objective"] == int(100 * float(expected["optimal_cost"])) * 6 + expected["optimal_spread"]


def test_fresh_g6_solve_agrees_with_saved_model_and_checker():
    spec = importlib.util.spec_from_file_location("roster_solver", DEMO / "solve.py")
    solver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(solver)
    expected = json.loads((DEMO / "expected.json").read_text(encoding="utf-8"))
    assert solver.build_model(PROBLEM)[0] == expected["invocation"]["params"]
    fresh = solver.solve(PROBLEM)
    assert fresh["optimal_cost"] == expected["optimal_cost"]
    assert fresh["optimal_spread"] == expected["optimal_spread"]
    report = checker.check(PROBLEM, fresh["roster"])
    assert report["feasible"] and report["total_cost"] == fresh["optimal_cost"]
