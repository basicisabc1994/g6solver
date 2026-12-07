"""Read-only references within this checkout; never execute the named commands."""
from pathlib import Path

import pytest

from g6.coding_agent_gate import Evidence, verify_answer
from g6.coding_agent_gate.references import check_references

ROOT = Path(__file__).resolve().parents[2]
SCOPE = ROOT / 'tests' / '_review_clarity1'


@pytest.mark.parametrize('ref', [
    '../harness/test_asserted_report.py',
    '..\\harness\\test_asserted_report.py',
    str(ROOT / 'tests' / 'harness' / 'test_asserted_report.py'),
    '%2e%2e/harness/test_asserted_report.py',
    'C:/nonexistent/g6-review-outside.py',
])
def test_outside_or_encoded_file_references_are_not_accepted(ref):
    missing, unchecked = check_references([Evidence('file', ref)], repo_root=str(SCOPE), paths=None)
    assert missing == [ref] and unchecked == []


@pytest.mark.parametrize('command', [
    'pytest ../harness/test_asserted_report.py',
    'python -m pytest ../harness/test_asserted_report.py::test_a_report_attributes_asserted_test_counts',
    'pytest "%2e%2e/harness/test_asserted_report.py"',
])
def test_outside_pytest_references_require_revision(command):
    decision = verify_answer('Fix addition', 'Changed addition.', task_contract='Addition returns the sum',
                             repo_root=str(SCOPE), evidence=[Evidence('test', command, exit_code=0)])
    assert decision.verdict == 'revise'
    assert 'EVIDENCE_REF_MISSING' in {item.code for item in decision.findings}


def test_inside_reference_is_checked_and_remains_asserted_control():
    decision = verify_answer('Fix addition', 'Changed addition.', task_contract='Addition returns the sum',
                             repo_root=str(SCOPE), evidence=[Evidence('test', 'pytest test_root_controls.py', exit_code=0)])
    assert decision.verdict == 'report_consistent'
    assert decision.evidence_status == 'asserted'
    assert decision.references_checked


def test_touch_membership_rejects_other_existing_file_control():
    assert check_references([Evidence('file', 'test_root_controls.py')], repo_root=str(SCOPE),
                            paths=['test_parent_rule.py']) == (['test_root_controls.py'], [])
