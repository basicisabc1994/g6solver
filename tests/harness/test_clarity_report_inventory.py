# SPDX-License-Identifier: Apache-2.0
"""P6: new formatting search recorded beside the unchanged base search census."""
import ast
from pathlib import Path
import runpy

from g6.harness import patch_report


def test_only_the_formatting_allowlist_search_is_added_to_the_base_report_census():
    base = runpy.run_path(str(Path(__file__).with_name('test_report_reads_issuer_codes.py')))
    found = base['searches'](ast.parse(Path(patch_report.__file__).read_text(encoding='utf-8')))
    additions = {('_inert', '_INERT.match')}
    assert found == set(base['PLACES']) | additions
