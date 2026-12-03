"""Oversized CSV uses the checker input-error path."""
from __future__ import annotations

import csv
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[2] / "examples" / "roster"
SPEC = importlib.util.spec_from_file_location("repair2_checker", DEMO / "check_roster.py")
PARSER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PARSER)


def oversized_csv():
    return "day,shift,person\n2027-01-04,early," + "A" * (csv.field_size_limit() + 1)


def test_oversized_csv_raises_parser_validation_error():
    with pytest.raises(ValueError, match="field larger than field limit"):
        PARSER.parse_roster(oversized_csv())


def test_oversized_csv_cli_uses_input_error_exit(tmp_path):
    path = tmp_path / "roster.csv"
    path.write_text(oversized_csv(), encoding="utf-8")
    done = subprocess.run([sys.executable, "-I", "-S", str(DEMO / "check_roster.py"),
                           str(DEMO / "hard/problem.json"), str(path)],
                          capture_output=True, text=True, encoding="utf-8", timeout=20)
    assert done.returncode == 2 and "FAIL input:" in done.stdout, (done.returncode, done.stdout, done.stderr)
    assert "field larger than field limit" in done.stdout and not done.stderr
