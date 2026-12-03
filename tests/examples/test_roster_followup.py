"""Parser regressions and controls; parsing never changes scheduling rules."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[2] / "examples" / "roster"
SPEC = importlib.util.spec_from_file_location("followup_checker", DEMO / "check_roster.py")
PARSER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PARSER)
ROW = {"day": "Monday", "shift": "morning", "person": "Ava"}
TABLE = "|Day|Shift|Person|\n|---|---|---|\n|Monday|morning|Ava|"


@pytest.mark.parametrize("outer", ["both", "neither", "leading", "trailing", "last_row"])
def test_optional_outer_pipes(outer):
    lines = TABLE.splitlines()
    if outer == "last_row":
        lines[-1] = lines[-1][1:-1]
    elif outer != "both":
        lines = [line[(1 if outer in ("neither", "trailing") else 0):
                      (-1 if outer in ("neither", "leading") else None)] for line in lines]
    assert PARSER.parse_roster("\n".join(lines)) == ([ROW], {})


@pytest.mark.parametrize("bad", [
    "Day|Shift|Person\nMonday|morning|Ava",
    "Day|Shift|Person\n---|---|---\nMonday|morning|Ava|extra",
    TABLE + "\n\n" + TABLE.replace("|Day", "Day"),
])
def test_optional_pipes_keep_separator_columns_and_ambiguity_refusals(bad):
    with pytest.raises(ValueError):
        PARSER.parse_roster(bad)


@pytest.mark.parametrize("prefix,suffix", [
    ("Full roster below.", ""),
    ("[Full roster](#roster)", ""),
    ("[Full roster](#roster)", "\n\n[End of roster]"),
])
def test_markdown_prose_prefix(prefix, suffix):
    assert PARSER.parse_roster(prefix + "\n\n" + TABLE + suffix) == ([ROW], {})


@pytest.mark.parametrize("text", [
    json.dumps([ROW])[:-1],
    '[{"day":"lost","day":"Monday","shift":"morning","person":"Ava"}]',
    "[" * 10000 + "]" * 10000,
    "[\n" + TABLE + "\n]",
])
def test_real_json_refusals(text):
    with pytest.raises(ValueError):
        PARSER.parse_roster(text)


def test_json_control():
    assert PARSER.parse_roster(json.dumps([ROW])) == ([ROW], {})


def test_hidden_second_broken_final_roster_is_ambiguous():
    reference = json.loads((DEMO / "hard/expected.json").read_text(encoding="utf-8"))
    problem = json.loads((DEMO / "hard/problem.json").read_text(encoding="utf-8"))
    broken = reference["roster"][1:]
    assert PARSER.check(problem, broken)["rules"]["coverage"]

    def table(rows):
        return "|Day|Shift|Person|\n|---|---|---|\n" + "\n".join(
            f"|{row['day']}|{row['shift']}|{row['person']}|" for row in rows)

    draft, final = table(reference["roster"]), table(broken)
    parsed, _ = PARSER.parse_roster(draft)
    assert PARSER.check(problem, parsed)["feasible"]
    with pytest.raises(ValueError, match="exactly one"):
        PARSER.parse_roster(draft + "\n\nFinal roster | revised\n" + final)


@pytest.mark.parametrize("prefix", [
    "Roster | overview", "[Roster | notes](#roster)", "Roster overview", "[Roster notes](#roster)",
])
@pytest.mark.parametrize("outer", [True, False], ids=["outer", "no_outer"])
def test_adjacent_prose_before_header(prefix, outer):
    table = TABLE if outer else "\n".join(line[1:-1] for line in TABLE.splitlines())
    assert PARSER.parse_roster(prefix + "\n" + table) == ([ROW], {})


@pytest.mark.parametrize("prose", ["Final roster | revised", "Final revised roster"])
@pytest.mark.parametrize("gap", ["\n", "\n\n"], ids=["adjacent", "blank"])
def test_prose_between_two_rosters_is_ambiguous(prose, gap):
    with pytest.raises(ValueError, match="exactly one"):
        PARSER.parse_roster(TABLE + gap + prose + "\n" + TABLE)


@pytest.mark.parametrize("separator", ["", "\n|---|---|---|"])
def test_header_needs_immediate_separator(separator):
    text = "|Day|Shift|Person|" + separator + "\n|Monday|morning|Ava|"
    if separator:
        assert PARSER.parse_roster(text) == ([ROW], {})
    else:
        with pytest.raises(ValueError):
            PARSER.parse_roster(text)


def test_header_without_separator_in_prose_is_not_a_second_table():
    assert PARSER.parse_roster("Day|Shift|Person\nExplanatory text.\n" + TABLE) == ([ROW], {})


@pytest.mark.parametrize("separator", ["|---|oops|---|", "|---|---|", "|--::|---|---|", "---"])
@pytest.mark.parametrize("second", [False, True], ids=["single_control", "second"])
def test_malformed_separator_never_hides_a_roster(separator, second):
    malformed = TABLE.replace("|---|---|---|", separator)
    text = TABLE + "\n\nFinal revised roster:\n" + malformed if second else malformed
    with pytest.raises(ValueError, match="table|separator|columns"):
        PARSER.parse_roster(text)


@pytest.mark.parametrize("explanation", ["Explanatory text."])
def test_supported_header_followed_by_explanation_stays_prose(explanation):
    assert PARSER.parse_roster("Day|Shift|Person\n" + explanation + "\n" + TABLE) == ([ROW], {})


def test_supported_header_followed_by_pipe_explanation_is_refused():
    # Lead ruling A: any pipe line after a supported header is a separator attempt.
    with pytest.raises(ValueError):
        PARSER.parse_roster("Day|Shift|Person\nExplanatory text | more notes.\n" + TABLE)
