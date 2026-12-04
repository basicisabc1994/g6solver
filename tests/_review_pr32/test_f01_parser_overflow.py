# Review 1 of PR #32, finding F01: text a model (or the repository) wrote makes ``investigate`` raise out of its caller.
# ``ast.parse`` raises MemoryError ("Parser stack overflowed") on a long chain of unary operators (Python 3.12 here);
# ``_admit`` catches (ValueError, TypeError, SyntaxError, RecursionError) and ``investigate`` catches
# (OSError, ValueError, CopyNotRun, RepoRefused), so neither holds it and the partial report is lost.
from __future__ import annotations

import pytest

#: 20 kB of source, far inside MAX_SOURCE_BYTES (256 kB) and change_map.MAX_FILE_BYTES (100 kB).
OVERFLOW = "x = " + "-" * 20_000 + "1\n"
BODY = "def test_probe():\n    assert True\n"


def test_finding_a_probe_source_that_overflows_the_parser_is_refused_not_raised(kit):
    record = kit.probe()
    try:
        report, _ = kit.investigate([kit.write_round([record], {"symptom": OVERFLOW + BODY})])
    except MemoryError as exc:
        pytest.fail(f"investigate raised out of its caller on one probe file: MemoryError: {exc}")
    assert not kit.runs
    assert report.refused and report.stop_reason


def test_control_a_probe_source_with_a_syntax_error_is_refused_and_a_report_returned(kit):
    record = kit.probe()
    report, _ = kit.investigate([kit.write_round([record], {"symptom": "x = " + "(" * 5000 + ")" * 5000 + "\n" + BODY})])
    assert not kit.runs
    assert report.refused and report.stop_reason == "no new probes"


def test_finding_a_changed_repository_file_that_overflows_the_parser_does_not_raise(kit):
    (kit.root / "calc.py").write_text(OVERFLOW + "def add(a, b):\n    return a + b\n", encoding="utf-8")
    try:
        report, session = kit.investigate([kit.write_round([])])
    except MemoryError as exc:
        pytest.fail(f"investigate raised out of its caller on one repository file: MemoryError: {exc}")
    assert report.stop_reason


def test_control_a_changed_repository_file_with_a_syntax_error_still_gives_a_report(kit):
    (kit.root / "calc.py").write_text("def add(a, b:\n    return a + b\n", encoding="utf-8")
    report, session = kit.investigate([kit.write_round([])])
    assert report.rounds == 1 and report.stop_reason == "no new probes"
