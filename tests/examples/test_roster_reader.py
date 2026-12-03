"""The reader's public commands, including the standalone answer checker."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "examples/roster"


def test_answer_extraction_lives_in_checker():
    spec = importlib.util.spec_from_file_location("reader_checker", DEMO / "check_roster.py")
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    row = {"day": "Monday", "shift": "morning", "person": "Ava"}
    assert checker.parse_answer("```JSON roster\n" + json.dumps([row]) + "\n```") == [row]


def test_cafe_solve_then_standard_library_checker(tmp_path):
    # Run the real script with G6, keeping regenerated references in the test directory.
    for name in ("solve.py", "problem.json"):
        (tmp_path / name).write_bytes((DEMO / name).read_bytes())
    solved = subprocess.run([sys.executable, str(tmp_path / "solve.py")],
                            capture_output=True, text=True, timeout=75)
    assert solved.returncode == 0, solved.stdout + solved.stderr
    assert "AUD 2630.00; fairness spread 2" in solved.stdout
    checked = subprocess.run(
        [sys.executable, "-I", "-S", str(DEMO / "check_roster.py"),
         str(tmp_path / "problem.json"), str(tmp_path / "roster.json"),
         "--expected", str(tmp_path / "expected.json")],
        capture_output=True, text=True, timeout=20)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    for rule in ("input", "coverage", "availability", "daily_limit", "weekly_limit", "rest", "barista"):
        assert f"PASS {rule}" in checked.stdout
    assert "Rules broken: 0" in checked.stdout
    assert "Total cost: 2630.00 AUD" in checked.stdout


def test_impossible_output_names_status_and_clash(tmp_path):
    directory = tmp_path / "impossible"
    directory.mkdir()
    (directory / "problem.json").write_bytes((DEMO / "hard/impossible/problem.json").read_bytes())
    solved = subprocess.run(
        [sys.executable, str(DEMO / "hard/solve.py"), "--problem",
         str(directory / "problem.json"), "--repeat", "1"],
        capture_output=True, text=True, timeout=75)
    assert solved.returncode == 0, solved.stdout + solved.stderr
    assert '"status": "INFEASIBLE"' in solved.stdout
    assert "certified" in solved.stdout and "unavailable" in solved.stdout
    assert "Example diagnosis" in solved.stdout


def test_reader_guide_replaces_study():
    readme = (DEMO / "README.md").read_text(encoding="utf-8")
    assert 'pip install ".[optim]"' in readme
    assert "--repeat 1" in readme
    assert "Try it with your own coding agent" in readme
    for name in ("PREREGISTRATION.md", "score_runs.py", "results.json", "results.md",
                 "metadata.template.json", "runs"):
        assert not (DEMO / name).exists(), name
    for path in (DEMO / "README.md", DEMO / "RUN.md", DEMO / "hard/CALIBRATION.md"):
        text = path.read_text(encoding="utf-8").lower()
        for phrase in ("preregistr", "pre-registr", "study arm", "both arms", "session", "enrol",
                       "intervention", "follow-up", "scoring", "comparison"):
            assert phrase not in text, (path.name, phrase)
