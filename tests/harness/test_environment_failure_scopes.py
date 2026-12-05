"""Environmental attribution follows pytest selection scopes and defect precedence."""
import pytest

from g6.harness import environment_failure
from g6.workforce import repo_tests
from tests.harness.test_environment_failure import blocked


@pytest.mark.parametrize("selection", ["tests", "tests/test_data.py::test_data"])
def test_selection_covers_environment_but_never_another_defect(selection):
    node = "tests/test_data.py::test_data[one]"
    ran = blocked(node=node)
    assert environment_failure.stopped(repo_tests.read_report(ran), selection)
    other = "tests/test_data.py::test_data[two]"
    ran["test_outcomes"][other] = {"setup": "passed", "call": "failed", "teardown": "passed"}
    ran["failed_ids"].append(other)
    ran["collected_ids"].append(other)
    for count in ("failed", "total"):
        ran[count] += 1
    assert not environment_failure.stopped(repo_tests.read_report(ran), selection)

