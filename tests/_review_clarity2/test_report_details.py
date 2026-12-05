"""Independent Review 2 checks; no model, repository setup, or filesystem fixture."""
from copy import deepcopy
import re

import pytest

from g6.harness.patch_report import BUDGET, completion_report, render


def reviews(status):
    return {'evidence_status': status, 'reason': 'a review reproduced nothing',
            'repairs': 0, 'max_repairs': 3, 'reviews': [
                {'n': 1, 'file': 'probe.py', 'rule': 'sum adds inputs', 'why': 'candidate reason',
                 'verdict': 'none', 'results': {}, 'masked': 2,
                 'claimed': 'first **claim** `x`', 'told': 'first answer failed: `missing import`'}]}


@pytest.mark.parametrize('field,text', [
    ('claimed', 'first **claim** `x`'), ('told', 'first answer failed: `missing import`'),
    ('masked', '2'),
])
def test_asserted_review_keeps_retry_and_masking_details(field, text):
    loop = reviews('asserted')
    report = completion_report(loop, 'FINAL REVIEW')
    if field == 'masked':
        assert 'mask' in report.lower() and text in report, 'reported masking count is absent'
    else:
        assert text in report, f'reported {field} detail is absent'
    assert 'G6 did not run it' in report


@pytest.mark.parametrize('field,text', [
    ('claimed', 'first **claim** `x`'), ('told', 'first answer failed: `missing import`'),
    ('masked', '2'),
])
def test_observed_review_keeps_retry_and_masking_details_control(field, text):
    report = completion_report(reviews('observed_by_g6'), 'FINAL REVIEW')
    if field == 'masked':
        assert '**Masked:**' in report and '2 values' in report
    else:
        assert text in report
    assert report.endswith('FINAL REVIEW')


def scout(status):
    return {'evidence_status': status, 'reason': 'cap', 'repairs': 0, 'max_repairs': 3,
            'sets': [{'label': 'scout', 'ran': 12, 'left_out': ''}],
            'failing': [f'scout:probe.py::test_case_{n}' for n in range(BUDGET['findings'] + 1)]}


def test_asserted_scout_names_the_location_of_omitted_failures():
    report = completion_report(scout('asserted'), 'FINAL REVIEW')
    assert re.search(r'and \d+ more', report) and ('state.json' in report or 'loop.failing' in report), report


def test_observed_scout_names_the_location_of_omitted_failures_control():
    report = completion_report(scout('observed_by_g6'), 'FINAL REVIEW')
    assert re.search(r'and \d+ more', report) and 'state.json' in report


@pytest.mark.parametrize('route', ['scout', 'reviews'])
def test_mixed_loop_preserves_its_observed_record(route):
    if route == 'scout':
        loop = scout('observed_by_g6')
        loop['failing'] = []
        loop['sets'] = [
            {'label': 'own-g6-probe', 'ran': 1, 'left_out': '', 'evidence_status': 'observed_by_g6'},
            {'label': 'caller-probe', 'ran': 1, 'left_out': '', 'evidence_status': 'asserted'},
        ]
        observed_detail = '- Ran `own-g6-probe`'
    else:
        loop = reviews('observed_by_g6')
        loop['reviews'][0].update(verdict='defect', results={'probe.py': 'passed'}, told='', claimed='')
        loop['reviews'][0]['evidence_status'] = 'observed_by_g6'
        loop['reviews'].append({'n': 2, 'file': '', 'rule': '', 'verdict': 'none',
                                'results': {}, 'evidence_status': 'asserted'})
        observed_detail = 'its test passes on the patch'
    report = completion_report(loop, 'FINAL REVIEW')
    assert observed_detail in report, 'G6-observed record was downgraded to caller-reported'
    assert 'G6 did not run it' in report


@pytest.mark.parametrize('route', ['scout', 'reviews'])
def test_homogeneous_observed_loop_preserves_its_observed_record_control(route):
    if route == 'scout':
        loop = scout('observed_by_g6')
        loop['sets'][0]['label'] = 'own-g6-probe'
        detail = '- Ran `own-g6-probe`'
    else:
        loop, detail = reviews('observed_by_g6'), 'its test passes on the patch'
        loop['reviews'][0].update(verdict='defect', results={'probe.py': 'passed'}, told='', claimed='')
    assert detail in completion_report(deepcopy(loop), 'FINAL REVIEW')


def static(status):
    return {'outcome': 'defect_detected', 'evidence_status': status,
            'completion': {'defects_reproduced': {'stated_and_repository_checks': [
                {'code': 'forbidden_dependency_added', 'check': 'layer', 'requirements': ['R1'],
                 'reproduction': {'kind': 'static', 'node': 'layer', 'command': 'ruff check module/core.py',
                                  'imports': [{'file': 'module/core.py', 'line': 9,
                                               'text': 'import module.web'}]}}]}}}


@pytest.mark.parametrize('text', ['module/core.py', 'import module.web', 'ruff check module/core.py'])
def test_asserted_static_finding_keeps_its_reported_location_and_source(text):
    report = render(static('asserted'))
    assert text in report, 'asserted static reproduction detail is absent'
    assert 'G6 did not run it' in report


@pytest.mark.parametrize('text', ['module/core.py', 'import module.web', 'ruff check module/core.py'])
def test_observed_static_finding_keeps_its_location_and_source_control(text):
    assert text in render(static('observed_by_g6'))
