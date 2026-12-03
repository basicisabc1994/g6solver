"""Headers discover roster tables; malformed separators fail input."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[2] / "examples" / "roster"
SPEC = importlib.util.spec_from_file_location("followup2_checker", DEMO / "check_roster.py")
PARSER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PARSER)
ROW = {"day": "Monday", "shift": "morning", "person": "Ava"}
HEADERS = [
    ("Day|Shift|Person", "Monday|morning|Ava"),
    ("Day|Shift|People", "Monday|morning|Ava"),
    ("Day|Morning|Evening", "Monday|Ava|-"),
    ("Day|Early|Late|Night", "Monday|Ava|-|-"),
]


def table(header, row, separator=None):
    return "\n".join([header, separator or "|".join(["---"] * len(header.split("|"))), row])


@pytest.mark.parametrize("header,row", HEADERS)
@pytest.mark.parametrize("bad_cell", ["---x", "\u2014", "___", "arbitrary text"])
def test_any_pipe_separator_after_supported_header_is_validated(header, row, bad_cell):
    draft = table(header, row)
    separator = "|".join([bad_cell] * len(header.split("|")))
    with pytest.raises(ValueError):
        PARSER.parse_roster(draft + "\n\nFinal revised roster:\n" + table(header, row, separator))


@pytest.mark.parametrize("header,row", HEADERS)
def test_control_single_table_and_header_mention(header, row):
    expected = [{**ROW, "shift": "early"}] if "Early" in header else [ROW]
    assert PARSER.parse_roster(table(header, row)) == (expected, {})
    mention = header + "\nExplanatory text without pipes.\n"
    assert PARSER.parse_roster(mention + table(header, row)) == (expected, {})


@pytest.mark.parametrize("header,row", HEADERS)
@pytest.mark.parametrize("separator", ["---", "\u2014", "\u2212", "___", " : -- _ "])
@pytest.mark.parametrize("second", [False, True], ids=["single", "second"])
def test_no_pipe_separator_attempt_is_rejected(header, row, separator, second):
    malformed = table(header, row, separator)
    text = table(header, row) + "\n\nFinal roster:\n" + malformed if second else malformed
    with pytest.raises(ValueError, match="table|separator|columns"):
        PARSER.parse_roster(text)


@pytest.mark.parametrize("header,row", HEADERS)
def test_control_single_table_with_surrounding_prose(header, row):
    expected = [{**ROW, "shift": "early"}] if "Early" in header else [ROW]
    text = "Here is the roster.\n\n" + table(header, row) + "\n\nEnd of roster."
    assert PARSER.parse_roster(text) == (expected, {})


@pytest.mark.parametrize("header,row", HEADERS)
@pytest.mark.parametrize("outside_row", ["2027-01-04|early|Aisha", "2027-01-04|Aisha|-|-"])
@pytest.mark.parametrize("before", [True, False], ids=["before", "after"])
@pytest.mark.parametrize("outer_pipes", [False, True])
def test_roster_shaped_row_outside_table_is_rejected(header, row, outside_row, before, outer_pipes):
    if outer_pipes:
        outside_row = "|" + outside_row + "|"
    roster = table(header, row)
    text = outside_row + "\n\n" + roster if before else roster + "\n\nFinal notes:\n" + outside_row
    with pytest.raises(ValueError, match="table"):
        PARSER.parse_roster(text)


@pytest.mark.parametrize("header,row", HEADERS)
def test_control_prose_merely_mentions_a_date(header, row):
    expected = [{**ROW, "shift": "early"}] if "Early" in header else [ROW]
    text = table(header, row) + "\n\nThe roster starts on 2027-01-04 | please review | thanks."
    assert PARSER.parse_roster(text) == (expected, {})
