# SPDX-License-Identifier: Apache-2.0
"""Rule 1: observed correct reviews retain 1.0 outcomes and acceptance wording.

The base renderer is loaded from read-only git, without checking out or writing any git object.
These producer-boundary fixtures exercise report attribution, not OS confinement.
"""
import copy
import subprocess
import time
from types import ModuleType, SimpleNamespace

import pytest

from g6.harness import completion_loop, patch_report, patch_review


@pytest.fixture(scope='module')
def base_report():
    source = subprocess.check_output([
        'git', 'show', '2d9a37f6:src/g6/harness/patch_report.py']).decode('utf-8')
    module = ModuleType('clarity_base_report')
    exec(compile(source, '<2d9a37f6 patch_report>', 'exec'), vars(module))
    return module


def assessment():
    return {
        'outcome': 'supported_within_scope', 'evidence_status': 'observed_by_g6',
        'requirements': [{'id': 'R1', 'text': 'sum adds inputs', 'checks': ['test_sum.py::test_sum']}],
        'scope': {'artifact_digest': 'artifact', 'base_commit': 'base', 'seconds': 0,
                  'checks_run': [
                      {'check': 'stated checks and extra tests', 'verdict': 'passed', 'passed': 1},
                      {'check': 'stated checks at the base commit', 'verdict': 'failed',
                       'outcomes': {'test_sum.py::test_sum': 'failed'}}]},
        'completion': {
            'demonstrated': [{'requirement': 'R1', 'checks': ['test_sum.py::test_sum']}],
            'activities': [{'activity': 'proposed check', 'check': 'probe', 'result': 'not_refuted'}]},
    }


@pytest.mark.parametrize('rule', ['W4-headline', 'W4-gate', 'findings', 'proposed-findings',
                                  'demonstrated', 'activities', 'tested', 'confirmed'])
def test_rule1_observed_sections_keep_base_words_and_outcome(base_report, rule):
    one = assessment()
    if rule == 'findings':
        # An empty findings bucket on a correct patch must stay empty.
        one['completion']['defects_reproduced'] = {'stated_and_repository_checks': []}
    elif rule == 'proposed-findings':
        one['completion']['defects_reproduced'] = {'proposed_checks': []}
    elif rule == 'confirmed':
        one['confirmed_expectations'] = {'expectations': [{
            'question': {}, 'answer': {}, 'check': {'result': 'passed'}}]}
    before = copy.deepcopy(one)
    expected = base_report.render(one)
    actual = patch_report.render(one)
    assert actual == expected, rule
    assert one == before
    assert one['outcome'] == 'supported_within_scope'
    assert '**Supported within its stated scope** (supported_within_scope)' in actual
    assert 'every requirement passed a stated check' in actual
    assert 'G6 did not run it' not in actual
    assert 'Agent-reported' not in actual
    assert patch_report.card(one) == base_report.card(one)


@pytest.mark.parametrize('kind', ['scout', 'reviews'])
def test_rule1_W5_observed_loop_keeps_base_report_and_final_headings(base_report, kind):
    one = assessment()
    review = completion_loop._ReviewText(patch_report.render(one), one)
    loop = {'evidence_status': 'observed_by_g6', 'reason': 'no probe failed', 'repairs': 0,
            'max_repairs': 3, 'failing': [], 'critic': None, 'boundary': 'fixture',
            'sets': [{'label': 'scout', 'ran': 1, 'left_out': '', 'refused': []}]}
    if kind == 'reviews':
        loop.update(reviews=[{'n': 1, 'file': '', 'rule': '', 'verdict': 'none', 'results': {}, 'masked': 0}],
                    ending='clean')
    actual = patch_report.completion_report(loop, review)
    assert actual == base_report.completion_report(loop, review)
    assert '\n## Reproduced findings\n' in actual
    assert '\n## How this was decided\n' in actual
    assert '**Supported within its stated scope**' in actual
    assert actual.count('- **Checked:**') == 1
    assert 'G6 did not run it' not in actual


@pytest.mark.parametrize('at_base', ['passed', 'failed', 'not_run'])
def test_rule1_W6_base_outcomes_keep_their_old_meaning(base_report, at_base):
    one = assessment()
    one['scope']['checks_run'][1]['outcomes'] = {'test_sum.py::test_sum': at_base}
    assert patch_report.render(one) == base_report.render(one)


def test_rule1_P3_internal_correct_review_keeps_supported_outcome_and_words(base_report):
    run = patch_review._record(1, 'stated checks and extra tests', ['test_sum.py::test_sum'],
                               {'verdict': 'passed', 'passed': 1})
    reply = patch_review._reply(SimpleNamespace(repo='repo', base_commit='base', files=[]), [], [], [], [run], [], [],
                                {}, {}, [], 'artifact', 'sum', {}, time.monotonic())
    one = reply['assessment']
    assert one['outcome'] == 'supported_within_scope'
    assert one['report'] == base_report.render(one)
    assert 'G6 did not run it' not in one['report']
    assert 'Agent-reported' not in one['report']


def test_root_only_trigger_preserves_protected_paths_meaning():
    from g6.coding_agent_gate import Evidence, verify_answer
    out = verify_answer('Fix sum', 'Changed sum.', task_contract='sum adds inputs',
                        evidence=[Evidence('test', 'pytest tests/unchanged.py', exit_code=0)],
                        touched_paths=['src/sum.py'])
    assert 'EVIDENCE_REF_MISSING' not in {finding.code for finding in out.findings}
    assert out.to_dict()['references_checked'] is False


def test_missing_pytest_with_root_fails_closed(tmp_path, monkeypatch):
    import builtins
    from g6.coding_agent_gate import Evidence, verify_answer
    original = builtins.__import__
    def unavailable(name, *args, **kwargs):
        if name == '_pytest.config':
            raise ImportError('pytest absent in runtime')
        return original(name, *args, **kwargs)
    (tmp_path / 'test_sum.py').write_text('def test_sum(): assert 1 + 1 == 2\n', encoding='utf-8')
    monkeypatch.setattr(builtins, '__import__', unavailable)
    out = verify_answer('Fix sum', 'Changed sum.', task_contract='sum adds inputs', repo_root=str(tmp_path),
                        evidence=[Evidence('test', 'pytest test_sum.py', exit_code=0)])
    assert out.verdict == 'revise'
    assert 'EVIDENCE_REF_MISSING' in {finding.code for finding in out.findings}
    assert out.to_dict()['references_checked'] is False
