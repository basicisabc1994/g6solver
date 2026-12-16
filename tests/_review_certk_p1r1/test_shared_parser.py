"""Leaf-parser regression applicable before phase 1; no Lean process needed."""

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("CERTK_REVIEW_SNAPSHOT"):
    _review_pytest.skip("review-time test: needs CERTK_REVIEW_SNAPSHOT", allow_module_level=True)

from pathlib import Path
import os
from g6.lean import lean_output

assert Path(lean_output.__file__).resolve().is_relative_to(Path(os.environ['CERTK_REVIEW_SNAPSHOT']))

def test_axiom_reply_does_not_contain_empty_list_elements():
    assert lean_output.parse_axioms("'Change.ev_n1_model' depends on axioms: [propext, Quot.sound, ]") is None
