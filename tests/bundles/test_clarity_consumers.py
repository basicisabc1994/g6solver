# SPDX-License-Identifier: Apache-2.0
"""Rule 1 W9: honest passing bundle results retain the qualified-draft outcome."""
from pathlib import Path
import runpy

_fixtures = runpy.run_path(str(Path(__file__).with_name('test_agent_change.py')))
_check, _rows, repo = (_fixtures[name] for name in ('_check', '_rows', 'repo'))


def test_rule1_W9_bundle_keeps_successful_patch_a_qualified_draft(repo):
    (repo / 'calc.py').write_text('def add(a, b):\n    return a + b\n', encoding='utf-8')
    result = _check(repo, 'Fixed add(); the test run is unverified.')
    assert result.completion_state == 'qualified-draft'
    assert _rows(result)["The agent's report against the supplied evidence"]['result'] == 'report_consistent'
    assert 'No check objected.' in result.summary
    assert 'this is a qualified draft.' in result.summary
