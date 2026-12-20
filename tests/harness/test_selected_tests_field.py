# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 The G6 authors

"""The report's "Selected tests" lines come from the review's own selection-audit field (0.5.0), never from a search
of the unknowns' text: an unknown that holds a check id with the audit's words is not listed there (the known limit
limit-report-selected-tests-by-text). Every audit line stays in the unknowns as before. A review saved without the
field, as 0.4.0 wrote it, renders as it did then (lead ruling 2026-12-06)."""
from __future__ import annotations

import asyncio
import subprocess
from copy import deepcopy
from pathlib import Path

import pytest

from g6.harness import patch_report, patch_review as review
from g6.workforce import repo_tests as rt
from tests.harness.test_patch_review import result

EXTRA = "tests/test_a.py::test_x[selected files did not load]"
EXAMPLE = f"extra test {EXTRA} did not run to a pass: failed"   # the limit's own example, word for word
AUDIT = "1 selected files did not load the changed code: tests/test_b.py"
HEAD = "Selected tests (static imports;"


def listed(report: str) -> list[str]:
    """The lines the report lists under Selected tests (its last section)."""
    if HEAD not in report:
        return []
    return [line for line in report.split(HEAD, 1)[1].splitlines()[1:] if line.startswith("- ")]


def shown(text: str) -> str:
    return "- " + patch_report.code(text, None)


# --- the report, from an assessment ----------------------------------------------------------------------------------


def test_the_limit_s_example_is_not_listed_once_the_review_wrote_its_selection_audit():
    assessment = {"outcome": "insufficient_evidence", "unknowns": [EXAMPLE, AUDIT],
                  "scope": {"selection_audit": [{"kind": "not_loaded", "line": AUDIT}]}}
    assert listed(patch_report.render(assessment)) == [shown(AUDIT)]


def test_a_review_saved_without_the_field_renders_as_0_4_0_did():
    # lead ruling 2026-12-06: a record 0.4.0 wrote has no selection_audit, and its report does not change
    assessment = {"outcome": "insufficient_evidence", "unknowns": [EXAMPLE, AUDIT]}
    assert listed(patch_report.render(assessment)) == [shown(EXAMPLE), shown(AUDIT)]


def test_only_the_audit_s_loading_lines_are_listed_in_its_order():
    # a file that ran to no result is listed from scope.checks_skipped, as before; its audit line is not listed twice
    audit = [{"kind": "not_loaded", "line": AUDIT},
             {"kind": "loading_unknown", "line": "tests/test_c.py: changed-code loading unknown; not counted"},
             {"kind": "no_result", "line": "tests/test_d.py: not run (time budget)"}]
    assessment = {"outcome": "insufficient_evidence", "unknowns": [one["line"] for one in audit],
                  "scope": {"selection_audit": audit}}
    assert listed(patch_report.render(assessment)) == [shown(AUDIT), shown(audit[1]["line"])]


# --- the review writes the field where it adds the audit to the unknowns ----------------------------------------------

PATH = "tests/harness/test_selected_tests_field.py"
NODE = PATH + "::test_stated"
OTHER = "tests/test_other.py"


def reviewed(monkeypatch, ids):
    """The review's real tier 1, selection audit, reply and report; every run and repository read is recorded."""
    from g6.harness import change_map, library_review_gate
    from g6.harness.workflow import evidence

    runs = {PATH: {**result([PATH + "::test_ok"]), "loaded_inside": {}, "loaded_outside": {}, "loaded_complete": True},
            OTHER: result([OTHER + "::test_ok"])}   # no loading telemetry: loading unknown

    def execute(root, ran, **kw):
        return result([NODE]) if ran == [NODE] else runs[ran[0]]

    for name, value in {"related_texts": ({}, {}), "test_related": [], "loadable_changes": {},
                        "ignored_inputs": rt.Ignored((), {}, True), "diff_text": ""}.items():
        monkeypatch.setattr(rt, name, lambda *a, _value=value, **kw: _value)
    monkeypatch.setattr(rt, "derive_tests", lambda *a, **kw: ([PATH, OTHER], 0))
    monkeypatch.setattr(library_review_gate, "apply_review", lambda *a: None)
    monkeypatch.setattr(evidence, "capture_sources", lambda *a: {})
    monkeypatch.setattr(review, "_check_shas", lambda *a: {NODE: "c" * 64})
    monkeypatch.setattr(review, "_execute", execute)
    # LEAD NOTE 2026-12-07: in the 0.5.0 integration _at_base also takes the environmental keyword (the
    # environment-failure lane); the stand-in accepts it and still returns no follow-up.
    monkeypatch.setattr(review, "_at_base", lambda *a, **kw: [])
    monkeypatch.setattr(review, "_run_again", lambda *a: {})
    monkeypatch.setattr(review, "_closing", lambda *a, **kw: ({NODE: False}, [], {}))
    monkeypatch.setattr(review, "_gate", lambda *a: {"receipts": [], "findings": []})
    monkeypatch.setattr(review, "_change_neighbourhood", lambda *a, **kw: change_map.empty())
    change = rt.Change(Path.cwd(), "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    req = review.Requirement(id="R1", text="Keep the sum", checks=[NODE], kind="preserve")
    now = review.time.monotonic()
    return review._assess(Path.cwd(), change, [req], ids, [NODE], {NODE: NODE}, {}, "a" * 64, "sum", "", {},
                          deadline=now + 30, limit=now + 40, started=now)["assessment"]


def test_the_review_lists_its_audit_by_the_field_and_keeps_every_unknown(monkeypatch):
    extra = f"extra test {EXTRA} did not run to a pass: missing"   # no such file on the tree
    assessment = reviewed(monkeypatch, [NODE, EXTRA])
    audit = [{"kind": "not_loaded", "line": f"1 selected files did not load the changed code: {PATH}"},
             {"kind": "loading_unknown", "line": f"{OTHER}: changed-code loading unknown; not counted"}]
    report = listed(assessment["report"])
    assert shown(extra) not in report, report
    assert [line for line in report if line in map(shown, (one["line"] for one in audit))] == [
        shown(one["line"]) for one in audit]
    assert assessment["scope"]["selection_audit"] == audit
    assert extra in assessment["unknowns"]
    assert all(one["line"] in assessment["unknowns"] for one in audit)   # nothing left the unknowns
    old = deepcopy(assessment)   # the same review as 0.4.0 saved it: chosen by the search, the example included
    del old["scope"]["selection_audit"]
    assert listed(patch_report.render(old)) == [*report[:-2], shown(extra), *report[-2:]]


def test_without_a_check_id_that_holds_the_words_the_report_is_as_0_4_0_rendered_it(monkeypatch):
    assessment = reviewed(monkeypatch, [NODE])
    old = deepcopy(assessment)
    del old["scope"]["selection_audit"]
    assert patch_report.render(assessment) == patch_report.render(old) == assessment["report"]
    assert len(listed(assessment["report"])) == 4   # two selected files and their two audit lines


# --- the way a person reaches it: the MCP tool, then its job -----------------------------------------------------------


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.mark.usefixtures("declared_mcp_grants")
def test_over_mcp_the_limit_s_example_is_not_listed_and_a_real_audit_line_is(tmp_path, monkeypatch):
    pytest.importorskip("fastmcp")
    from fastmcp import Client

    from g6.mcp import build_server
    from tests.core.test_mcp_mission import data, finished
    from tests.harness.test_patch_report import BAD, GOOD, SUM, TEST, _runs

    (tmp_path / "calc.py").write_text(BAD, encoding="utf-8")
    (tmp_path / "test_calc.py").write_text(TEST, encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
         "commit", "-qm", "base")
    (tmp_path / "calc.py").write_text(GOOD, encoding="utf-8")
    monkeypatch.setenv("G6_MCP_SENSITIVE", "patch_review.review")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setenv("G6_W1_MODEL_FREE_PROBES", "off")
    _runs(monkeypatch)   # recorded runs: no test process, no operating-system boundary
    # restated (lead ruling, 0.5.1): since 0.5.0 a parameter id holds only letters, digits, '_', '.' or '-', so a
    # review can no longer be given the limit's spaced example; the nearest id it accepts carries the same words.
    extra_id = "tests/test_a.py::test_x[selected-files-did-not-load]"

    async def flow():
        async with Client(build_server()) as client:
            job = data(await client.call_tool("g6_review_patch", {
                "repo": str(tmp_path), "task": "t", "requirements": SUM, "tests": [extra_id],
                "search": {"propose": False}}))
            return await finished(client, job), await finished(client, job, detail="full")

    short, full = asyncio.run(flow())
    extra = f"extra test {extra_id} did not run to a pass: missing"
    loading = "test_calc.py: changed-code loading unknown; not counted"   # the recorded run gives no loading record
    report = listed(short["assessment"]["report"])
    assert shown(extra) not in report, report
    assert shown(loading) in report, report
    assert extra in short["assessment"]["unknowns"] and loading in short["assessment"]["unknowns"]
    assert full["assessment"]["scope"]["selection_audit"] == [{"kind": "loading_unknown", "line": loading}]
