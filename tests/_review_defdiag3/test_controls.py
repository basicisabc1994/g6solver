"""Supplementary adversarial controls, unexecuted because pytest is sandbox-limited."""
import copy
from contextlib import contextmanager
from pathlib import Path

import pytest

from g6.core.ledger import digest
from g6.harness import patch_review, verification_search as vs
from g6.workforce import repo_tests
from tests.harness.test_discriminate import _restored_race
from tests.harness.test_proposed_checks import result

pytestmark = pytest.mark.usefixtures('declared_mcp_grants')


def _setup(monkeypatch):
    args, race, executions, live, reviewed, sha = _restored_race(monkeypatch)
    args['search'] = {'propose': False}
    monkeypatch.setattr(repo_tests, 'collect', lambda *a, **kw: {'status': 'uncertain', 'reason': 'synthetic'})
    monkeypatch.setattr(patch_review.time, 'monotonic', lambda: 1.0)
    monkeypatch.setattr(vs, '_clock', lambda: 1.0)
    return args, race, executions, live, reviewed, sha


@pytest.mark.parametrize('closing', ['complete', 'none', 'partial', 'unreadable'])
def test_control_closing_snapshot_and_every_other_assessment_field(monkeypatch, closing):
    args, _, executions, _, reviewed, _ = _setup(monkeypatch)
    final = {'complete': dict(reviewed), 'none': None, 'partial': {},
             'unreadable': {'calc.py': 'unreadable'}}[closing]
    monkeypatch.setattr(patch_review, '_closing', lambda *a, **kw: ({}, [], final))
    plain_args = copy.deepcopy(args)
    del plain_args['proposed_checks'][0]['explanations']
    plain = patch_review.review_patch(**plain_args)
    predicted = patch_review.review_patch(**args)
    assert len(executions) == 2
    [reading] = predicted['assessment']['explanations']
    assert reading['observed'] == 'not_refuted'
    assert reading['consistent_with'] == (['check_stale_or_wrong'] if closing == 'complete' else [])
    remainder = copy.deepcopy(predicted['assessment'])
    del remainder['explanations']
    assert remainder == plain['assessment']
    for key in ('completion_state', 'reliability_label', 'warning_card', 'gate', 'merge', 'artifact_digest'):
        assert predicted[key] == plain[key], key


@pytest.mark.parametrize('mode', ['exact', 'latin1', 'renamed', 'replaced', 'timeout', 'refusal', 'other-start'])
def test_control_exact_utf8_test_and_its_own_completed_run_are_required(monkeypatch, mode):
    args, _, _, _, reviewed, sha = _setup(monkeypatch)
    # Both UTF-8 and latin1 byte forms are executable under this cookie; only
    # the caller's exact UTF-8 form grants attribution.
    own = "# coding: latin-1\ndef test_sum():\n    assert 'caf\N{LATIN SMALL LETTER E WITH ACUTE}'\n"
    args['proposed_checks'][0]['source'] = own
    copied, calls = {}, []
    root = Path(args['repo'])

    @contextmanager
    def copy_tree(*a, **kw):
        copied.clear()
        copied.update(reviewed)
        for rel, text in kw['before'].items():
            assert text == own
            if mode == 'latin1':
                import hashlib
                copied[rel] = hashlib.sha256(text.encode('latin1')).hexdigest()
            elif mode == 'renamed':
                copied[rel.replace('test_g6_discriminate.py', 'test_other.py')] = sha(text)
            else:
                copied[rel] = sha('def test_sum():\n    assert False\n' if mode == 'replaced' else text)
        yield root / 'synthetic-copy'

    def execute(copy_root, nodes, **kw):
        calls.append(nodes)
        if mode == 'timeout':
            return result(nodes, verdict='timed_out', digest=digest(copied))
        if mode == 'refusal':
            return {'verdict': 'not_run', 'said': 'synthetic refusal'}
        return result(nodes, digest='f' * 64 if mode == 'other-start' else digest(copied))

    monkeypatch.setattr(repo_tests, 'repository_copy', copy_tree)
    monkeypatch.setattr(repo_tests, '_copy_snapshot', lambda *a, **kw: dict(copied))
    monkeypatch.setattr(repo_tests, '_run', execute)
    reply = patch_review.review_patch(**args)
    [reading] = reply['assessment']['explanations']
    assert len(calls) == (0 if mode == 'renamed' else 1)
    assert reading['consistent_with'] == (['check_stale_or_wrong'] if mode == 'exact' else [])
    if mode != 'exact':
        assert {r['reading'] for r in reading['explanations']} == {'not_decided'}


def test_control_two_checks_sharing_one_placement_keep_their_own_results(monkeypatch):
    args, _, _, _, _, _ = _setup(monkeypatch)
    source = 'def test_fail():\n    assert False\n\ndef test_pass():\n    assert True\n'
    first = args['proposed_checks'][0]
    first.update(source=source, test='test_fail')
    second = {**copy.deepcopy(first), 'id': 'other', 'test': 'test_pass'}
    args['proposed_checks'].append(second)
    seen = []
    execute = repo_tests._run

    def run(copy_root, nodes, **kw):
        ran = execute(copy_root, nodes, **kw)
        [node] = nodes
        seen.append(node)
        return result(failed=nodes, digest=ran['source_before']) if node.endswith('::test_fail') else ran

    monkeypatch.setattr(repo_tests, '_run', run)
    reply = patch_review.review_patch(**args)
    assert len(seen) == 2
    assert seen[0].partition('::')[0] == seen[1].partition('::')[0]
    readings = reply['assessment']['explanations']
    assert [r['observed'] for r in readings] == ['unconfirmed_failure', 'not_refuted']
    assert [r['consistent_with'] for r in readings] == [['patch_wrong_for_case'], ['check_stale_or_wrong']]
