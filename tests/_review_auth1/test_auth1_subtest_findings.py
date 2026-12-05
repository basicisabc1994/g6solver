# SPDX-License-Identifier: Apache-2.0
"""Review auth1, part 2 (pytest subtest reports): failing tests for the findings, beside passing controls.

Each case is a real pytest session in this process (pytest.main with G6's own ``_Counted`` reporter and a JUnit file),
read by G6's own ``_counts``, ``_progress``, ``_judge`` and ``read_report``, and a final report built field by field as
``repo_tests._run`` builds it. No confined run is made (this machine refuses them).
"""
import ast
import json
from pathlib import Path

import pytest

from g6.workforce import repo_tests as rt


def producer(path):
    tree = ast.parse(rt._BOOT)
    counted = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "_Counted")
    namespace = {"json": json, "counted": str(path), "os": __import__("os")}
    exec(compile(ast.Module(body=[counted], type_ignores=[]), "subtest-reporter", "exec"), namespace)
    return namespace["_Counted"]()


def run_source(tmp_path, name, source):
    repo = tmp_path / "repo"
    repo.mkdir()
    file = repo / f"test_{name}.py"      # one module name for each case: importlib mode keeps modules by name
    file.write_text(source, encoding="utf-8")
    config = tmp_path / "pytest.ini"
    config.write_text("[pytest]\n", encoding="utf-8")
    path, junit = tmp_path / "counted.json", tmp_path / "junit.xml"
    status = int(pytest.main([str(file), "-q", "--capture=sys", "--import-mode=importlib", "--tb=no", "--no-summary",
                              "-p", "no:cacheprovider", "-c", str(config), "--rootdir", str(repo),
                              "--junitxml=" + str(junit)], plugins=[producer(path)]))
    counts = rt._counts(junit, repo, (repo,))
    progress = rt._progress(counts or {}, path)
    verdict = rt._judge(status, progress if counts is not None else None, "", [])
    passed = int(progress.get("passed", 0))
    failed = int(progress.get("failures", 0)) + int(progress.get("errors", 0))
    whole = progress["expected"] is not None and progress["expected"] == progress.get("finished")
    final = {"verdict": verdict, "said": "", "passed": passed, "failed": failed,
             "not_passed": int(progress.get("skipped", 0)), "total": passed + failed,
             "deselected": int(progress.get("deselected", 0)), "test_outcomes": progress.get("test_outcomes"),
             "collected_ids": progress.get("collected_ids", []), "subtests": progress.get("subtests", {}),
             "omitted_ids": progress.get("omitted_ids", []), "changed": [], "output": "", "seconds": 0.0,
             "failed_ids": list(progress.get("failed_ids", [])), "setup_errors": progress.get("setup_errors", {}),
             "degraded": verdict not in rt.RAN or not whole, "rootdir": rt._root(repo, progress.get("rootdir") or ""),
             "failure_messages": progress.get("failure_messages") or {},
             "os_errors": list(progress.get("os_errors") or []),
             "missing_modules": list(progress.get("missing_modules") or []),
             "not_found_ids": list(progress.get("not_found_ids") or []),
             "collection_stopped": progress.get("collection_stopped"), "completed": status in (0, 5) and whole}
    report = rt.read_report(final)
    return {"status": status, "junit": counts, "verdict": verdict, "final": final, "report": report,
            "body": {node.partition("::")[2]: report.body_result(node) for node in report.phases}}


ALL_SKIPPED = """
import pytest
def test_case(subtests):
    for i in range(3):
        with subtests.test(i=i):
            pytest.skip('later')
"""
PLAIN_SKIP = """
import pytest
def test_case():
    pytest.skip('later')
"""
ONE_PASSES = """
import pytest
def test_case(subtests):
    with subtests.test(i=0):
        assert True
    with subtests.test(i=1):
        pytest.skip('later')
"""
XFAIL_SUBTEST_FAILS = """
import pytest
@pytest.mark.xfail(reason='expected')
def test_case(subtests):
    with subtests.test(msg='item'):
        assert 1 == 2
"""
PLAIN_XFAIL = """
import pytest
@pytest.mark.xfail(reason='expected')
def test_case():
    assert 1 == 2
"""


# --- S1: a test in which every subtest was skipped, so nothing was asserted, reads as a pass ------------------------

def test_s1_a_test_whose_every_subtest_was_skipped_is_not_a_pass(tmp_path):
    got = run_source(tmp_path, "all_skipped", ALL_SKIPPED)
    assert got["final"]["subtests"]["test_all_skipped.py::test_case"]["skipped"] == 3
    assert got["junit"]["skipped"] == 1 and got["junit"]["passed"] == 0      # pytest's own tally: skipped
    assert got["body"]["test_case"] != "passed", (got["verdict"], got["final"]["passed"], got["final"]["not_passed"])


def test_s1_control_a_plain_skipped_test_is_not_a_pass(tmp_path):
    got = run_source(tmp_path, "plain_skip", PLAIN_SKIP)
    assert got["body"]["test_case"] == "unknown" and got["verdict"] != "passed"


def test_s1_control_a_test_with_a_passing_subtest_is_a_pass(tmp_path):
    got = run_source(tmp_path, "one_passes", ONE_PASSES)
    assert got["report"].valid and got["body"]["test_case"] == "passed" and got["verdict"] == "passed"


# --- S2: an assertion that fails inside a subtest of an xfail test reads as a pass; outside a subtest it does not ---

def test_s2_a_failed_assertion_in_a_subtest_of_an_xfail_test_is_not_a_pass(tmp_path):
    got = run_source(tmp_path, "xfail_subtest_fails", XFAIL_SUBTEST_FAILS)
    assert got["final"]["subtests"]["test_xfail_subtest_fails.py::test_case"]["skipped"] == 1   # the failure, as xfailed
    assert got["body"]["test_case"] != "passed", (got["verdict"], got["final"]["passed"])


def test_s2_control_the_same_assertion_outside_a_subtest_is_not_a_pass(tmp_path):
    got = run_source(tmp_path, "plain_xfail", PLAIN_XFAIL)
    assert got["body"]["test_case"] == "unknown" and got["verdict"] != "passed"


# --- checked and found sound on pytest 9.2.0: these pass ------------------------------------------------------------

SOUND = {
    "two_fail": ("""
def test_case(subtests):
    for i in range(3):
        with subtests.test(msg='item', i=i):
            assert i == 0
""", {"test_case": "failed"}, (0, 1, 0)),
    "param": ("""
import pytest
@pytest.mark.parametrize('n', [1, 2])
def test_case(subtests, n):
    with subtests.test(msg='item'):
        assert n == 1
""", {"test_case[1]": "passed", "test_case[2]": "failed"}, (1, 1, 0)),
    "nested_unittest": ("""
import unittest
class TestCase(unittest.TestCase):
    def test_case(self):
        with self.subTest(outer=1):
            with self.subTest(inner=1):
                self.assertEqual(1, 2)
""", {"TestCase::test_case": "failed"}, (0, 1, 0)),
    "unittest_three": ("""
import unittest
class TestCase(unittest.TestCase):
    def test_case(self):
        for i in range(3):
            with self.subTest(i=i):
                self.assertEqual(i, 0)
""", {"TestCase::test_case": "failed"}, (0, 1, 0)),
    "teardown_fails_too": ("""
import pytest
@pytest.fixture
def broken():
    yield
    raise RuntimeError('teardown')
def test_case(subtests, broken):
    with subtests.test(msg='item'):
        assert False
""", {"test_case": "failed"}, (0, 1, 0)),
    "skip_after_failed_subtest": ("""
import unittest
class TestCase(unittest.TestCase):
    def test_case(self):
        with self.subTest(msg='item'):
            self.assertEqual(1, 2)
        self.skipTest('after')
""", {"TestCase::test_case": "failed"}, (0, 1, 0)),
    "text_that_is_not_utf8": ("""
def test_case(subtests):
    with subtests.test(msg='item'):
        assert False, 'bad \\udcff bytes \\x00 end'
""", {"test_case": "failed"}, (0, 1, 0)),
    "same_name_in_two_classes": ("""
class TestA:
    def test_case(self, subtests):
        with subtests.test(msg='item'):
            assert False
class TestB:
    def test_case(self, subtests):
        with subtests.test(msg='item'):
            assert True
""", {"TestA::test_case": "failed", "TestB::test_case": "passed"}, (1, 1, 0)),
    "beside_a_skipped_and_a_failed_test": ("""
import pytest
def test_sub(subtests):
    with subtests.test(msg='a'):
        pytest.skip('later')
def test_plain():
    assert True
def test_skipped():
    pytest.skip('whole')
def test_bad():
    assert False
""", {"test_sub": "unknown", "test_plain": "passed", "test_skipped": "unknown", "test_bad": "failed"}, (1, 1, 2)),
    # LEAD NOTE 2026-11-30 (finding S1, ruling D-3): `test_sub`'s only subtest is skipped, so by the reviewer's own
    # finding S1 it is no pass. The row above read "passed" with tallies (2, 1, 1); it now reads "unknown" with
    # (1, 1, 2). Nothing else in this table changed.
    "three_thousand": ("""
def test_case(subtests):
    for i in range(3000):
        with subtests.test(i=i):
            assert i != 2999
""", {"test_case": "failed"}, (0, 1, 0)),
}


@pytest.mark.parametrize("name", SOUND)
def test_sound_real_sessions_read_as_they_ran(tmp_path, name):
    source, bodies, (passed, failed, skipped) = SOUND[name]
    got = run_source(tmp_path, name, source)
    assert got["report"].valid, got["report"].withheld
    assert got["verdict"] == "failed" and got["report"].outcome == "failed"
    assert got["body"] == bodies
    final = got["final"]
    assert (final["passed"], final["failed"], final["not_passed"], final["total"]) == (
        passed, failed, skipped, passed + failed)


def test_sound_a_report_cut_short_inside_a_test_with_a_failed_subtest_establishes_nothing():
    node = "test_x.py::test_case"
    cut = {"verdict": "timed_out", "said": "", "output": "", "rootdir": "", "collected_ids": [node], "omitted_ids": [],
           "test_outcomes": {node: {"setup": "passed"}}, "failed_ids": [node], "setup_errors": {},
           "subtests": {node: {"passed": 1, "failed": 1, "skipped": 0, "messages": "boom"}}}
    report = rt.read_report(cut)
    assert not report.valid and report.body_result(node) == "unknown" and report.outcome == "unknown"
    assert report.failed == {node}      # the failure stays named for diagnosis
