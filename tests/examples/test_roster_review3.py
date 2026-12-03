"""Malformed answers fail as inputs, with paired controls for every roster format."""
from __future__ import annotations

import csv
import importlib.util
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[2] / "examples" / "roster"
SPEC = importlib.util.spec_from_file_location("repair3_score", DEMO / "score_runs.py")
SCORER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SCORER)
PARSER = SCORER.parser_module
ROW = {"day": "Monday", "shift": "morning", "person": "Ava"}
LONG = "|Day|Shift|Person|\n|---|---|---|\n|Monday|morning|Ava|"
PEOPLE = LONG.replace("Person", "People")
CAFE = "|Day|Morning|Evening|\n|---|---|---|\n|Monday|Ava|-|"
WARD = "|Day|Early|Late|Night|\n|---|---|---|---|\n|2027-01-04|Ada|-|—|"
CSV = 'day,shift,person\nMonday,morning,"Ava"'
JSON = json.dumps([ROW])

# Each malformed input has a nearby well-formed control; none depends on a rule change.
CASES = [
    ("csv_unterminated", CSV[:-1], CSV),
    ("csv_short", "day,shift,person\nMonday,morning", CSV),
    ("csv_extra", CSV + ",extra", CSV),
    ("csv_after_quote", CSV + "junk", CSV),
    ("csv_bare_quote", 'day,shift,person\nMonday,morning,Av"a', CSV),
    ("csv_blank_record", CSV + '\n\nTuesday,morning,"Ava"', CSV + '\nTuesday,morning,"Ava"'),
    ("csv_oversized", "day,shift,person\nMonday,morning," + "A" * (csv.field_size_limit() + 1), CSV),
    ("json_deep", "[" * 10000 + "]" * 10000, JSON),
    ("json_unterminated", JSON[:-1], JSON),
    ("json_trailing", JSON + " trailing", JSON),
    ("json_shape", "[[[]]]", JSON),
    ("json_short_row", '[{"day":"Monday","shift":"morning"}]', JSON),
    ("json_extra_row", json.dumps([{**ROW, "extra": "discard me"}]), JSON),
    ("json_nontext", json.dumps([{**ROW, "person": None}]), JSON),
    ("json_duplicate_row_key", '[{"day":"lost","day":"Monday","shift":"morning","person":"Ava"}]', JSON),
    ("json_duplicate_roster", '{"roster":[null],"roster":' + JSON + "}", '{"roster":' + JSON + "}"),
    ("json_nonfinite", '{"roster":[],"claimed_cost":NaN,"claimed_cost":"0.00"}',
     '{"roster":[],"claimed_cost":"0.00"}'),
    ("markdown_long_short", LONG.rsplit("|", 2)[0] + "|", LONG),
    ("markdown_long_extra", LONG + "extra|", LONG),
    ("markdown_long_separator", LONG.replace("|---|---|---|", "|---|---|"), LONG),
    ("markdown_long_missing_leading_pipe", LONG + "\nTuesday|morning|Ava|", LONG + "\n|Tuesday|morning|Ava|"),
    ("markdown_people_empty_day", PEOPLE + "\n||morning|-|", PEOPLE + "\n|Tuesday|morning|-|"),
    ("markdown_people_empty_shift", PEOPLE + "\n|Tuesday||-|", PEOPLE + "\n|Tuesday|morning|-|"),
    ("markdown_people_empty_member", PEOPLE.replace("Ava|", "Ava,|"), PEOPLE),
    ("cafe_short", CAFE.rsplit("|", 2)[0] + "|", CAFE),
    ("cafe_extra", CAFE + "extra|", CAFE),
    ("cafe_empty_day", CAFE + "\n||-|-|", CAFE + "\n|Tuesday|-|-|"),
    ("cafe_missing_leading_pipe", CAFE + "\nTuesday|Ava|-|", CAFE + "\n|Tuesday|Ava|-|"),
    ("cafe_empty_member", CAFE.replace("Ava|", "Ava,|"), CAFE),
    ("ward_short", WARD.rsplit("|", 2)[0] + "|", WARD),
    ("ward_extra", WARD + "extra|", WARD),
    ("ward_empty_day", WARD + "\n||-|-|-|", WARD + "\n|2027-01-05|-|-|-|"),
    ("ward_bad_separator", WARD.replace("|---|---|---|---|", "|---|---|oops|---|"), WARD),
    ("markdown_ambiguous", LONG + "\n\n" + LONG, LONG),
]


@pytest.mark.parametrize("name,bad,control", CASES, ids=[case[0] for case in CASES])
def test_malformed_answer_is_value_error(name, bad, control):
    with pytest.raises(ValueError):
        PARSER.parse_roster(bad)


@pytest.mark.parametrize("name,bad,control", CASES, ids=[case[0] for case in CASES])
def test_paired_control_keeps_every_assignment(name, bad, control):
    rows, _ = PARSER.parse_roster(control)
    expected = ([{"day": "2027-01-04", "shift": "early", "person": "Ada"}]
                if name.startswith("ward_") else [] if name == "json_nonfinite" else [ROW])
    if name in ("csv_blank_record", "markdown_long_missing_leading_pipe", "cafe_missing_leading_pipe"):
        expected = [ROW, {**ROW, "day": "Tuesday"}]
    assert rows == expected


@pytest.mark.parametrize("value", [None, 1, b"[]", [ROW], {"roster": [ROW]}])
def test_nontext_input_is_value_error(value):
    with pytest.raises(ValueError):
        PARSER.parse_roster(value)


@pytest.mark.parametrize("error", [RecursionError, OverflowError, MemoryError, TypeError, RuntimeError])
def test_json_decode_exceptions_are_value_errors(monkeypatch, error):
    def broken_decoder(*args, **kwargs):
        raise error("synthetic decoder failure")

    monkeypatch.setattr(PARSER.json, "loads", broken_decoder)
    with pytest.raises(ValueError, match="synthetic decoder failure"):
        PARSER.parse_roster(JSON)


def full_answer(kind):
    reference = json.loads((DEMO / "hard/expected.json").read_text(encoding="utf-8"))
    rows = reference["roster"]
    if kind == "json":
        return json.dumps(rows)
    if kind == "csv":
        stream = io.StringIO()
        writer = csv.DictWriter(stream, fieldnames=["day", "shift", "person"], quoting=csv.QUOTE_ALL)
        writer.writeheader()
        writer.writerows(rows)
        return stream.getvalue().strip()
    return "|Day|Shift|Person|\n|---|---|---|\n" + "\n".join(
        "|" + "|".join(row[k] for k in ("day", "shift", "person")) + "|" for row in rows)


def recording(root, kind, text):
    folder = root / "hard-without-1"
    folder.mkdir()
    for target, source in (("problem.json", "problem.json"), ("prompt.md", "TASK.md")):
        (folder / target).write_bytes((DEMO / "hard" / source).read_bytes())
    meta = {"started_at": "2026-12-03T10:00:00+00:00", "ended_at": "2026-12-03T10:01:00+00:00",
            "completion": "answered", "interventions": 0, "model": "synthetic", "machine": "synthetic",
            "python": sys.version, "ortools": "unused", "session_id": "synthetic", "environment_manifest": "manifest.json"}
    for name, content in (("metadata.json", json.dumps(meta)), ("manifest.json", "{}"),
                          ("answer.md", "synthetic answer"), ("transcript.txt", "synthetic answer"),
                          (f"roster.{kind}", text)):
        # Exact bytes: write_text would turn the CSV writer's \r\n into \r\r\n on Windows, which the strict reader
        # rightly refuses as malformed.
        (folder / name).write_bytes(content.encode("utf-8"))
    return folder / f"roster.{kind}"


@pytest.mark.parametrize("kind", ["csv", "json", "md"])
@pytest.mark.parametrize("malformed", [True, False], ids=["malformed", "control"])
def test_checker_and_scorer_use_input_error_path(tmp_path, kind, malformed):
    text = full_answer(kind)
    if malformed:
        text = {"csv": text[:-1], "json": "[" * 10000 + "]" * 10000,
                "md": text + "\n|2027-01-31|night|Uma|extra|"}[kind]
    path = recording(tmp_path, kind, text)
    done = subprocess.run([sys.executable, "-I", "-S", str(DEMO / "check_roster.py"),
                           str(DEMO / "hard/problem.json"), str(path)],
                          capture_output=True, text=True, encoding="utf-8", timeout=20)
    result = SCORER.score_all(tmp_path)
    assert len(result["runs"]) == 22
    assert sum(row["status"] == "not_run" for row in result["runs"]) == 21
    if malformed:
        assert done.returncode == 2 and "FAIL input:" in done.stdout and not done.stderr
        assert result["runs"][0]["status"] == "record_error"
        assert result["summaries"][0]["record_errors"] == 1
    else:
        assert done.returncode == 0 and not done.stderr
        assert result["runs"][0]["verified"]
        assert result["summaries"][0]["record_errors"] == 0


@pytest.mark.parametrize("kind", ["csv", "json", "md"])
def test_full_roster_control_is_feasible(kind):
    rows, _ = PARSER.parse_roster(full_answer(kind))
    problem = json.loads((DEMO / "hard/problem.json").read_text(encoding="utf-8"))
    assert len(rows) == 337
    assert PARSER.check(problem, rows)["feasible"]


def test_unrelated_pay_table_and_pipe_prose_control():
    text = LONG + "\n\nPay:\n|Person|Hours|Pay|\n|---|---|---|\n|Ava|4|100|\nPay | hours explained."
    assert PARSER.parse_roster(text) == ([ROW], {})
