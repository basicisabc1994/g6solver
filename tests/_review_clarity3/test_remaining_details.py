"""Independent checks of the repair-2 all-details rule."""
from copy import deepcopy
import subprocess
from types import ModuleType

import pytest

from g6.harness.patch_report import CAUTION, render


def proposed(status):
    return {'outcome': 'insufficient_evidence', 'evidence_status': status,
            'completion': {'defects_reproduced': {'proposed_checks': [{
                'code': 'proposed_check_failed', 'result': 'unconfirmed_failure',
                'requirement': 'R1', 'check': 'probe-addition',
                'reproduction': {'file': 'probe/test_add.py', 'node': 'probe/test_add.py::test_add',
                                 'at_base': 'error: cannot import the base API'}}]}}}


def test_asserted_proposed_reproduction_keeps_reported_base_result():
    report = render(proposed('asserted'))
    assert 'error: cannot import the base API' in report, 'reported reproduction.at_base is absent'
    assert 'G6 did not run it' in report


def test_observed_proposed_reproduction_keeps_base_result_control():
    report = render(proposed('observed_by_g6'))
    assert 'error: cannot import the base API' in report
    assert 'G6 did not run it' not in report


def test_asserted_proposed_reproduction_keeps_execution_caution():
    report = render(proposed('asserted'))
    assert CAUTION in report, 'execution caution is absent from the reported reproduction'


def test_observed_proposed_reproduction_keeps_execution_caution_control():
    assert CAUTION in render(proposed('observed_by_g6'))


def test_asserted_confirmed_reproduction_keeps_reported_compiler_origin():
    value = proposed('asserted')
    found = deepcopy(value['completion']['defects_reproduced'].pop('proposed_checks')[0])
    found['code'] = 'confirmed_expectation_failed'
    value['completion']['defects_reproduced']['stated_and_repository_checks'] = [found]
    report = render(value)
    assert 'example.v1' in report, 'reported confirmed reproduction compiler is absent'
    assert 'G6 did not run it' in report


def test_observed_confirmed_reproduction_keeps_compiler_origin_control():
    value = proposed('observed_by_g6')
    found = deepcopy(value['completion']['defects_reproduced'].pop('proposed_checks')[0])
    found['code'] = 'confirmed_expectation_failed'
    value['completion']['defects_reproduced']['stated_and_repository_checks'] = [found]
    assert 'example.v1' in render(value)


@pytest.mark.parametrize('detail', ['base-result', 'caution', 'compiler'])
def test_base_asserted_reproduction_keeps_detail_control(detail):
    base = ModuleType('review3_base_report')
    source = subprocess.check_output(['git', 'show', '2d9a37f6:src/g6/harness/patch_report.py']).decode('utf-8')
    exec(compile(source, '<base renderer>', 'exec'), vars(base))
    value = proposed('asserted')
    if detail == 'compiler':
        found = value['completion']['defects_reproduced'].pop('proposed_checks')[0]
        found['code'] = 'confirmed_expectation_failed'
        value['completion']['defects_reproduced']['stated_and_repository_checks'] = [found]
    expected = {'base-result': 'error: cannot import the base API', 'caution': CAUTION,
                'compiler': 'example.v1'}[detail]
    assert expected in base.render(value)
