"""Regression checks for review 1; fixtures are recordings, never model runs."""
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


SCORER = load("repair1_score", "score_runs.py")
CHECKER = load("repair1_check", "hard_check.py")
PROBLEM = json.loads((DEMO / "hard/problem.json").read_text(encoding="utf-8"))
REFERENCE = json.loads((DEMO / "hard/expected.json").read_text(encoding="utf-8"))


def metadata(**changes):
    result = {"started_at": "2026-12-03T10:00:00+00:00", "ended_at": "2026-12-03T10:01:00+00:00",
              "completion": "answered", "interventions": 0, "deviations": [], "claim": "none",
              "model": "synthetic", "machine": "synthetic", "python": sys.version,
              "ortools": "unused", "session_id": "synthetic", "environment_manifest": "manifest.json"}
    result.update(changes)
    return result


def score(meta):
    return SCORER.score_record("hard", PROBLEM, REFERENCE, meta, REFERENCE["roster"], "synthetic answer")


def recording(tmp_path, meta=None, *, answer=True):
    folder = tmp_path / "hard-without-1"
    folder.mkdir()
    for target, source in (("problem.json", "problem.json"), ("prompt.md", "TASK.md")):
        (folder / target).write_bytes((DEMO / "hard" / source).read_bytes())
    (folder / "metadata.json").write_text(json.dumps(metadata() if meta is None else meta), encoding="utf-8")
    (folder / "roster.json").write_text(json.dumps(REFERENCE["roster"]), encoding="utf-8")
    (folder / "transcript.txt").write_text("synthetic answer", encoding="utf-8")
    (folder / "manifest.json").write_text("{}", encoding="utf-8")
    if answer:
        (folder / "answer.md").write_text("synthetic answer", encoding="utf-8")


def test_answer_past_fixed_deadline_is_not_clean_protocol_success():
    meta = metadata(ended_at="2026-12-03T11:00:00+00:00")
    row = score(meta)
    assert not row["verified"], row
    assert row["seconds"] == 3600
    assert row["started_at"] == meta["started_at"] and row["ended_at"] == meta["ended_at"]
    assert row["deviations"] and "protocol deviation" in row["failure_types"]


def test_late_answer_excluded_from_verified_and_completed_summaries(tmp_path):
    recording(tmp_path, metadata(ended_at="2026-12-03T11:00:00+00:00"))
    summary = SCORER.score_all(tmp_path)["summaries"][0]
    assert summary["verified_count"] == 0
    assert summary["seconds"]["n"] == 0
    assert summary["incomplete_seconds"] == [3600]


def test_control_answer_at_fixed_deadline_is_eligible():
    row = score(metadata(ended_at="2026-12-03T10:30:00+00:00"))
    assert row["verified"] and row["completion"] == "answered" and row["seconds"] == 1800
    assert row["failure_types"] == ["none"]


@pytest.mark.parametrize("cost", ["1e100", "not a number"])
def test_huge_malformed_cost_becomes_record_validation_error(cost):
    with pytest.raises(ValueError):
        score(metadata(claimed_cost=cost))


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


def test_missing_completion_is_not_imputed_as_answered():
    meta = metadata()
    del meta["completion"]
    with pytest.raises(ValueError, match="completion"):
        score(meta)


def test_missing_completion_is_record_error_on_disk(tmp_path):
    meta = metadata()
    del meta["completion"]
    recording(tmp_path, meta)
    assert SCORER.score_all(tmp_path)["runs"][0]["status"] == "record_error"


def test_missing_verbatim_answer_is_record_error(tmp_path):
    recording(tmp_path, answer=False)
    assert SCORER.score_all(tmp_path)["runs"][0]["status"] == "record_error"


def test_recorded_deviation_is_retained_in_scored_row():
    deviations = ["Owner supplied an extra OR-Tools hint outside the fixed script."]
    row = score(metadata(deviations=deviations))
    assert row.get("deviations") == deviations
    assert "protocol deviation" in row["failure_types"]


def test_recorded_deviation_is_retained_in_public_output(tmp_path):
    deviations = ["Owner supplied an extra OR-Tools hint outside the fixed script."]
    recording(tmp_path, metadata(deviations=deviations))
    result = SCORER.score_all(tmp_path)
    assert result["runs"][0].get("deviations") == deviations
    assert deviations[0] in json.dumps(result)
    assert deviations[0] in SCORER.markdown(result)


def test_control_complete_record_scores_and_all_enrolled_rows_remain(tmp_path):
    recording(tmp_path)
    result = SCORER.score_all(tmp_path)
    assert len(result["runs"]) == 22
    assert sum(row["status"] == "not_run" for row in result["runs"]) == 21
    assert result["runs"][0]["verified"] and result["runs"][0]["failure_types"] == ["none"]


def test_control_open_gap_is_unproven_and_reference_is_valid():
    report = CHECKER.check(PROBLEM, REFERENCE["roster"], bound=REFERENCE["bound"], claimed_optimal=True)
    assert report["feasible"] and report["optimal_claim_true"] is None
