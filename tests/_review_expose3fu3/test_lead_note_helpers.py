"""(e): R2-4's rule for blocked() helpers: the expected code comes from the scenario's cause.

b0e0a501 fixed tests/_review_expose2fu1/fu3_support.py. 00898e43 then edited
tests/_review_expose2fu2/fu2r2_support.py (added the third corrupt cause) but kept its
expected_code(reply), which still derives the code from the reply under test. Its
blocked() is what test_fu2r2.py::test_damaged_startup_reaches_transport_with_complete_refusal
calls for every damage, without a cause, and which 00898e43 says "names its own cause".
"""
import importlib.util
import inspect
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def helper(rel, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HELPERS = ["_review_expose2fu2/fu2r2_support.py"]


@pytest.mark.parametrize("rel", HELPERS)
def test_blocked_helper_takes_the_scenario_cause(rel):
    support = helper(rel, "probe_" + Path(rel).stem)
    assert "cause" in inspect.signature(support.blocked).parameters, inspect.signature(support.blocked)


@pytest.mark.parametrize("rel", HELPERS)
def test_blocked_helper_rejects_a_corrupt_scenario_answered_not_tightened(rel):
    """A bad-generation startup answered NOT_TIGHTENED with a generic text must fail the helper."""
    support = helper(rel, "probe2_" + Path(rel).stem)
    mutant = {"completion_state": "blocked-escalated", "request_id": "r", "run_id": "r",
              "warning_card": {"code": "G6_E_ABSTRACTION_NOT_TIGHTENED"},
              "evidence": {"entry_id": None, "module_status": ""},
              "verification_report": {"operation": "leaderboard"},
              "error": "ValueError: Saved evidence cannot be confirmed"}
    kwargs = {"cause": "invalid saved library generation"} if "cause" in inspect.signature(
        support.blocked).parameters else {}
    with pytest.raises(AssertionError):
        support.blocked(mutant, "leaderboard", **kwargs)
