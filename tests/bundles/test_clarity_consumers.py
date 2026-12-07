# SPDX-License-Identifier: Apache-2.0
"""Rule 1 W9: honest passing bundle results retain the qualified-draft outcome."""
from pathlib import Path
import runpy

_fixtures = runpy.run_path(str(Path(__file__).with_name('test_agent_change.py')))
_check, _rows, repo = (_fixtures[name] for name in ('_check', '_rows', 'repo'))


def test_rule1_W9_bundle_keeps_successful_patch_a_qualified_draft(repo):
    # The honest fix keeps sub(): the shared fixture's tests/test_sub.py imports it and is selected with test_calc.py,
    # so a patch that deletes sub() fails there wherever the tests can run (bubblewrap on Linux).
    (repo / 'calc.py').write_text(_fixtures['FIXED'], encoding='utf-8')
    result = _check(repo, 'Fixed add(); the test run is unverified.')
    assert result.completion_state == 'qualified-draft'
    assert _rows(result)["The agent's report against the supplied evidence"]['result'] == 'report_consistent'
    assert 'No check objected.' in result.summary
    assert 'this is a qualified draft.' in result.summary
