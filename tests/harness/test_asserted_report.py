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
    # LEAD NOTE 2026-12-02 (ruling CF-2): base details survive as fenced caller reports.
    if section in {"demonstrated", "base"}:
        assert ("reported base outcomes: `the stated checks fail at the base commit, "
                "so they exercise the change`") in report
    else:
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
    "confirmed-reproduction", "stated-reproduction", "regression-reproduction", "base-run",
    "run", "activity", "demonstrated", "confirmed-expectation",
])
def test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer(kind, *, review_count=1):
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
        if review_count == 2:
            loop["reviews"].append(dict(review, n=149, verdict="none", told="", masked=0))
        if kind == "reviewer-claim":
            review["observations"] = {}
            review["results"] = {file: "did not run"}
    elif kind == "failing-probe":
        loop["sets"] = []
        loop["failing"] = [marker("failing_probe")]
    elif kind in ("static-finding", "proposed-reproduction", "confirmed-reproduction",
                  "stated-reproduction", "regression-reproduction"):
        if kind == "static-finding":
            found["code"] = "forbidden_dependency_added"
            reproduction.update(kind="static", imports=[
                {"file": marker("import_file"), "line": 137, "text": marker("import_text")}])
        elif kind in ("stated-reproduction", "regression-reproduction"):
            found["code"] = "check_failed" if kind == "stated-reproduction" else "derived_test_regressed"
        bucket = "proposed_checks" if kind == "proposed-reproduction" else "stated_and_repository_checks"
        assessment["completion"]["defects_reproduced"] = {bucket: [found]}
    elif kind == "run":
        assessment["scope"] = {"checks_run": [{"check": marker("run_check"),
                                                "verdict": marker("run_verdict"), "passed": 139}]}
    elif kind == "base-run":
        assessment["scope"] = {"checks_run": [{"check": "stated checks at the base commit", "verdict": "failed",
            "outcomes": {"a": "failed", "b": "passed", "c": "not_run"}}]}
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
    markers = {leaf for leaf in leaves(value)
                  if leaf.startswith("parity_") or leaf.isdigit() and int(leaf) >= 100}
    # Retain CR3's marker checks, in addition to the output-derived inventory below.
    markers.update((CAUTION, "example.v1", "contested"))
    shown = {detail for detail in markers if detail in observed}
    # CR3-2 permits no intentional asserted-path omissions; each future exception
    # would need its explicit lead ruling here.
    missing = sorted(detail for detail in shown if detail not in asserted)
    assert not missing, (kind, "observed details missing from asserted rendering", missing)
    spans = [match[1] for match in re.findall(r"(?<!`)(`+)(?!`)(.*?)\1(?!`)", asserted)]
    unfenced = sorted(detail for detail in shown if not any(detail in span for span in spans))
    assert not unfenced, (kind, "reported details must be fenced", unfenced)
    assert "G6 did not run it" in asserted
    assert "G6 compiled it" not in asserted

    def clauses(text):
        """Account for the whole rendering, keeping raw lines and each line's owner.

        Only exact framing at its structural position is consumed here. Everything
        else reaches displayed(), including card suffixes and the limitations tail.
        """
        groups = {}
        inventory = {}

        def append(owner, raw, remainder):
            groups[owner] = groups.get(owner, "") + "\n" + raw
            inventory.setdefault(owner, []).append((raw, remainder, section))

        cards = (
            "- **Checked:** not recorded. unavailable: No recorded events are available to this card; "
            "no event counts are claimed.",
            "- **Caught:** not recorded.",
            "- **Repaired:** not observed. Open: not recorded. Left by the agent: not recorded.",
            "- **Not checked:** no event counts available; the standing list below.",
            "- **Needs you:** merging. No recorded events for this call.",
        )
        # These fixtures supply no report-wide events, artifact, timing or gate
        # evidence. Pin their exact default framing, never an arbitrary suffix.
        defaults = {
            "For you to decide": ("- Merging: it needs your separate approval; G6 never merges.",),
            "How this was decided": (
                "- **Proposed:** the patch `(empty)` on base `(empty)`, 0 requirement(s); "
                "checks from the checks stated in the request.",
                "- **Tested:** no test ran; isolation `none`; 0.0 seconds.",
                "- **Gate:** Not enough evidence (insufficient_evidence): something needed to support the patch is missing.",
                "- **Approve:** waiting for you: merging needs your separate approval.",
            ),
        }
        headings = (["Reproduced findings", "Not established", "Demonstrated on the stated checks"]
                    + (["What the person confirmed"] if kind == "confirmed-expectation" else [])
                    + ["For you to decide", "How this was decided"])
        target = ("Demonstrated on the stated checks" if kind == "demonstrated" else
                  "What the person confirmed" if kind == "confirmed-expectation" else
                  None if kind in ("run", "base-run", "activity") else "Reproduced findings")
        section, heading_index, limit_index, card_index = "", 0, 0, 0
        limits = (
            "- This loop has been measured on seven training bugs only.",
            "- A review that reproduces nothing is not evidence the work is right, only that this reviewer found "
            "no failure it could show.",
            "- An open finding is a reviewer's case that failed at the parent and on the patch. On the training bugs, "
            "under the earlier rule (a failure on the patch alone), an open finding did not always mean a wrong patch.",
            "- It differs from what was measured: the reviewer here reads a text pack and has no tools, and each step "
            "replays the rounds before it.",
            "- A model wrote these tests, so none of them passes a requirement.",
        )
        group = "loop"
        reviews = loop.get("reviews") or []
        note_counts = {}
        note_attribution = next((line for line in text.splitlines()
                                 if line == "- The agent reports review results; G6 did not run it."), "")
        lines = text.split("\n")
        for index, raw in enumerate(lines):
            line = raw
            fixed = ()
            if index > 0 and section == "" and card_index < len(cards) and raw == cards[card_index]:
                fixed = (cards[card_index],)
                card_index += 1
            elif index == 0:
                fixed = (("## What the reviews found", "## What the reviews reported") if reviews else
                         ("## What the completion loop tested", "## What the completion loop reported")) if is_loop else (
                    "**Not enough evidence** (insufficient_evidence). Qualified draft: "
                    "merging needs your separate approval.",)
            elif not is_loop and heading_index < len(headings) and raw == "## " + headings[heading_index]:
                section = headings[heading_index]
                heading_index += 1
                fixed = (raw,)
            elif is_loop and raw == "## How the loop ran" and reviews and section == "":
                section = "How the loop ran"
                fixed = (raw,)
            elif is_loop and raw == "## Probes that still fail" and kind == "failing-probe" and section == "":
                section = "Probes that still fail"
                fixed = (raw,)
            elif is_loop and raw == "## What this loop does not show" and reviews and section == "How the loop ran":
                section = "What this loop does not show"
                fixed = (raw,)
            elif section == "What this loop does not show" and limit_index < len(limits):
                fixed = (limits[limit_index],)
                if raw == limits[limit_index]:
                    limit_index += 1
            elif not is_loop:
                fixed = defaults.get(section, ())
                if section in headings[:3] and section != target:
                    fixed = ("- None.",)
                if index == len(lines) - 1 and section == "How this was decided":
                    fixed = ("The task's specification may be incomplete: G6 checked the requirements as they "
                             "were stated and cannot rule out something they leave out.",)
            if is_loop and index == len(lines) - 1:
                fixed = ("FINAL REVIEW",)
            for frame in fixed:
                if raw == frame:
                    line = ""
                    break

            if not is_loop:
                owner = ("record" if section == target or section == "How this was decided"
                         and raw.startswith("- **Tested:**") and kind in ("run", "base-run", "activity") else "report")
                append(owner, raw, line)
                continue
            if line.startswith("- **No clean review:**") and len(re.findall(span_pattern, line)) > 1:
                spans = list(re.finditer(span_pattern, line))
                assert re.fullmatch(r"- \*\*No clean review:\*\* <value>: <value>\.",
                                    re.sub(span_pattern, "<value>", line)), (kind, "observed details missing: unrecognised", raw)
                line, review_error = line[:spans[-1].start() - 2], line[spans[-1].start():]
                key = ("review", str(reviews[-1]["n"]))
                append(key, review_error, review_error)
            if line.startswith("- **Note:**"):
                identity = re.findall(span_pattern, line)
                identity = tuple(span.strip() for _, span in identity[:2])
                note_counts[identity] = note_counts.get(identity, 0) + 1
                group = ("note", *identity, note_counts[identity])
                groups.setdefault(group, note_attribution)
            elif line.startswith(("- Ran ", "- Left out ", "- Reported set ")):
                group = "set"
            elif match := re.match(r"- (?:\*\*(?:Open|Fixed):\*\* review|Review|Reported review) `?(\d+)`?(?=:| )", line):
                group = ("review", match[1])
            elif line.startswith("  "):
                pass  # Indented continuations belong to their actual record head.
            elif line.startswith(("- A reviewer from another model family read the patch ",
                                  "- The reviewer from another model family did not finish: ",
                                  "- No reviewer from another model family read the patch.", "- Reported reviewer")):
                if reviews and line.startswith("- A reviewer from another model family read the patch "):
                    verdicts = re.findall(span_pattern, line)
                    assert len(verdicts) == len(reviews), (kind, "unrecognised review summary", line)
                    summary = re.sub(span_pattern, "<value>", line)
                    assert re.fullmatch(r"- A reviewer from another model family read the patch "
                                        r"(?:once|twice|\d+ times): <value>(?:, <value>)*\.", summary), (
                                            kind, "observed details missing: unrecognised review summary", line)
                    for one, (fence, verdict) in zip(reviews, verdicts, strict=True):
                        key = ("review", str(one["n"]))
                        summary_line = f"- A reviewer from another model family read the patch once: {fence}{verdict}{fence}."
                        append(key, summary_line, summary_line)
                    continue
                group = ("review", str(reviews[0]["n"])) if reviews else "critic"
            elif line.startswith("- **Masked:**"):
                owners = [one for one in reviews if one.get("masked")]
                assert len(owners) == 1, (kind, "unrecognised masking summary", line)
                group = ("review", str(owners[0]["n"]))
            elif line.startswith("- Reported failing probe:") or section == "Probes that still fail" and line.startswith("- `"):
                group = "probe"
            elif not line.startswith("  "):
                group = "loop"
            append(group, line, line)
        return groups, inventory

    span_pattern = r"(?<!`)(`+)(?!`)(.*?)\1(?!`)"

    # Fixed framing, with spans and scalars masked, is not a detail exemption.
    # Scalars, spans and prose-valued details are inventoried below. Any new
    # residual prose must be inventoried too, or fail with its original line.
    framing = (
        "  - Read from the files, no code runs: <value> line <number> holds <value>; "
        "the base commit's files have no such import; the repository's own linter: <value>",
        "  - Refused: <value>",
        "  - Reproduce: <value>; not run at the base commit. G6 ran it with its own isolating options; "
        "the exact command is in <navigation>.",
        "  - Reproduce: <value>; passes at the base commit, fails on the patch. G6 ran it with its own "
        "isolating options; the exact command is in <navigation>.",
        "  - Reproduce: write its text (in <pointer>) to <value>, then <value>. G6 compiled it from <origin> "
        "and the person's answer. G6 ran it with its own isolating options; the exact command is in "
        "<navigation>. Read it before you run it, or run it in a container.",
        "  - Reproduce: write its text (in <pointer>) to <value>, then <value>; at the base commit: <value>. "
        "G6 ran it with its own isolating options; the exact command is in <navigation>. The check is "
        "code someone other than G6 wrote: Read it before you run it, or run it in a container.",
        "  - The reviewer's reasons: <value>",
        "- **A case the person confirmed fails** (confirmed_expectation_failed) for <value>: <value> Not labelled by you.",
        "- **A proposed check fails on the patch, not confirmed** (confirmed_expectation_failed) for <value>: "
        "<value> Not labelled by you.",
        "- **A stated check failed** (check_failed) for <value>: <value> Not labelled by you.",
        "- **A test of the changed code fails** (derived_test_regressed) for <value>: <value> Not labelled by you.",
        "- **Boundary:** the probes ran inside <value>, in scratch copies with no network.",
        "- **Boundary:** the reviewers' tests ran inside <value>, in scratch copies with no network.",
        "- **Ending:** <value>: a reviewer's case fails at the parent and on the patch, "
        "and the agent left the code as it was.",
        "- **Found:** <number> reproduced, each a reviewer's case that failed at the parent and on the patch.",
        "- **Found:** no reviewer's case failed at the parent and on the patch.",
        "- **Masked:** G6 put <redaction> in place of <number> values that look like secrets before the reviewer "
        "read the patch, so none was sent, and none was reviewed.",
        "- **No clean review:** <value>", "- **No clean review:** <value>.", "<value>.",
        "- **Not the loop the worked examples measured:** <value> ran after the agent stopped, "
        "not before it started: <value>.",
        "- **Note:** <value> (<value>): <value>.",
        "- **Open:** review <number>: <value>; its test <value> fails. Not labelled by you.",
        "- **Result:** <number> still fail, of <number> probes that ran.",
        "- **Result:** no counterexample found in <number> probes; that does not show the patch is right.",
        "- **Result:** no probe ran, so the loop says nothing for or against the patch.",
        "- **Stopped:** <value>, after <number> of at most <number> repairs.",
        "- **Stopped:** <value>, after <number> review and <number> of at most <number> repairs.",
        "- **Stopped:** <value>, after <number> reviews and <number> of at most <number> repairs.",
        "- **Tested:** <number> of the <number> stated checks fails at the base commit (it exercises the change), "
        "<number> passes there too (it may not exercise the change), <number> could not run there; "
        "isolation <value>; 0.0 seconds.",
        "- **Tested:** <check>: <value>; isolation <value>; 0.0 seconds.",
        "- **Tested:** the proposed checks and template instances, which never pass a requirement: "
        "<value> for <value>: <value>; isolation <value>; 0.0 seconds.",
        "- **The agent left the code as it was.** Its reason: <value>.",
        "- **The patch adds an import a stated contract forbids** (forbidden_dependency_added) for "
        "<value>: <value> Not labelled by you.",
        "- <value>", "- <value> on <value>",
        "- <value>: the person chose <value>, <value> (question SHA-256 <value>), scope shown in full below, "
        "answered by <value> (recorded as given, not authenticated); its check gave no result; the evidence issuer: "
        "<value>; Scope (exact text): <value>. Code under test runs in the same process as the bootstrap and can "
        "shape its own observed outcome, as with any test run.",
        "- A reviewer from another model family read the patch once: <value>.",
        "- Left out <value> (hidden from the agent): <value>",
        "- No reviewer from another model family read the patch.",
        "- Parent rule: a reviewer's case is a finding only when it fails at the parent and still fails on the "
        "patch. A case that fails only on the patch, or whose parent run gave no usable result, is a note, never "
        "sent back as a defect.",
        "- Ran <value> (hidden from the agent): <number> probes.",
        "- Review <number> first named a defect, <value>, but its test would not run: <value>. "
        "The reviewer was told once, and answered again.",
        "- Review <number> named a defect but showed no failure: <value>; its test would not run: <value>.",
        "- The reviewer from another model family did not finish: <value>",
        "A model wrote these probes, so none of them passes a requirement.",
    )

    def displayed(record, accounted):
        """Every remaining character is a detail or exact framing, otherwise fail.

        A synthetic value token is emitted only after inventorying its original
        span. Navigation/redaction framing has separate tokens and exact positions.
        """
        import shlex

        details = set()
        unrecognised = []
        for raw, line, section in accounted:
            if not line:
                continue
            plain = re.sub(span_pattern, "", line)
            if any(token in plain for token in ("<value>", "<number>", "<origin>", "<check>",
                                                "<navigation>", "<pointer>", "<redaction>")):
                unrecognised.append(raw)
                continue
            span_matches = list(re.finditer(span_pattern, line))
            framing_spans = {}
            if record == "record" and line.startswith("  - Reproduce: "):
                pointer = "`assessment.completion.defects_reproduced`"
                navigation = pointer + " (`reproduction.command`)"
                text_pointer = ("`assessment.completion.defects_reproduced.proposed_checks`"
                                if kind == "proposed-reproduction" else pointer)
                for match in span_matches:
                    if match[0] == text_pointer and line[:match.start()] == "  - Reproduce: write its text (in ":
                        framing_spans[match.start()] = "<pointer>"
                    if (match[0] == pointer and line[:match.start()].endswith(
                            "G6 ran it with its own isolating options; the exact command is in ")
                            and line[match.start():].startswith(navigation)):
                        end = match.start() + len(navigation) - 1  # closing parenthesis is fixed framing
                        other = next((span for span in span_matches if span.end() == end
                                      and span[0] == "`reproduction.command`"), None)
                        if other is not None:
                            framing_spans[match.start()] = "<navigation>"
                            framing_spans[other.start()] = ""
            if (isinstance(record, tuple) and record[0] == "review"
                    and line.startswith("- **Masked:** G6 put `[REDACTED]` in place of ")):
                framing_spans[span_matches[0].start()] = "<redaction>"

            def inventory_span(match):
                if match.start() in framing_spans:
                    return framing_spans[match.start()]
                span = match[2].strip()
                if (record == "record" and line.startswith("  - Reproduce: ")
                        and (line[:match.start()] == "  - Reproduce: " or line[:match.start()].endswith(", then "))
                        and span.startswith("python -m pytest ")):
                    words = shlex.split(span)
                    assert len(words) == 4 and span == "python -m pytest " + shlex.quote(words[3]), (
                        kind, "observed details missing: unrecognised command", raw)
                    span = words[3]
                details.add(span)
                return "<value>"

            residual = re.sub(span_pattern, inventory_span, line)
            # Only the exact navigation pair above owns its intervening punctuation.
            residual = residual.replace("<navigation> ()", "<navigation>")
            details.update(re.findall(r"(?<![\w.-])\d+(?![\w.])", plain))
            # Prose-valued details come from the observed text, not input leaves.
            details.update(re.findall(r"(?:; |: )(passes at the base commit, fails on the patch|"
                                      r"not run at the base commit)(?=\.)", plain))
            details.update(re.findall(r"; (the base commit's files have no such import)", plain))
            details.update(re.findall(r"G6 compiled it from (\S+) and", plain))
            details.update(re.findall(r"(Read it[^\n]+?container\.)", plain))
            residual = re.sub(r"(?<![\w.-])\d+(?![\w.])", "<number>", residual)
            residual = re.sub(r"(?<=G6 compiled it from )\S+(?= and)", "<origin>", residual)
            if kind == "run" and residual.startswith("- **Tested:** "):
                check = re.match(r"- \*\*Tested:\*\* (.+?): (?=`)", line)
                assert check, (kind, "observed details missing: unrecognised", line)
                check = check[1]
                details.add(check)
                residual = residual.replace(re.sub(span_pattern, "<value>", check), "<check>", 1)
            if kind == "base-run" and line.startswith("- **Tested:** "):
                details.add(line[len("- **Tested:** "):line.index("; isolation ")])
            # Consume exact framing only. Appended prose on a mixed code/prose
            # line remains, even when all its original spans were inventoried.
            candidates = (() if record == "report" or section == "What this loop does not show" else framing)
            for frame in sorted(candidates, key=len, reverse=True):
                if residual == frame or residual.startswith(frame + " "):
                    residual = residual[len(frame):].strip()
                    break
            if not residual:
                continue
            # CFR1's mutation fixtures have these exact extension labels. An
            # unfamiliar label or prose form is never a framing exemption.
            labelled = re.fullmatch(r"(?:- )?(?:Observed source digest: |Source digest: |Source digest is |"
                                    r"Observed note digest: )(.+?)\.?", residual)
            if labelled:
                detail = labelled[1]
                if "<value>" not in detail and "<number>" not in detail:
                    details.add(detail)
                elif detail not in ("<value>", "<number>"):
                    unrecognised.append(raw)
            else:
                unrecognised.append(raw)
        assert not unrecognised, (kind, "observed details missing from inventory: unrecognised", unrecognised)
        return details

    observed_clauses, inventory = clauses(observed)
    asserted_clauses, _ = clauses(asserted)
    inventoried = 0
    for record, clause in observed_clauses.items():
        details = displayed(record, inventory[record])
        if not details:
            continue
        inventoried += len(details)
        reported = asserted_clauses.get(record, "")
        missing = sorted(detail for detail in details if detail not in reported)
        assert not missing, (kind, record, "observed details missing from asserted rendering", missing)
        spans = [span.strip() for _, span in re.findall(span_pattern, reported)]
        unfenced = sorted(detail for detail in details if not any(detail in span for span in spans))
        assert not unfenced, (kind, record, "reported details must be fenced", unfenced)
        assert re.search(r"reported|reports|G6 did not run it", reported, re.IGNORECASE), (kind, record, reported)
        for detail in details:
            lines = [line for line in reported.splitlines() if detail in line]
            assert any(re.search(r"reported|reports|G6 did not run it", line, re.IGNORECASE)
                       or record != "loop"
                       for line in lines), (kind, record, "reported detail lacks attribution", detail, lines)
    assert inventoried, (kind, "the observed control must exercise real details")


@pytest.mark.parametrize("mutation", ["moved", "unfenced", "unattributed", "new-plain-detail"])
def test_cf3_parity_checks_detail_location_fencing_and_attribution(monkeypatch, mutation):
    original = completion_report

    def changed(loop, review):
        text = original(loop, review)
        if loop["evidence_status"] == "observed_by_g6":
            if mutation == "new-plain-detail":
                return text.replace("## What the reviews found", "## What the reviews found\n"
                                    "- Observed source digest: fresh-source-digest-alpha")
            return text
        verdict = "Reported reviewer verdict: `defect`."
        if mutation == "moved":
            return text.replace(verdict, "").replace("- Reported reason:",
                "- Reported unrelated verdict: `defect`.\n- Reported reason:")
        if mutation == "unfenced":
            return text.replace(verdict, "Reported reviewer verdict: defect.")
        if mutation == "unattributed":
            lines = text.splitlines()
            return "\n".join(line.replace("Reported ", "").replace("G6 did not run it", "caller run")
                             if line.startswith("- Reported review ") or line.startswith("  - ") else line
                             for line in lines)
        return text

    monkeypatch.setitem(globals(), "completion_report", changed)
    with pytest.raises(AssertionError):
        test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")
