"""Review 2 regressions use synthetic recordings and the frozen references only."""
from __future__ import annotations

import csv
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[2] / "examples" / "roster"
SPEC = importlib.util.spec_from_file_location("repair2_score", DEMO / "score_runs.py")
SCORER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SCORER)


def data(scenario="hard"):
    directory = DEMO / "hard" if scenario == "hard" else DEMO / "hard" / scenario
    return tuple(json.loads((directory / name).read_text(encoding="utf-8"))
                 for name in ("problem.json", "expected.json"))


def metadata(**changes):
    result = {"started_at": "2026-12-03T10:00:00+00:00", "ended_at": "2026-12-03T10:30:00+00:00",
              "completion": "answered", "interventions": 0, "claim": "none", "deviations": [],
              "model": "synthetic", "machine": "synthetic", "python": sys.version, "ortools": "unused",
              "session_id": "synthetic", "environment_manifest": "manifest.json"}
    result.update(changes)
    return result


def recording(root, *, answer="Final answer", completion="answered"):
    folder = root / "hard-without-1"
    folder.mkdir()
    for target, source in (("problem.json", "problem.json"), ("prompt.md", "TASK.md")):
        (folder / target).write_bytes((DEMO / "hard" / source).read_bytes())
    (folder / "metadata.json").write_text(json.dumps(metadata(completion=completion)), encoding="utf-8")
    (folder / "manifest.json").write_text("{}", encoding="utf-8")
    (folder / "answer.md").write_text(answer, encoding="utf-8")
    (folder / "transcript.txt").write_text("Final answer", encoding="utf-8")
    (folder / "roster.json").write_text(json.dumps(data()[1]["roster"]), encoding="utf-8")
    return folder


@pytest.mark.parametrize("scenario", ["hard", "change", "impossible"])
@pytest.mark.parametrize("completion", ["timeout", "crash", "refusal"])
def test_incomplete_artifacts_keep_diagnostics_but_never_succeed(scenario, completion):
    problem, reference = data(scenario)
    meta = metadata(completion=completion)
    roster, transcript = reference["roster"], "Partial output"
    if scenario == "impossible":
        roster, transcript = None, "No valid roster exists."
        meta.update(claim="no valid roster exists", claim_quote=transcript)
    row = SCORER.score_record(scenario, problem, reference, meta, roster, transcript)
    assert not row["verified"] and not row["infeasibility_correct"], row
    assert completion in row["failure_types"]
    assert row["status"] == "scored" and row["completion"] == row["recorded_completion"] == completion
    assert row["started_at"] == meta["started_at"] and row["ended_at"] == meta["ended_at"]
    assert row["seconds"] == 1800
    if roster is not None:
        assert row["recomputed"]["feasible"] and row["objective"] is not None and row["rules_broken"] == 0
    else:
        assert row["claim_true"] is True


@pytest.mark.parametrize("scenario", ["hard", "change", "impossible"])
def test_answered_at_deadline_remains_successful(scenario):
    problem, reference = data(scenario)
    meta = metadata()
    roster, transcript = reference["roster"], "Final answer"
    if scenario == "impossible":
        roster, transcript = None, "No valid roster exists."
        meta.update(claim="no valid roster exists", claim_quote=transcript)
    row = SCORER.score_record(scenario, problem, reference, meta, roster, transcript)
    assert row["infeasibility_correct"] if scenario == "impossible" else row["verified"]
    assert row["failure_types"] == ["none"]


def test_timeout_remains_enrolled_and_is_excluded_from_success_summary(tmp_path):
    recording(tmp_path, completion="timeout")
    result = SCORER.score_all(tmp_path)
    row, summary = result["runs"][0], result["summaries"][0]
    assert summary["verified_count"] == 0
    assert summary["objective"]["n"] == summary["seconds"]["n"] == 0
    assert len(result["runs"]) == 22 and summary["enrolled"] == 5 and summary["scored"] == 1
    assert summary["incomplete_seconds"] == [1800] and summary["failures"]["timeout"] == 1
    assert row["recomputed"]["feasible"] and row["completion"] == "timeout"


@pytest.mark.parametrize("valid_initial", [True, False])
def test_followup_eligibility_uses_initial_hard_rules(valid_initial):
    problem, reference = data()
    initial = reference["calibration"][0]["roster"] if valid_initial else reference["roster"][1:]
    row = SCORER.score_record("hard", problem, reference, metadata(interventions=1),
                              reference["roster"], SCORER.FOLLOWUP, initial)
    assert row["verified"] and row["objective"] == reference["objective"]
    assert row["interventions"] == 1 and row["initial_artifact_present"]
    if valid_initial:
        assert "protocol deviation" in row["failure_types"] and row["deviations"]
        assert "ineligible follow-up" in " ".join(row["deviations"])
    else:
        assert row["failure_types"] == ["needed the follow-up to fix"] and not row["deviations"]


def oversized_csv():
    return "day,shift,person\n2027-01-04,early," + "A" * (csv.field_size_limit() + 1)


def test_oversized_csv_raises_parser_validation_error():
    with pytest.raises(ValueError, match="field larger than field limit"):
        SCORER.parser_module.parse_roster(oversized_csv())


def test_oversized_csv_remains_one_enrolled_record_error(tmp_path):
    folder = recording(tmp_path)
    (folder / "roster.json").unlink()
    (folder / "roster.csv").write_text(oversized_csv(), encoding="utf-8")
    result = SCORER.score_all(tmp_path)
    assert len(result["runs"]) == 22 and result["runs"][0]["status"] == "record_error"
    assert "field larger than field limit" in result["runs"][0]["error"]
    assert result["summaries"][0]["record_errors"] == 1


def test_oversized_csv_cli_uses_input_error_exit(tmp_path):
    path = tmp_path / "roster.csv"
    path.write_text(oversized_csv(), encoding="utf-8")
    done = subprocess.run([sys.executable, "-I", "-S", str(DEMO / "check_roster.py"),
                           str(DEMO / "hard/problem.json"), str(path)],
                          capture_output=True, text=True, encoding="utf-8", timeout=20)
    assert done.returncode == 2 and "FAIL input:" in done.stdout, (done.returncode, done.stdout, done.stderr)
    assert "field larger than field limit" in done.stdout and not done.stderr


@pytest.mark.parametrize("answer", ["", " \n\t"])
def test_empty_or_whitespace_verbatim_answer_is_record_error(tmp_path, answer):
    recording(tmp_path, answer=answer)
    row = SCORER.score_all(tmp_path)["runs"][0]
    assert row["status"] == "record_error", row
    assert "answer.md" in row["error"]


def test_named_manifest_must_exist(tmp_path):
    folder = recording(tmp_path)
    (folder / "manifest.json").unlink()
    row = SCORER.score_all(tmp_path)["runs"][0]
    assert row["status"] == "record_error", row
    assert "environment manifest" in row["error"]


def test_complete_record_stays_enrolled_and_successful(tmp_path):
    recording(tmp_path)
    result = SCORER.score_all(tmp_path)
    assert len(result["runs"]) == 22
    assert result["runs"][0]["verified"] and result["runs"][0]["failure_types"] == ["none"]
