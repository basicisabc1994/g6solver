"""The answer checker accepts one JSON/CSV roster; manual Markdown stays separate."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[2] / "examples" / "roster"
SPEC = importlib.util.spec_from_file_location("answer_format_checker", DEMO / "check_roster.py")
CHECKER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECKER)
REFERENCE = json.loads((DEMO / "hard/expected.json").read_text(encoding="utf-8"))
PROBLEM = json.loads((DEMO / "hard/problem.json").read_text(encoding="utf-8"))
ROWS = REFERENCE["roster"]
MARKDOWN = "Day|Shift|Person\n---|---|---\n" + "\n".join(
    "|".join(row[key] for key in ("day", "shift", "person")) for row in ROWS)


def body(kind):
    if kind == "json":
        return json.dumps(ROWS)
    return "day,shift,person\n" + "\n".join(
        ",".join(row[key] for key in ("day", "shift", "person")) for row in ROWS)


def block(kind, payload=None):
    return f"```{kind}\n{body(kind) if payload is None else payload}\n```"


def answer(case, kind):
    good = block(kind)
    cases = {
        "one": good + "\n\n|Date|Hours|Overtime cents|\n|---|---|---|\n|2027-01-04|96|0|",
        "zero": MARKDOWN,
        "two": good + "\n" + block("csv" if kind == "json" else "json"),
        "malformed": block(kind, '[{"day":' if kind == "json" else "day,shift,person\nMonday,morning"),
        # LEAD NOTE 2026-12-04 (ruling C, clarified): TASK.md asks for exactly ONE block marked json or csv, so every
        # such block is the returned roster. A second one (even totals) is ambiguous, and one that does not parse is a
        # malformed returned roster: both fail extraction, so a complete draft block can never stand behind a broken
        # final (the broken-final case, in the fenced form). Blocks with other labels are not rosters.
        "other-code": "```python\nprint('audit')\n```\n" + good,
        "json-object": good + "\n```json\n{\"hours\": 96}\n```",
        "draft-malformed": good + "\nFinal revised roster:\n" + block(
            kind, "[" if kind == "json" else 'day,shift,person\n2027-01-04,early,"Ai'),
        "draft-broken-rows": good + "\nFinal revised roster:\n" + block(
            kind, '[{"day":"2027-01-04","shift":"early"}]' if kind == "json" else "day,shift,person\n2027-01-04,early"),
        "bare": body(kind),
        "quoted": block(kind, body(kind) if kind == "json" else '"day","shift","person"\n' + "\n".join(
            '"' + '","'.join(row[key] for key in ("day", "shift", "person")) + '"' for row in ROWS)),
        "bare-prose": "Final roster:\n" + body(kind) + "\nDone.",
        "unclosed": f"```{kind}\n{body(kind)}",
        "other-only": "```python\nprint('audit')\n```\n" + body(kind),
        "wrong-format": block(kind, MARKDOWN),
        # Ruling D (follow-up 2, review 2): fence nesting is not interpreted; a label is its first word in any case;
        # the one roster block must be closed, and its lines lose the opening fence's indentation.
        "unclosed-final": good + "\nFinal revised roster:\n```" + kind + "\n" + body(kind),
        "indented": "\n".join("   " + line for line in good.splitlines()),
        "upper-label": f"```{kind.upper()} title=roster\n{body(kind)}\n```",
        # The label is the WHOLE first word of the info string, compared exactly: json/example, json:example and
        # jsoné are other labels, so their blocks are not read, alone or beside the returned roster.
        "other-slash-only": f"```{kind}/example\n{body(kind)}\n```\nNo final roster delivered.",
        "other-colon-only": f"```{kind}:example\n{body(kind)}\n```\nNo final roster delivered.",
        "other-accent-only": f"```{kind}é\n{body(kind)}\n```\nNo final roster delivered.",
        "other-word-beside": f"```{kind}/example\n{body(kind)}\n```\n" + good,
        "control": good,
    }
    return cases[case]


CASES = [("one", True), ("zero", False), ("two", False), ("malformed", False),
         ("other-code", True), ("bare", True), ("quoted", True), ("bare-prose", False), ("unclosed", False),
         ("other-only", False), ("wrong-format", False), ("json-object", False), ("draft-malformed", False),
         ("draft-broken-rows", False), ("unclosed-final", False), ("indented", True), ("upper-label", True),
         ("other-slash-only", False), ("other-colon-only", False), ("other-accent-only", False),
         ("other-word-beside", True), ("control", True)]


@pytest.mark.parametrize("kind", ["json", "csv"])
@pytest.mark.parametrize("case,valid", CASES)
def test_returned_format_and_control(case, valid, kind):
    text = answer(case, kind)
    if valid:
        roster = CHECKER.parse_answer(text)
        assert roster == ROWS
        result = CHECKER.check(PROBLEM, roster)
        assert result["feasible"] and result["objective"] == 3540
    else:
        with pytest.raises(CHECKER.RosterParseError):
            CHECKER.parse_answer(text)
    # The same assignments in the prescribed block always remain the positive control.
    assert CHECKER.parse_answer(block(kind)) == ROWS


@pytest.mark.parametrize("kind", ["json", "csv"])
@pytest.mark.parametrize("case", ["control", "one", "zero", "two", "malformed", "bare", "other-code",
                                  "draft-malformed"])
def test_checker_answer_uses_local_extraction(tmp_path, case, kind):
    text = answer(case, kind)
    path = tmp_path / "answer.md"
    path.write_text(text, encoding="utf-8")
    done = subprocess.run(
        [sys.executable, "-I", "-S", str(DEMO / "check_roster.py"), str(DEMO / "hard/problem.json"),
         "--answer", str(path), "--expected", str(DEMO / "hard/expected.json"), "--json"],
        capture_output=True, text=True, encoding="utf-8", timeout=20)
    try:
        roster = CHECKER.parse_answer(text)
    except CHECKER.RosterParseError as exc:
        assert done.returncode == 2, done
        assert "no valid roster returned" in done.stdout
        assert str(exc) in done.stdout
    else:
        assert done.returncode == 0, done
        report = json.loads(done.stdout)
        assert report["feasible"] and report["objective"] == 3540
        assert CHECKER.check(PROBLEM, roster)["feasible"]
    assert not done.stderr


@pytest.mark.parametrize("scenario", ["hard", "impossible", "change"])
def test_seed_401_reproduces_generated_files(tmp_path, scenario):
    directory = DEMO / "hard" if scenario == "hard" else DEMO / "hard" / scenario
    command = [sys.executable, str(DEMO / "hard/generate.py"), "--seed", "401",
               "--output", str(tmp_path / "problem.json")]
    names = ["problem.json"]
    if scenario != "hard":
        command += ["--variant", scenario]
        names += ["RULES.md"]
    if scenario == "change":
        command += ["--baseline", str(DEMO / "hard/expected.json")]
        names += ["TASK.md", "baseline.json"]
    subprocess.run(command, check=True, capture_output=True, text=True)
    for name in names:
        assert (tmp_path / name).read_bytes() == (directory / name).read_bytes(), name
