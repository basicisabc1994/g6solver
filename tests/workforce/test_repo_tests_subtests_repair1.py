# SPDX-License-Identifier: Apache-2.0
"""Subtest body authority and the producer's additive xfailed count."""
import ast
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import completion_loop, patch_review, verification_search
from g6.workforce import repo_tests as rt
from tests.workforce.test_repo_tests_subtests import producer

NODE = "test_synthetic.py::test_case"
PHASES = {"setup": "passed", "call": "passed", "teardown": "passed"}


@pytest.mark.parametrize("passed,skipped,xfailed,want", [(0, 1, 0, "skipped"),
    (1, 1, 1, "skipped"), (1, 1, 0, "passed")])
def test_body_owns_the_subtest_decision_from_counts(passed, skipped, xfailed, want):
    phase = rt.PhaseRecord(tuple(PHASES.items()), True, passed_subtests=passed,
                           skipped_subtests=skipped, xfailed_subtests=xfailed)
    assert phase.body() == want


@pytest.mark.parametrize("call,teardown,failed_subtests,want", [("passed", "failed", False, "error"),
    ("failed", "passed", False, "failed"), ("passed", "passed", True, "failed")])
def test_parent_nonpass_and_failed_subtests_precede_xfailed_counts(call, teardown, failed_subtests, want):
    phases = {**PHASES, "call": call, "teardown": teardown}
    phase = rt.PhaseRecord(tuple(phases.items()), True, failed_subtests=failed_subtests,
                           passed_subtests=1, skipped_subtests=1, xfailed_subtests=1)
    assert phase.body() == want


def raw(subtests, *, skipped=0, passed=1):
    return {"verdict": "passed" if passed else "inconsistent_report", "said": "", "output": "", "rootdir": "", "test_outcomes": {NODE: PHASES.copy()},
            "failed_ids": [], "setup_errors": {}, "collected_ids": [NODE], "omitted_ids": [],
            "subtests": {NODE: {"passed": 0, "failed": 0, "skipped": 0, "messages": "", **subtests}},
            "passed": passed, "failed": 0, "total": passed, "not_passed": skipped}


@pytest.mark.parametrize("counts,want", [({"skipped": 1}, "unknown"),
    ({"passed": 1, "skipped": 1, "xfailed": 1}, "unknown"), ({"passed": 1, "skipped": 1}, "passed")])
def test_three_shapes_reach_every_phase_reader(counts, want):
    value = raw(counts, skipped=int(want == "unknown"), passed=int(want == "passed"))
    report = rt.read_report(value)
    assert report.valid, report.withheld
    assert report.body_result(NODE) == want
    assert patch_review.body_of(patch_review.phases_of(value)[NODE]) == ("skipped" if want == "unknown" else "passed")
    assert patch_review._record(2, "derived", [NODE], value)["executed_outcomes"] == (
        {NODE: "passed"} if want == "passed" else {})
    verdict = patch_review._verdicts([NODE], value)[NODE]
    assert patch_review.observation(verdict) == ("inconsistent_report" if want == "unknown" else want)
    assert verification_search.reading(value, NODE)["result"] == ("passed" if want == "passed" else "error")
    result = completion_loop._read(SimpleNamespace(sources=()), [value])
    assert (result.results.get(NODE) == "passed") == (want == "passed")


def test_skipped_subtest_parent_does_not_poison_a_passing_sibling():
    value = raw({"skipped": 1}, skipped=1, passed=1)
    other = "test_synthetic.py::test_other"
    value["test_outcomes"][other] = PHASES.copy()
    value["collected_ids"].append(other)
    got = rt.read_report(value)
    assert got.valid, got.withheld
    assert got.body_result(NODE) == "unknown"
    assert got.body_result(other) == "passed"


@pytest.mark.parametrize("counts", [{"passed": 1, "xfailed": True}, {"passed": 1, "xfailed": -1},
    {"passed": 1, "xfailed": 2, "skipped": 1}, {"passed": 1, "xfailed": "1"}])
def test_malformed_xfailed_counts_refuse_the_report(counts):
    got = rt.read_report(raw(counts))
    assert not got.valid and got.body_result(NODE) == "unknown"


@pytest.mark.parametrize("item", [{"passed": 0, "failed": 0, "skipped": 0, "messages": ""},
    {"passed": 0, "failed": 1, "skipped": 0, "messages": "x" * 2001},
    {"passed": 1, "failed": 0, "skipped": 0, "messages": "failure"},
    {"passed": 2, "failed": 0, "skipped": -1, "messages": ""}])
def test_subtest_shape_constraints_each_refuse_alone(item):
    assert not rt.REPORT_FIELDS["subtests"].accepts({NODE: item})


def test_orphan_counts_without_failures_are_unreadable():
    value = raw({"passed": 1})
    value["subtests"]["test_other.py::test_other"] = value["subtests"].pop(NODE)
    assert not rt.read_report(value).valid


def test_producer_records_xfailed_apart_from_skipped(tmp_path):
    path = tmp_path / "counts.json"
    counted = producer(path)
    counted.collected, counted.collected_ids = 1, {NODE}
    counted.pytest_runtest_logreport(SimpleNamespace(nodeid=NODE, when="call", outcome="skipped", failed=False,
        context=SimpleNamespace(msg="item"), wasxfail="expected assertion"))
    item = json.loads(path.read_text())["subtests"][NODE]
    assert item["skipped"] == item["xfailed"] == 1


@pytest.mark.parametrize("junit_skips,expected", [(0, (0, 0)), (1, (1, 0))])
def test_progress_only_moves_a_junit_skip_that_exists(tmp_path, junit_skips, expected):
    path = tmp_path / "counts.json"
    value = raw({"passed": 1, "skipped": 1})
    for key in ("passed", "failed", "total", "not_passed", "verdict", "said", "output"):
        value.pop(key)
    value.update(collected=1, started=1, finished=1, deselected=0)
    path.write_text(json.dumps(value), encoding="utf-8")
    got = rt._progress({"passed": 0, "skipped": junit_skips, "failures": 0, "errors": 0}, path)
    assert (got["passed"], got["skipped"]) == expected


def test_progress_never_moves_a_parent_that_failed(tmp_path):
    path = tmp_path / "counts.json"
    value = raw({"passed": 1, "skipped": 1})
    value["test_outcomes"][NODE]["call"] = "failed"
    value["failed_ids"] = [NODE]
    for key in ("passed", "failed", "total", "not_passed", "verdict", "said", "output"):
        value.pop(key)
    value.update(collected=1, started=1, finished=1, deselected=0)
    path.write_text(json.dumps(value), encoding="utf-8")
    got = rt._progress({"passed": 0, "skipped": 1, "failures": 1, "errors": 0}, path)
    assert got["passed"] == 0 and got["skipped"] == 1


CAPTURE = json.loads(Path(__file__).with_name("data").joinpath("subtest_reports_repair1.json").read_text())


def captured_producer(tmp_path):
    """Replay recorded reports without changing their attributes or writing progress to disk."""
    tree = ast.parse(rt._BOOT)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "_Counted")
    # restated (lead ruling, 0.5.1): recorder sidecars belong to this test's scratch directory.
    namespace = {"json": json, "counted": str(tmp_path / "counted.json")}
    exec(compile(ast.Module(body=[cls], type_ignores=[]), "subtest-reporter", "exec"), namespace)
    counted = namespace["_Counted"]()
    counted.write = lambda: None
    counted.collected_ids = {r["nodeid"] for r in CAPTURE["reports"]}
    counted.collected = len(counted.collected_ids)
    for row in CAPTURE["reports"]:
        attrs = {k: v for k, v in row.items() if k not in {"class", "context"}}
        if "context" in row:
            attrs["context"] = SimpleNamespace(**row["context"])
        attrs["failed"] = attrs["outcome"] == "failed"
        report = type(row["class"], (), {})()
        report.__dict__.update(attrs)
        counted.pytest_runtest_logreport(report)
    return {"test_outcomes": counted.test_outcomes, "subtests": counted.subtests,
            "collected": counted.collected, "collected_ids": sorted(counted.collected_ids), "deselected": 0,
            "omitted_ids": [], "started": len(counted.started), "finished": len(counted.finished),
            "failed_ids": [], "setup_errors": {}, "rootdir": ""}


def test_recorded_mixed_xfail_and_skip_reports_keep_distinct_counts(tmp_path):
    value = captured_producer(tmp_path)
    assert value["subtests"] == CAPTURE["subtests"]
    progress = rt._progress(CAPTURE["junit"], SimpleNamespace(read_text=lambda **_: json.dumps(value)))
    assert {k: progress[k] for k in ("passed", "skipped")} == CAPTURE["progress"]
    assert rt._judge(0, progress, "", []) == "passed"
    report = rt.read_report({**value, "verdict": "passed", "said": "", "output": "", "passed": 1,
                             "failed": 0, "total": 1, "not_passed": 1})
    assert report.valid, report.withheld
    assert report.body_result("test_shapes.py::test_xfail_and_pass") == "unknown"
    assert report.body_result("test_shapes.py::test_skip_and_pass") == "passed"


@pytest.mark.parametrize("junit_skips", [0, 1])
def test_progress_mixed_subtests_moves_only_existing_junit_skips(junit_skips, tmp_path):
    value = captured_producer(tmp_path)
    counts = {**CAPTURE["junit"], "skipped": junit_skips}
    got = rt._progress(counts, SimpleNamespace(read_text=lambda **_: json.dumps(value)))
    assert got["passed"] == junit_skips and got["skipped"] == 0


def test_progress_mixed_subtests_keeps_a_failed_parents_skip(tmp_path):
    value = captured_producer(tmp_path)
    node = "test_shapes.py::test_skip_and_pass"
    value["test_outcomes"][node]["call"] = "failed"
    value["failed_ids"] = [node]
    got = rt._progress({**CAPTURE["junit"], "failures": 1}, SimpleNamespace(read_text=lambda **_: json.dumps(value)))
    assert got["passed"] == 0 and got["skipped"] == 2


def test_real_mixed_session_keeps_a_pass_and_withholds_an_xfailed_parent(tmp_path):
    source, path, junit = tmp_path / "test_shapes.py", tmp_path / "counted.json", tmp_path / "junit.xml"
    source.write_text(CAPTURE["source"], encoding="utf-8")
    # LEAD NOTE 2026-12-01: --rootdir keeps the in-process run inside tmp_path; without it pytest took the common
    # ancestor of the working folder and tmp_path as rootdir and scanned other runs' temporary folders.
    status = int(pytest.main([str(source), "-q", "--rootdir=" + str(tmp_path), "--junitxml=" + str(junit)],
                             plugins=[producer(path)]))
    assert status == 0
    counts = rt._counts(junit, tmp_path, (tmp_path,))
    progress = rt._progress(counts, path)
    assert progress["passed"] == 1 and progress["skipped"] == 1
    assert sorted(item["xfailed"] for item in progress["subtests"].values()) == [0, 1]
