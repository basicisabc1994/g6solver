"""Non-candidate controls: whole values, exact joins, provenance and aggregate counts."""
import copy
import json
import os
import shlex

import pytest
from g6.harness import completion_loop as loop, investigator as inv, patch_report


def result(ident="rule", path="tests/test_rule.py"):
    return inv.ProbeResult(probe=inv.Probe(id=ident, kind="symptom", path=path,
        quotes=["add returns the sum"], target="calc.add", rationale="check"), quotes_verified=False,
        base="failed", patch="failed", receipts=inv.Receipts(base="b", patch="p"),
        written_by="investigator", round=1).model_dump(mode="json")


def surfaces(report):
    token = loop._STOP_INVESTIGATION.set({"report": report})
    try:
        prefix = loop._reproduction_prefix()
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    return [prefix, report.markdown(), "\n".join(patch_report._investigated(report.model_dump(mode="json")))]


@pytest.mark.parametrize("value", [
    "api_key = 'synthetic-secret-value'", "Bearer ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "-----BEGIN " "PRIVATE KEY-----\nsynthetic payload\n-----END PRIVATE KEY-----",
    "sk-" + "A" * 24, "github_pat_" + "A" * 24,
    "prefixghp_" + "a" * 24 + "suffix",
])
def test_independent_g6_notes_scrub_whole_known_secret(value):
    report = inv.InvestigationReport(results=[result("a", "tests/two  spaces/test_rule.py")],
                                    not_reached=[value])
    original = copy.deepcopy(report.model_dump(mode="json"))
    expected = loop._seen(value).masked()
    assert expected != value
    for text in surfaces(report):
        assert value not in text
        assert "[REDACTED]" in text
    assert report.model_dump(mode="json") == original


@pytest.mark.parametrize("path,kept", [
    ("tests/caf\u00e9/test_rule.py", True), ("tests/cafe\u0301/test_rule.py", True),
    ("tests/one space/test_rule.py", True), ("tests/two  spaces/test_rule.py", False),
    ("tests/a\u00a0b/test_rule.py", False), ("tests/a\u200bb/test_rule.py", False),
    ("tests/a\x7fb/test_rule.py", False), ("tests/" + "x" * 101 + "/test_rule.py", True),
    ("tests/" + "x" * 102 + "/test_rule.py", False),
])
def test_identifier_gate_matches_exact_report_transform(path, kept):
    record = result(path=path)
    assert (patch_report._code_text(loop._seen(path).masked(), 120) == path) is kept
    assert loop._displayable_reproductions([record]) == (([record], 0) if kept else ([], 1))


def test_provenance_survives_json_and_notes_do_not_increment_result_count():
    records = [result("p" + str(i), "tests/test_p" + str(i) + ".py") for i in range(8)]
    records[2]["probe"]["path"] = "tests/two  spaces/test_p2.py"
    report = inv.InvestigationReport(results=records, not_reached=["p2 remains an independent G6 disclosure"])
    loop._investigation_evidence(report, "task")
    report = inv.InvestigationReport.model_validate_json(report.model_dump_json())
    original = copy.deepcopy(report.model_dump(mode="json"))
    prefix, markdown, rendered = surfaces(report)
    data = json.loads(prefix.split("\n", 2)[2])
    assert len(data["results"]) == 6 and data["results_dropped"] == 2
    assert sum(data["results_dropped_reasons"].values()) == 1
    assert "p2 remains an independent G6 disclosure" in data["not_reached"]
    # Per-note explanations are distinct from the aggregate result count.
    for text in (markdown, rendered):
        assert "p2: no binding" not in text
    assert "1 result omitted: no binding" in markdown
    assert report.model_dump(mode="json") == original


@pytest.mark.parametrize("value", ["tests/test_rule.py", "A_Z-9/@%+=:,./test_rule.py", "-x", "@args"])
def test_s5_safe_tokens_are_byte_exact(value):
    assert patch_report._pytest_argument(value) == value


@pytest.mark.parametrize("value", ["tests/one space/test_rule.py", "tests/it's/test_rule.py", "tests/$HOME/test_rule.py",
    "tests/`tick`/test_rule.py", "tests/a;b/test_rule.py", "tests/*/test_rule.py", "tests/\"x\"/test_rule.py"])
def test_s5_unsafe_tokens_have_platform_quoting(value):
    expected = "'" + value.replace("'", "''") + "'" if os.name == "nt" else shlex.quote(value)
    assert patch_report._pytest_argument(value) == expected
    if os.name != "nt":
        assert shlex.split(patch_report._pytest_argument(value)) == [value]
