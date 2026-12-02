# SPDX-License-Identifier: Apache-2.0
from g6.harness.patch_report import completion_report, render

import pytest


def test_a_report_attributes_asserted_test_counts():
    report = render({"outcome": "insufficient_evidence", "scope": {"checks_run": [
        {"check": "stated checks and extra tests", "verdict": "passed", "passed": 3,
         "evidence_status": "asserted"}]}})
    assert "the agent reports 3 passed; G6 did not run it" in report
    assert "tests passed" not in report.lower()


def test_a_report_preserves_observed_run_words():
    report = render({"outcome": "supported_within_scope", "scope": {"checks_run": [
        {"check": "stated checks and extra tests", "verdict": "passed", "passed": 3,
         "evidence_status": "observed_by_g6"}]}})
    assert "the stated checks: `passed`" in report


@pytest.mark.parametrize("section", ["headline", "demonstrated", "base", "proposed", "confirmed"])
def test_all_sections_attribute_assertions(section):
    assessment = {"outcome": "supported_within_scope", "evidence_status": "asserted", "completion": {},
                  "scope": {"checks_run": []}}
    if section in {"demonstrated", "base"}:
        assessment["completion"]["demonstrated"] = [{"requirement": "R1", "checks": ["tests/test_sum.py::test_sum"]}]
        assessment["scope"]["checks_run"] = [{"check": "stated checks at the base commit", "verdict": "passed",
            "outcomes": {"tests/test_sum.py::test_sum": "failed"}, "passed": 3}]
    elif section == "proposed":
        assessment["completion"]["activities"] = [{"activity": "proposed check", "check": "probe", "result": "passed"}]
    elif section == "confirmed":
        assessment["confirmed_expectations"] = {"expectations": [{"question": {}, "answer": {},
                                                                  "check": {"result": "passed"}}]}
    report = render(assessment)
    assert "G6 did not run it" in report
    assert "every requirement passed" not in report
    assert "passes on the patch" not in report
    assert "checks fail at the base" not in report


def test_missing_status_and_nested_data_do_not_establish_observation():
    report = render({"outcome": "supported_within_scope", "scope": {"checks_run": [
        {"check": "stated checks and extra tests", "verdict": "passed", "passed": 3,
         "data": {"evidence_status": "observed_by_g6"}}]}})
    assert "the agent reports 3 passed; G6 did not run it" in report
    assert "every requirement passed" not in report


def test_completion_loop_attributes_asserted_review_results():
    report = completion_report({"evidence_status": "asserted", "reason": "cap", "repairs": 1,
        "reviews": [{"n": 1, "file": "probe.py", "rule": "sum", "why": "counterexample",
                     "verdict": "defect", "results": {"probe.py": "failed"}},
                    {"n": 2, "file": "probe.py", "rule": "sum", "verdict": "clean",
                     "results": {"probe.py": "passed"}}]}, "")
    assert "G6 did not run it" in report
    assert "its test passes now" not in report


def test_mixed_report_does_not_claim_all_requirements_were_observed():
    report = render({"outcome": "supported_within_scope", "evidence_status": "observed_by_g6", "scope": {
        "checks_run": [{"check": "stated checks and extra tests", "verdict": "passed", "passed": 3,
                        "evidence_status": "asserted"}]}})
    assert "every requirement passed" not in report
    assert "the agent reports 3 passed; G6 did not run it" in report


def test_asserted_loop_keeps_each_reported_result_visible():
    report = completion_report({"reason": "cap", "repairs": 1, "reviews": [
        {"n": 1, "file": "probe.py", "rule": "sum", "verdict": "clean", "results": {"probe.py": "passed"}}]}, "")
    assert "probe.py" in report
    assert "sum" in report
    assert "the agent reports" in report


def test_asserted_run_with_some_passing_tests_does_not_hide_its_failure():
    report = render({"outcome": "defect_detected", "scope": {"checks_run": [
        {"check": "stated checks and extra tests", "verdict": "failed", "passed": 3, "failed": 1}]}})
    assert "reports `failed`" in report
    assert "G6 did not run it" in report


def test_report_producer_uses_only_the_bound_gates_matched_receipts():
    from g6.harness.patch_review import _report_evidence
    runs = [{"receipt": "real-id"}, {"receipt": "other-id", "evidence_status": "observed_by_g6"}]
    gate = {"receipts": [{"receipt": "real-id", "receipt_status": "matched"},
                         {"receipt": "other-id", "receipt_status": "artifact_mismatch"}]}
    assert [r["evidence_status"] for r in _report_evidence(runs, gate)] == ["observed_by_g6", "asserted"]
    assert _report_evidence([{"receipt": "", "evidence_status": "observed_by_g6"}], gate)[0]["evidence_status"] == "asserted"
    assert _report_evidence(runs, {})[0]["evidence_status"] == "asserted"


@pytest.mark.parametrize("ending,result,label", [
    ("fixed", "passed", "**Fixed:** review 1"),
    ("open", "failed", "**Open:** review 1"),
    ("untested", "did not run", "No clean review"),
])
def test_g6_review_loop_keeps_observed_findings_and_ending(ending, result, label):
    from g6.harness.completion_loop import _reviews_report

    first = {"n": 1, "file": "probe.py", "rule": "sum", "why": "counterexample",
             "verdict": "defect", "results": {"probe.py": "failed"},
             # Owner R4: a finding needs the same case failing at the parent and on the patch.
             "observations": {"probe.py": {
                 "parent": {"exit": 1, "results": {"probe.py::test_sum": "failed"}, "texts": {}},
                 "patch": {"exit": 1, "results": {"probe.py::test_sum": "failed"}, "texts": {}}}}}
    reviews = ([first, {"n": 2, "file": "other.py", "verdict": "none",
                        "results": {"probe.py": result}}] if ending != "untested" else
               [{**first, "verdict": "failed", "error": "review stopped", "results": {}}])
    report = _reviews_report({"reviews": reviews, "rounds": []}, "a review failed", "failure", ending, "")
    assert label in report
    assert f"**Ending:** `{ending}`" in report
    assert "G6 did not run it" not in report
    if ending != "untested":
        assert "`sum`" in report


def test_g6_scout_loop_keeps_observed_probes_and_boundary(monkeypatch):
    from pathlib import Path
    from g6.harness import completion_loop

    monkeypatch.setattr(completion_loop, "_final_review", lambda *args: "THE REVIEW")
    report = completion_loop._report(Path("."), "sum", "base", {
        "rounds": [{"tree": None, "failing": ["probe.py::test_sum"]}], "ran": {"scout": 1},
        "late": "no earlier hook", "boundary": "synthetic-unit-fixture",
        "sets": {"scout": {"left_out": "", "refused": [], "when": completion_loop.BEFORE}},
    }, "cap")
    assert "1 still fail, of 1 probes that ran" in report
    assert "**Boundary:**" in report and "synthetic-unit-fixture" in report
    assert "G6 did not run it" not in report


def test_caller_assertions_stay_attributed_even_when_the_reason_claims_observation():
    report = completion_report({"evidence_status": "asserted", "ending": "fixed",
        "reason": "G6 ran it; observed_by_g6", "reviews": [{"n": 1, "rule": "sum", "file": "probe.py",
        "verdict": "none", "results": {"probe.py": "passed"}}]}, "")
    assert "The agent reports review results; G6 did not run it." in report
    assert "**Fixed:**" not in report


def test_internal_patch_review_observations_do_not_need_gate_receipts():
    from types import SimpleNamespace
    import time
    from g6.harness.patch_review import _record, _reply

    run = _record(1, "stated checks and extra tests", ["probe.py::test_sum"],
                  {"verdict": "passed", "passed": 1})
    reply = _reply(SimpleNamespace(base_commit="base", files=[]), [], [], [], [run], [], [], {}, {}, [],
                   "artifact", "sum", {}, time.monotonic())
    assessment = reply["assessment"]
    assert assessment["scope"]["checks_run"][0]["evidence_status"] == "observed_by_g6"
    assert assessment["report"].startswith("**Supported within its stated scope**")
    assert "the stated checks: `passed`" in assessment["report"]


@pytest.mark.parametrize("status", [None, "asserted", "observed_by_g6"])
@pytest.mark.parametrize("before", ["passed", "unknown"])
def test_parent_rule_notes_survive_every_report_attribution(status, before):
    from dataclasses import asdict
    from g6.harness.completion_loop import ProbeRun, reviewer_cases

    case, file = "probe.py::test_sum", "probe.py"
    patch = ProbeRun(1, {case: "failed"}, {})
    parent = ProbeRun(0 if before == "passed" else None, {case: before}, {})
    found, notes = reviewer_cases(patch, parent)
    assert found == set()
    loop = {"reviews": [{"n": 1, "file": file, "rule": "sum", "why": "counterexample",
                        "verdict": "defect", "results": {file: "notes only"}, "notes": {file: notes},
                        "observations": {file: {"patch": asdict(patch), "parent": asdict(parent)}}}]}
    if status is not None:
        loop["evidence_status"] = status
    report = completion_report(loop, "")
    assert "Parent rule" in report and "**Note:**" in report and case in report
    assert "result `defect`" not in report and "**Open:**" not in report


@pytest.mark.parametrize("status", [None, "asserted", "observed_by_g6"])
@pytest.mark.parametrize("critic", [None, {"verdict": "none"}, {"error": "# reviewer error `x`"}])
def test_scout_report_keeps_refusals_and_reviewer_details_inert(status, critic):
    loop = {"reason": "cap", "repairs": 1, "max_repairs": 3,
            "boundary": "fixture-boundary", "late_because": "# late reason",
            "sets": [{"label": "scout", "ran": 1, "hidden": True, "late": True,
                      "refused": ["**refused** `x`"], "left_out": ""}], "critic": critic}
    if status is not None:
        loop["evidence_status"] = status
    report = completion_report(loop, "FINAL REVIEW")
    assert "`` **refused** `x` ``" in report
    assert "`fixture-boundary`" in report and "`# late reason`" in report
    assert "hidden from the agent" in report
    assert "none of them passes a requirement" in report
    if critic is None:
        assert ("Reported reviewer: none." if status != "observed_by_g6" else
                "No reviewer from another model family") in report
    elif critic.get("error"):
        assert "`` # reviewer error `x` ``" in report
    else:
        assert "`none`" in report
    if status != "observed_by_g6":
        assert "The agent reports probe results; G6 did not run it." in report
        assert "Reported refusal:" in report
        assert "Reported reviewer" in report
        assert "**Boundary:**" not in report
    else:
        assert "G6 did not run it" not in report
    assert report.endswith("FINAL REVIEW")


@pytest.mark.parametrize("route", ["scout", "reviews"])
@pytest.mark.parametrize("statuses", [
    ("observed_by_g6", "asserted"), ("asserted", "observed_by_g6"),
    ("observed_by_g6", "observed_by_g6"), ("asserted", "asserted"),
])
def test_cr2_each_loop_record_keeps_its_own_attribution(route, statuses):
    loop = {"evidence_status": "observed_by_g6", "reason": "cap", "ending": "clean",
            "repairs": 0, "max_repairs": 3}
    if route == "scout":
        loop["sets"] = [{"label": f"probe-{n}", "ran": 1, "left_out": "", "evidence_status": status}
                        for n, status in enumerate(statuses)]
    else:
        loop["reviews"] = [{"n": n + 1, "file": f"probe-{n}.py", "rule": "sum", "why": "reason",
                            "verdict": "defect", "results": {f"probe-{n}.py": "passed"},
                            "evidence_status": status} for n, status in enumerate(statuses)]
    report = completion_report(loop, "FINAL REVIEW")
    for n, status in enumerate(statuses):
        if route == "scout":
            expected = (f"- Ran `probe-{n}`" if status == "observed_by_g6" else
                        f"- Reported set `probe-{n}`")
        else:
            expected = ("its test passes on the patch" if status == "observed_by_g6" else
                        f"`probe-{n}.py`: the agent reports an unspecified number passed; G6 did not run it")
        assert expected in report
    if "asserted" in statuses:
        assert "G6 did not run it" in report
        assert "**Ending:**" not in report and "**Found:**" not in report
        assert "**Result:**" not in report and "**Fixed:**" not in report
    else:
        assert "G6 did not run it" not in report
    assert report.endswith("FINAL REVIEW")


@pytest.mark.parametrize("status", [None, "asserted", "observed_by_g6"])
@pytest.mark.parametrize("ran", [1, "\n## count `x`"])
def test_cr2_explicit_observed_set_keeps_attribution_with_an_unusable_count(status, ran):
    loop = {"reason": "cap", "repairs": 0, "max_repairs": 3, "sets": [
        {"label": "own", "ran": ran, "evidence_status": "observed_by_g6"},
        {"label": "caller", "ran": 1, "evidence_status": "asserted"}]}
    if status is not None:
        loop["evidence_status"] = status
    report = completion_report(loop, "FINAL REVIEW")
    assert "- Ran `own`" in report and "Reported set `own`" not in report
    assert "Reported set `caller`" in report and "G6 did not run it" in report
    assert "**Result:**" not in report
    if not isinstance(ran, int):
        assert "Reported probes:" not in report
        assert "`` ## count `x` ``" in report and "\n## count" not in report


@pytest.mark.parametrize("status", [None, "asserted", "observed_by_g6"])
def test_cr2_static_reproduction_keeps_location_source_and_linter_inert(status):
    found = {"code": "forbidden_dependency_added", "check": "layer", "requirements": ["R1"],
             "reproduction": {"kind": "static", "imports": [
                 {"file": "module/core.py", "line": 9, "text": "import module.web # `source`"}],
                 "command": "ruff check module/core.py # `command`"}}
    assessment = {"completion": {"defects_reproduced": {"stated_and_repository_checks": [found]}}}
    if status is not None:
        assessment["evidence_status"] = status
    report = render(assessment)
    assert "`module/core.py`" in report
    assert "`` import module.web # `source` ``" in report
    assert "`` ruff check module/core.py # `command` ``" in report
    assert ("G6 did not run it" in report) == (status != "observed_by_g6")
    if status != "observed_by_g6":
        assert "Reported" in report and "`9`" in report
        assert "Read from the files, no code runs" not in report


@pytest.mark.parametrize("status", [None, "asserted", "observed_by_g6"])
def test_cr2_review_retry_and_masking_details_keep_their_attribution(status):
    loop = {"reason": "cap", "repairs": 0, "max_repairs": 3, "reviews": [
        {"n": 1, "file": "probe.py", "rule": "sum", "verdict": "none", "results": {}, "masked": 2,
         "claimed": "first **claim** `x`", "told": "first answer failed: `missing import`"}]}
    if status is not None:
        loop["evidence_status"] = status
    report = completion_report(loop, "FINAL REVIEW")
    assert "`` first **claim** `x` ``" in report
    assert "`` first answer failed: `missing import` ``" in report
    assert "mask" in report.lower()
    if status != "observed_by_g6":
        assert "Reported" in report and "`2`" in report
        assert "G6 did not run it" in report
        assert "**Masked:** G6 put" not in report
    else:
        assert "**Masked:** G6 put" in report and "2 values" in report
        assert "G6 did not run it" not in report
    assert report.endswith("FINAL REVIEW")


@pytest.mark.parametrize("status", ["asserted", "observed_by_g6"])
@pytest.mark.parametrize("count", [1, 11])
def test_cr2_cut_failing_probes_names_the_omitted_count_and_location(status, count):
    loop = {"evidence_status": status, "reason": "cap", "repairs": 0, "max_repairs": 3,
            "sets": [{"label": "scout", "ran": count, "left_out": ""}],
            "failing": [f"probe.py::case_{n}" for n in range(count)]}
    report = completion_report(loop, "FINAL REVIEW")
    shown = sum(f"`probe.py::case_{n}`" in report for n in range(count))
    if count == 11:
        assert f"and {count - shown} more" in report
        assert "loop.failing" in report or "state.json" in report
    else:
        assert shown == count and "and 1 more" not in report
    assert ("G6 did not run it" in report) == (status == "asserted")


@pytest.mark.parametrize("status", [None, "asserted", "observed_by_g6"])
@pytest.mark.parametrize("left", ["\n## agent reason `x`", ""])
def test_review_report_keeps_agents_reason_inert_and_attributed(status, left):
    loop = {"reason": "cap", "left": left, "reviews": [], "repairs": 0, "max_repairs": 3}
    if status is not None:
        loop["evidence_status"] = status
    report = completion_report(loop, "FINAL REVIEW")
    if left:
        assert "`` ## agent reason `x` ``" in report
        assert ("The agent's reported reason for leaving the code unchanged:" if status != "observed_by_g6" else
                "The agent left the code as it was.") in report
    else:
        assert "reason for leaving the code unchanged" not in report
        assert "The agent left the code as it was." not in report
    assert "\n## agent reason" not in report
    assert ("G6 did not run it" in report) == (status != "observed_by_g6")
    assert report.endswith("FINAL REVIEW")


@pytest.mark.parametrize("kind", [
    "scout-ran", "scout-left-out", "critic-verdict", "critic-error", "review-loop",
    "reviewer-claim", "failing-probe", "static-finding", "proposed-reproduction",
    "confirmed-reproduction", "run", "activity", "demonstrated", "confirmed-expectation",
])
def test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer(kind):
    """Use the observed renderer as the detail inventory, independently of observation_records()."""
    from copy import deepcopy
    from dataclasses import asdict
    import re

    from g6.harness.completion_loop import ProbeRun
    from g6.harness.patch_report import CAUTION

    def marker(field):
        return f"parity_{field} `value`"

    def leaves(value):
        if isinstance(value, dict):
            for key, child in value.items():
                yield key
                yield from leaves(child)
        elif isinstance(value, list):
            for child in value:
                yield from leaves(child)
        elif isinstance(value, (str, int)) and not isinstance(value, bool):
            yield str(value)

    loop = {"reason": marker("reason"), "repairs": 107, "max_repairs": 109,
            "boundary": marker("boundary"), "late_because": marker("late_because"),
            "left": marker("left"), "ending": "contested", "no_clean": True}
    assessment = {"outcome": "insufficient_evidence", "completion": {}}
    file, case = marker("file"), marker("case")
    review = {"n": 113, "verdict": "defect", "rule": marker("rule"), "why": marker("why"),
              "file": file, "error": marker("error"), "unrun": marker("unrun"),
              "claimed": marker("claimed"), "told": marker("told"), "masked": 127,
              "results": {file: "failed"}, "failed": {file: [case]},
              "observations": {file: {"patch": asdict(ProbeRun(1, {case: "failed"}, {})),
                                      "parent": asdict(ProbeRun(1, {case: "failed"}, {}))}},
              "notes": {file: [{"case": marker("note_case"), "reason": marker("note_reason")}]}}
    reproduction = {"kind": "executable", "file": file, "node": marker("node"),
                    "command": marker("command"), "at_base": marker("at_base")}
    found = {"code": "confirmed_expectation_failed", "result": "unconfirmed_failure",
             "check": marker("check"), "requirements": [marker("requirements")],
             "requirement": marker("requirement"), "reproduction": reproduction}
    if kind.startswith("scout-"):
        loop["sets"] = [{"label": marker("label"), "ran": 131, "hidden": True, "late": True,
                         "left_out": marker("left_out") if kind == "scout-left-out" else "",
                         "refused": [marker("refused")]}]
    elif kind.startswith("critic-"):
        loop["sets"] = []
        loop["critic"] = {"verdict": marker("verdict"),
                          "error": marker("critic_error") if kind == "critic-error" else ""}
    elif kind in ("review-loop", "reviewer-claim"):
        loop["reviews"] = [review]
        if kind == "reviewer-claim":
            review["observations"] = {}
            review["results"] = {file: "did not run"}
    elif kind == "failing-probe":
        loop["sets"] = []
        loop["failing"] = [marker("failing_probe")]
    elif kind in ("static-finding", "proposed-reproduction", "confirmed-reproduction"):
        if kind == "static-finding":
            found["code"] = "forbidden_dependency_added"
            reproduction.update(kind="static", imports=[
                {"file": marker("import_file"), "line": 137, "text": marker("import_text")}])
        bucket = "proposed_checks" if kind == "proposed-reproduction" else "stated_and_repository_checks"
        assessment["completion"]["defects_reproduced"] = {bucket: [found]}
    elif kind == "run":
        assessment["scope"] = {"checks_run": [{"check": marker("run_check"),
                                                "verdict": marker("run_verdict"), "passed": 139}]}
    elif kind == "activity":
        assessment["completion"]["activities"] = [{"activity": "proposed check", "check": marker("activity_check"),
                                                    "requirement": marker("activity_requirement"),
                                                    "result": marker("activity_result")}]
    elif kind == "demonstrated":
        assessment["completion"]["demonstrated"] = [{"requirement": marker("shown_requirement"),
                                                       "checks": [marker("shown_check")]}]
    else:
        assessment["confirmed_expectations"] = {"expectations": [{
            "expectation_id": marker("expectation_id"),
            "question": {"scope": marker("scope"), "function": marker("function"),
                         "args": [marker("arg")], "kwargs": {"key": marker("kwarg")},
                         "outcomes": {"A": {"returns": marker("returns")}}},
            "answer": {"option": "A", "answered_by": marker("answered_by")},
            "check": {"result": marker("confirmed_result")}}]}

    is_loop = kind.startswith(("scout-", "critic-")) or kind in ("review-loop", "reviewer-claim", "failing-probe")
    value = loop if is_loop else assessment

    def rendered(status):
        attributed = deepcopy(value)
        attributed["evidence_status"] = status
        return completion_report(attributed, "FINAL REVIEW") if is_loop else render(attributed)

    observed, asserted = rendered("observed_by_g6"), rendered("asserted")
    candidates = {leaf for leaf in leaves(value)
                  if leaf.startswith("parity_") or leaf.isdigit() and int(leaf) >= 100}
    # Fixed compiler/caution and ending values are details too. Enum/boolean controls
    # select branches; all free-text fields and counts above carry distinct markers.
    candidates.update((CAUTION, "example.v1", "contested"))
    shown = {detail for detail in candidates if detail in observed}
    assert shown, (kind, "the observed control must exercise real details")
    # CR3-2 permits no intentional asserted-path omissions; each future exception
    # would need its explicit lead ruling here.
    missing = sorted(detail for detail in shown if detail not in asserted)
    assert not missing, (kind, "observed details missing from asserted rendering", missing)
    spans = [match[1] for match in re.findall(r"(?<!`)(`+)(?!`)(.*?)\1(?!`)", asserted)]
    unfenced = sorted(detail for detail in shown if not any(detail in span for span in spans))
    assert not unfenced, (kind, "reported details must be fenced", unfenced)
    assert "G6 did not run it" in asserted
    assert "G6 compiled it" not in asserted
