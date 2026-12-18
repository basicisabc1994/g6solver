"""(e): lead note 6f9dd7c3 says expected_code() no longer reads the reply's error text.

tests/_review_expose2fu1/fu3_support.py (edited by lead note 3a815f53) still
derives the expected code from the reply under test, so a corrupt scenario
answered with NOT_TIGHTENED and a generic text passes its blocked() check.
"""
import importlib.util
from pathlib import Path

import pytest


def helper():
    source = Path(__file__).resolve().parents[1] / "_review_expose2fu1" / "fu3_support.py"
    spec = importlib.util.spec_from_file_location("review_fu3_support_probe", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_fu3_support_blocked_cannot_be_told_the_known_cause():
    import inspect
    support = helper()
    assert "cause" in inspect.signature(support.blocked).parameters, inspect.signature(support.blocked)

def test_fu3_support_expected_code_ignores_the_reply_text():
    support = helper()
    assert support.expected_code({"error": "ValueError: Saved library missing"}) == \
        support.expected_code({"error": "unrelated"}), "the expected code follows the reply under test"
