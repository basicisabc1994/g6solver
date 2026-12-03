"""Independent all-details and per-record attribution checks for the last review."""
import pytest

from g6.harness import patch_report as pr


@pytest.mark.parametrize('status', ['asserted', 'observed_by_g6'])
def test_regression_reproduction_keeps_its_reported_base_result(status):
    found = {'code': 'derived_test_regressed', 'check': 'tests/test_sum.py::test_sum',
             'requirements': ['R1'], 'reproduction': {'kind': 'executable',
                 'node': 'tests/test_sum.py::test_sum'}}
    value = {'outcome': 'defect_detected', 'evidence_status': status, 'completion': {
        'defects_reproduced': {'stated_and_repository_checks': [found]}}}
    text = pr.render(value)
    reproduction = next(line for line in text.splitlines() if 'reproduction:' in line or 'Reproduce:' in line)
    assert 'passes at the base commit' in reproduction, 'the regression reproduction lost its base pass'
    if status == 'asserted':
        assert 'G6 did not run it' in text


@pytest.mark.parametrize('status', ['asserted', 'observed_by_g6'])
def test_static_reproduction_keeps_its_reported_base_absence(status):
    found = {'code': 'forbidden_dependency_added', 'check': 'layer', 'requirements': ['R1'],
             'reproduction': {'kind': 'static', 'imports': [
                 {'file': 'shop/core.py', 'line': 1, 'text': 'import shop.web'}]}}
    text = pr.render({'outcome': 'defect_detected', 'evidence_status': status,
                      'completion': {'defects_reproduced': {'stated_and_repository_checks': [found]}}})
    assert "base commit's files have no such import" in text, 'the static finding lost its base absence'
    if status == 'asserted':
        assert 'G6 did not run it' in text


@pytest.mark.parametrize('status', ['asserted', 'observed_by_g6'])
def test_base_run_keeps_its_reported_mixed_outcomes(status):
    value = {'outcome': 'insufficient_evidence', 'evidence_status': status,
             'scope': {'checks_run': [{'check': 'stated checks at the base commit',
                 'verdict': 'failed', 'passed': 1,
                 'outcomes': {'tests/test_a.py::test_a': 'failed',
                              'tests/test_b.py::test_b': 'passed',
                              'tests/test_c.py::test_c': 'not_run'}}]}}
    text = pr.render(value)
    assert '1 of the 3 stated checks' in text, 'the base run lost its per-outcome totals'
    assert '1 could not run there' in text
    if status == 'asserted':
        assert 'G6 did not run it' in text


@pytest.mark.parametrize('status', ['asserted', 'observed_by_g6'])
def test_critic_record_keeps_its_own_observed_attribution_among_asserted_sets(status):
    loop = {'evidence_status': 'observed_by_g6', 'reason': 'cap', 'repairs': 0, 'max_repairs': 3,
            'sets': [{'label': 'caller', 'ran': 1, 'evidence_status': 'asserted'}],
            'critic': {'verdict': 'none', 'evidence_status': status}}
    text = pr.completion_report(loop, 'FINAL REVIEW')
    if status == 'observed_by_g6':
        assert 'A reviewer from another model family read the patch once: `none`.' in text, (
            'G6-observed critic was relabelled as reported')
        assert 'Reported reviewer verdict:' not in text
    else:
        assert 'Reported reviewer verdict: `none`.' in text
    assert 'Reported set `caller`' in text
    assert '**Result:**' not in text


@pytest.mark.parametrize('status', ['asserted', 'observed_by_g6'])
def test_asserted_critic_prevents_observed_aggregate(status):
    loop = {'evidence_status': 'observed_by_g6', 'reason': 'cap', 'repairs': 0, 'max_repairs': 3,
            'sets': [{'label': 'own', 'ran': 1, 'evidence_status': 'observed_by_g6'}],
            'critic': {'verdict': 'none', 'evidence_status': status}}
    text = pr.completion_report(loop, 'FINAL REVIEW')
    if status == 'asserted':
        assert 'Reported reviewer verdict: `none`.' in text, 'caller critic was shown as G6-observed'
        assert '**Result:**' not in text
    else:
        assert 'A reviewer from another model family read the patch once: `none`.' in text
        assert '**Result:**' in text
