# SPDX-License-Identifier: Apache-2.0
"""Review 2's surviving mutants R05 and R06: each bound on a subtest's xfailed count refuses alone, with a tally that
is otherwise consistent."""
import pytest

from g6.workforce import repo_tests as rt
from tests.workforce.test_repo_tests_subtests_repair1 import NODE, raw


def item(**counts):
    return {"passed": 1, "failed": 0, "skipped": 0, "messages": "", **counts}


@pytest.mark.parametrize("counts,accepted", [
    ({"xfailed": -1}, False), ({"xfailed": 0}, True),                                    # R05: no negative count
    ({"skipped": 1, "xfailed": 2}, False), ({"skipped": 1, "xfailed": 1}, True)])        # R06: within the skips
def test_each_xfailed_bound_refuses_alone(counts, accepted):
    assert bool(rt.REPORT_FIELDS["subtests"].accepts({NODE: item(**counts)})) is accepted


@pytest.mark.parametrize("counts,valid", [
    ({"passed": 1, "skipped": 0, "xfailed": -1}, False), ({"passed": 1, "skipped": 1, "xfailed": 1}, True),
    ({"passed": 1, "skipped": 1, "xfailed": 2}, False)])
def test_a_report_whose_only_fault_is_an_xfailed_bound_is_refused(counts, valid):
    # the tally counts the parent as a skip, as any accepted xfailed count makes it: only the bound can refuse it
    got = rt.read_report(raw(counts, skipped=1, passed=0))
    assert got.valid is valid, got.withheld
    assert got.body_result(NODE) == "unknown"
