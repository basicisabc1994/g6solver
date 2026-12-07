# Review 1 of PR #32, finding F04: ``investigator._run`` reads a run by a rule of its own (the runner's ``verdict`` and
# the phases) and not by the codebase's one reading of a proposed check's run (``verification_search.reading``, then
# ``verification_search._guarded``). Two states that reading calls "error" (nothing established) come back from the
# investigator as "passed"/"failed" on a named side:
#   a) the run loaded the changed module from OUTSIDE the tree it tested (an installed copy), or cannot say what it
#      loaded: its result "says nothing about the patch" (``LOADED_ELSEWHERE``), yet it is recorded as the base's or
#      the patch's behaviour;
#   b) the test failed on an operating-system error, which is how the boundary refuses an access: G6 "cannot tell a
#      failure of the code from an access the boundary refused", yet a symptom probe so failing counts as reproduced.
# The reports below have the shape ``repo_tests._run`` returns (as tests/harness/test_proposed_checks.py records them).
from __future__ import annotations

import sys

import pytest

from g6.harness import verification_search as vs
from g6.workforce.repo_tests import probe_observations

FILE = "tests/test_symptom.py"
NODE = FILE + "::test_probe"


def result(passed=(), failed=(), *, output="", **more):
    outcomes = {**{node: {"setup": "passed", "call": "passed", "teardown": "passed"} for node in passed},
                **{node: {"setup": "passed", "call": "failed", "teardown": "passed"} for node in failed}}
    verdict = "failed" if failed else "passed"
    return {"verdict": verdict, "said": "", "passed": len(passed), "failed": len(failed), "not_passed": 0,
            "total": len(passed) + len(failed), "deselected": 0, "test_outcomes": outcomes,
            "collected_ids": sorted(outcomes), "omitted_ids": [], "changed": [], "output": output,
            "probe_observations": probe_observations(output), "seconds": 0.25, "python": sys.executable,
            "interpreter_source": "g6", "command": "pytest", "isolation": {"backend": "synthetic-unit-fixture", "why": ""},
            "failed_ids": list(failed), "setup_errors": {}, "degraded": False, "receipt": "", "rootdir": "",
            "loaded_outside": {}, "loaded_complete": True,
            **({"failure_messages": {node: "AssertionError" for node in failed}} if failed else {}), **more}


INSTALLED = {"loaded_outside": {"calc": "/venv/lib/python3.12/site-packages/calc.py"}, "loaded_complete": True}
UNKNOWN = {"loaded_outside": {}, "loaded_complete": False}
REFUSED = {"os_errors": [NODE], "output": "E   PermissionError: [Errno 13] Permission denied: '/etc/x'\n"}


def codebase_reading(kit, ran):
    return vs._guarded(kit.change, ran, vs.reading(ran, FILE))["result"]


@pytest.mark.parametrize("label,ran", [
    ("installed copy, passes", {**result([NODE]), **INSTALLED}),
    ("installed copy, fails", {**result(failed=[NODE]), **INSTALLED}),
    ("cannot say what it loaded", {**result([NODE]), **UNKNOWN}),
    ("fails on an operating-system error", {**result(failed=[NODE]), **REFUSED}),
])
def test_finding_a_run_that_establishes_nothing_is_not_a_passed_or_failed_probe(kit, label, ran):
    assert codebase_reading(kit, ran) == "error"          # the codebase's one reading of this run
    kit.run = lambda placed, at_base: ran
    report, _ = kit.investigate([kit.write_round([kit.probe()])], max_rounds=1)
    one = report.results[0]
    assert (one["base"], one["patch"]) == ("error", "error"), (label, one["base"], one["patch"], report.not_reached)


def test_finding_a_symptom_that_fails_only_on_a_refused_access_is_not_a_reproduction(kit):
    ran = {**result(failed=[NODE]), **REFUSED}
    kit.run = lambda placed, at_base: ran
    report, _ = kit.investigate([kit.write_round([kit.probe()])], max_rounds=1)
    assert "could not reproduce" in report.not_reached, report.not_reached


@pytest.mark.parametrize("ran,expected", [(result([NODE]), "passed"), (result(failed=[NODE]), "failed")])
def test_control_an_ordinary_pass_and_failure_read_the_same_both_ways(kit, ran, expected):
    assert codebase_reading(kit, ran) == expected
    kit.run = lambda placed, at_base: ran
    report, _ = kit.investigate([kit.write_round([kit.probe()])], max_rounds=1)
    assert (report.results[0]["base"], report.results[0]["patch"]) == (expected, expected)


def test_control_the_fixture_shape_the_change_s_own_tests_record_is_not_a_report_the_runner_writes(kit):
    # tests/harness/test_investigator.py records {"verdict": ..., "receipt": {"id": ...}} for every run: the
    # codebase's reader calls that an unknown report, and the real runner's "receipt" is text ("" here: no receipt).
    assert vs.reading({"verdict": "passed", "receipt": {"id": "receipt-1"}}, FILE)["result"] == "error"
