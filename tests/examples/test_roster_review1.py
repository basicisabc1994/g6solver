"""Ward rest rules, false claims and open-bound controls."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[2] / "examples" / "roster"


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, DEMO / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CHECKER = load("repair1_check", "hard_check.py")
PROBLEM = json.loads((DEMO / "hard/problem.json").read_text(encoding="utf-8"))
REFERENCE = json.loads((DEMO / "hard/expected.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("cost", ["1e100", "not a number"])
def test_huge_malformed_cost_becomes_record_validation_error(cost):
    with pytest.raises(ValueError):
        CHECKER.check(PROBLEM, REFERENCE["roster"], claimed_cost=cost)


def test_same_date_shifts_break_both_daily_limit_and_eleven_hour_rest():
    extra = {"day": "2027-01-05", "shift": "late", "person": "Isla"}
    report = CHECKER.check(PROBLEM, [*REFERENCE["roster"], extra])
    assert report["rules"]["daily_limit"]
    assert report["rules"]["rest"], report["rules"]
    assert report["rules_broken"] == 2


@pytest.mark.parametrize("claimed,exit_code,truth", [(True, 1, False), (False, 0, None)])
def test_known_worse_hard_optimal_claim_is_rejected(tmp_path, claimed, exit_code, truth):
    path = tmp_path / "roster.json"
    path.write_text(json.dumps(REFERENCE["calibration"][0]["roster"]), encoding="utf-8")
    command = [sys.executable, "-I", "-S", str(DEMO / "check_roster.py"),
               str(DEMO / "hard/problem.json"), str(path), "--expected", str(DEMO / "hard/expected.json"), "--json"]
    if claimed:
        command.append("--claimed-optimal")
    done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=20)
    report = json.loads(done.stdout)
    assert report["feasible"] and report["objective"] == 3550 > REFERENCE["objective"]
    assert report["optimal_claim_true"] is truth, (done.returncode, report["optimal_claim_true"])
    assert done.returncode == exit_code


def test_control_open_gap_is_unproven_and_reference_is_valid():
    report = CHECKER.check(PROBLEM, REFERENCE["roster"], bound=REFERENCE["bound"], claimed_optimal=True)
    assert report["feasible"] and report["optimal_claim_true"] is None
