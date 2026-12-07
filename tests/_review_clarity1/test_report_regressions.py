"""Check the original safety/detail properties alongside the port's attribution."""
import pytest
import subprocess
from types import ModuleType

from g6.harness import patch_report


@pytest.fixture(scope='module')
def base_report():
    source = subprocess.check_output(['git', 'show', '2d9a37f6:src/g6/harness/patch_report.py']).decode('utf-8')
    module = ModuleType('review_clarity_base_report')
    exec(compile(source, '<base report>', 'exec'), vars(module))
    return module


def _scout(status):
    return {'evidence_status': status, 'reason': 'cap', 'repairs': 0, 'max_repairs': 3,
            'sets': [{'label': 'scout', 'ran': 1, 'left_out': '',
                      'refused': ['helper.py: not a test file']}],
            'failing': [], 'critic': {'verdict': 'failed', 'error': 'review parser rejected the response'}}


@pytest.mark.parametrize('needle', [
    pytest.param('helper.py: not a test file', id='refusal'),
    pytest.param('review parser rejected the response', id='reviewer-error'),
])
def test_asserted_scout_keeps_reported_refusals_and_reviewer_error(needle):
    report = patch_report.completion_report(_scout('asserted'), 'FINAL REVIEW')
    assert 'G6 did not run it' in report
    assert needle in report, report


def test_observed_scout_keeps_refusals_and_reviewer_error_control():
    report = patch_report.completion_report(_scout('observed_by_g6'), 'FINAL REVIEW')
    assert 'helper.py: not a test file' in report
    assert 'review parser rejected the response' in report


def test_base_asserted_scout_keeps_details_control(base_report):
    report = base_report.completion_report(_scout('asserted'), 'FINAL REVIEW')
    assert 'helper.py: not a test file' in report
    assert 'review parser rejected the response' in report


def _reviews(status):
    return {'evidence_status': status, 'reason': 'the agent left the code as it was',
            'repairs': 0, 'max_repairs': 3, 'left': 'The review used the old contract.',
            'reviews': [{'n': 1, 'file': 'probe.py', 'rule': 'sum', 'why': 'incorrect input',
                         'verdict': 'defect', 'results': {'probe.py': 'notes only'}, 'masked': 0}]}


def test_asserted_review_keeps_agents_reported_reason_for_leaving_code():
    report = patch_report.completion_report(_reviews('asserted'), 'FINAL REVIEW')
    assert 'G6 did not run it' in report
    assert 'The review used the old contract.' in report, report


def test_observed_review_keeps_agents_reason_control():
    report = patch_report.completion_report(_reviews('observed_by_g6'), 'FINAL REVIEW')
    assert 'The review used the old contract.' in report


def test_base_asserted_review_keeps_agents_reason_control(base_report):
    report = base_report.completion_report(_reviews('asserted'), 'FINAL REVIEW')
    assert 'The review used the old contract.' in report
