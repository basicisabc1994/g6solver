"""In-memory producer/reader boundary checks; no filesystem fixture is used."""
import ast
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from g6.harness import completion_loop, patch_review, verification_search
from g6.workforce import repo_tests as rt

NODE = "test_case.py::test_case"
PHASES = {"setup": "passed", "call": "passed", "teardown": "passed"}


def raw(*, passed=0, failed=0, skipped=0, xfailed=0, call="passed", verdict=None):
    result = "failed" if failed or call == "failed" else "unknown" if skipped and (not passed or xfailed) or call == "skipped" else "passed"
    return {"verdict": verdict or ("inconsistent_report" if result == "unknown" else result),
            "said": "", "output": "", "rootdir": "", "test_outcomes": {NODE: {**PHASES, "call": call}},
            "collected_ids": [NODE], "omitted_ids": [], "failed_ids": [NODE] if result == "failed" else [],
            "setup_errors": {}, "subtests": {NODE: {"passed": passed, "failed": failed, "skipped": skipped,
                                                   "messages": "failed" if failed else "", "xfailed": xfailed}},
            "failure_messages": {NODE: "AssertionError: failed"} if result == "failed" else {},
            "passed": int(result == "passed"), "failed": int(result == "failed"),
            "not_passed": int(result == "unknown"), "total": int(result != "unknown")}


@pytest.mark.parametrize("parent", ["passed", "failed", "skipped"])
@pytest.mark.parametrize("counts,want", [({"passed": 1}, "passed"), ({"skipped": 2}, "unknown"),
    ({"passed": 1, "skipped": 1, "xfailed": 1}, "unknown"),
    ({"passed": 1, "skipped": 1}, "passed"), ({"passed": 1, "failed": 1}, "failed")])
def test_subtest_counts_remain_conservative_under_every_parent(parent, counts, want):
    value = raw(call=parent, **counts)
    report = rt.read_report(value)
    assert report.valid, report.withheld
    result = "failed" if counts.get("failed") or parent == "failed" else "unknown" if parent == "skipped" else want
    assert report.body_result(NODE) == result
    assert (value["passed"], value["failed"], value["not_passed"]) == (
        int(result == "passed"), int(result == "failed"), int(result == "unknown"))
    assert patch_review.body_of(patch_review.phases_of(value)[NODE]) == (
        "skipped" if result == "unknown" else result)
    assert verification_search.reading(value, NODE)["result"] == (
        "error" if result == "unknown" else result)
    assert completion_loop._read(SimpleNamespace(sources=()), [value]).results.get(NODE) != "passed" or result == "passed"


@pytest.mark.parametrize("counts", [{"passed": 1}, {"failed": 1}, {"skipped": 1},
                                   {"passed": 1, "skipped": 1, "xfailed": 1}])
def test_partial_timeout_never_supplies_body_evidence(counts):
    value = raw(**counts, verdict="timed_out")
    del value["test_outcomes"][NODE]["call"]
    del value["test_outcomes"][NODE]["teardown"]
    report = rt.read_report(value)
    assert not report.valid and report.body_result(NODE) == "unknown"
    assert rt.read_report(report.wire()).body_result(NODE) == "unknown"


@pytest.mark.parametrize("item", [None, [], {}, {"passed": True}, {"passed": 1, "failed": "0"},
    {"passed": 1, "failed": 0, "skipped": 0},
    {"passed": 1, "failed": 0, "skipped": 0, "messages": "", "xfailed": 1}])
def test_unparseable_subtests_never_become_a_pass(item):
    value = raw(passed=1)
    value["subtests"][NODE] = item
    report = rt.read_report(value)
    assert not report.valid and report.body_result(NODE) == "unknown"
    assert rt.read_report(report.wire()).body_result(NODE) == "unknown"


def producer():
    cls = next(n for n in ast.parse(rt._BOOT).body if isinstance(n, ast.ClassDef) and n.name == "_Counted")
    ns = {"json": json, "counted": "unused"}
    exec(compile(ast.Module(body=[cls], type_ignores=[]), "producer", "exec"), ns)
    obj = ns["_Counted"]()
    obj.write = lambda: None
    obj.collected, obj.collected_ids = 1, {NODE}
    return obj


def test_nested_subtest_failure_and_non_utf8_text_are_not_a_pass():
    counted = producer()
    for when in ("setup", "inner", "outer", "call", "teardown"):
        failure = when == "inner"
        attrs = dict(nodeid=NODE, when="call" if when in ("inner", "outer") else when,
                     outcome="failed" if failure else "passed", failed=failure,
                     longrepr="AssertionError: bad \udcff bytes \x00")
        if when in ("inner", "outer"):
            attrs["context"] = SimpleNamespace(msg=when, kwargs={})
        counted.pytest_runtest_logreport(SimpleNamespace(**attrs))
    value = raw(passed=1, failed=1)
    value.update(test_outcomes=counted.test_outcomes, failed_ids=counted.failed, subtests=counted.subtests)
    report = rt.read_report(value)
    assert report.valid and report.body_result(NODE) == "failed"
    assert counted.subtests[NODE]["passed"] == counted.subtests[NODE]["failed"] == 1
    assert len(counted.subtests[NODE]["messages"]) <= 2000
    assert rt.read_report(json.loads(json.dumps(value))).body_result(NODE) == "failed"


@pytest.mark.parametrize("text", ['{"subtests":', '{"subtests":{},"subtests":{}}', '{'])
def test_truncated_or_duplicate_progress_is_withheld(text):
    progress = rt._progress({"passed": 1, "skipped": 0, "failures": 0, "errors": 0},
                            SimpleNamespace(read_text=lambda **kwargs: text))
    assert progress["expected"] is None
    assert rt._judge(0, progress, "", []) == "incomplete"


def test_skipped_and_xfailed_subtests_keep_sibling_counts_consistent():
    skipped = raw(skipped=1)
    xfailed = raw(passed=1, skipped=1, xfailed=1)
    failure = raw(passed=1, failed=1)
    other = "test_case.py::test_other"
    for value in (skipped, xfailed, failure):
        value = deepcopy(value)
        value["test_outcomes"][other] = PHASES.copy()
        value["collected_ids"].append(other)
        value.update(verdict="failed" if value["failed"] else "passed", passed=1, total=1+value["failed"])
        report = rt.read_report(value)
        assert report.valid
        assert report.body_result(other) == "passed"
        assert value["total"] == value["passed"] + value["failed"]
        assert value["passed"] + value["failed"] + value["not_passed"] == 2
