"""Review 3 candidates. Not executed here: pytest basetemp was sandbox-limited.

All repository/executor I/O is synthetic. No host, model or network is used.
The base replacement candidate retains the real _run_check and run_at_base.
"""
from contextlib import contextmanager
from pathlib import Path

import pytest

from g6.core.ledger import digest
from g6.harness import discriminate, patch_review, verification_search as vs
from g6.mcp import review_reply
from g6.workforce import repo_tests
from tests.harness import test_discriminate as original
from tests.harness import test_discriminate_port as port
from tests.harness.test_proposed_checks import result

pytestmark = pytest.mark.usefixtures('declared_mcp_grants')


def _base_overlay_review(monkeypatch, *, replace_base):
    real_base = repo_tests.run_at_base
    args, _, _, _, reviewed, sha = original._restored_race(monkeypatch)
    args['search'] = {'propose': False}
    monkeypatch.setattr(patch_review.time, 'monotonic', lambda: 1.0)
    monkeypatch.setattr(vs, '_clock', lambda: 1.0)
    monkeypatch.setattr(repo_tests, 'collect', lambda *a, **kw: {'status': 'uncertain', 'reason': 'synthetic'})
    own = 'from calc import add\n\ndef test_sum():\n    assert add(2, 3) == -1\n'
    other = 'def test_sum():\n    assert False\n'
    check = args['proposed_checks'][0]
    check.update(source=own, intent='preserve', explanations=[
        {'id': 'regression', 'said': 'the patch broke preserved behaviour', 'predicts': 'counterexample'},
        {'id': 'bad_check', 'said': 'the check already fails at the base', 'predicts': 'fails_on_base_too'}])
    root = Path(args['repo'])
    copied, executions = {}, []
    copies = [0]

    @contextmanager
    def copy_tree(*a, **kw):
        copies[0] += 1
        base = copies[0] == 2
        copied.clear()
        copied.update(reviewed)
        for rel, source in kw['before'].items():
            assert source == own
            copied[rel] = sha(other if base and replace_base else source)
        yield root / 'synthetic-copy'

    @contextmanager
    def base_revision(change, copy_root, deadline, **kw):
        # Model the base restoration, retaining the real run_at_base adapter.
        copied['calc.py'] = sha('def add(a, b):\n    return a - b\n')
        yield

    def execute(copy_root, nodes, **kw):
        [node] = nodes
        placed = node.partition('::')[0]
        base = copies[0] == 2
        actual = copied[placed]
        executions.append((base, actual))
        # The caller's test passes only against subtraction; the replacement fails.
        failed = not base or actual == sha(other)
        return result(failed=nodes, digest=digest(copied)) if failed else result(nodes, digest=digest(copied))

    monkeypatch.setattr(repo_tests, 'repository_copy', copy_tree)
    monkeypatch.setattr(repo_tests, '_base_revision', base_revision)
    monkeypatch.setattr(repo_tests, '_copy_snapshot', lambda *a, **kw: dict(copied))
    monkeypatch.setattr(repo_tests, '_run', execute)
    monkeypatch.setattr(repo_tests, 'run_at_base', real_base)
    reply = patch_review.review_patch(**args)
    assert 'assessment' in reply, reply
    assert executions == [(False, sha(own)), (True, sha(other if replace_base else own))]
    assert not any(r['stage'] == 'integrity' for r in reply['assessment']['reasons'])
    [reading] = reply['assessment']['explanations']
    return reading


def test_candidate_replaced_base_test_cannot_decide_a_preserve_reading(monkeypatch):
    reading = _base_overlay_review(monkeypatch, replace_base=True)
    assert reading['observed'] == 'fails_on_base_too', reading
    assert reading['consistent_with'] == [], reading
    assert {r['reading'] for r in reading['explanations']} == {'not_decided'}


def test_control_original_base_test_decides_the_preserve_reading(monkeypatch):
    reading = _base_overlay_review(monkeypatch, replace_base=False)
    assert reading['observed'] == 'counterexample', reading
    assert reading['consistent_with'] == ['regression'], reading


def _exercise_existing_dd2_lane(monkeypatch, *, freeze_search_clock):
    real_fixture = original._restored_race
    execution_lists = []

    def capture_fixture(*a, **kw):
        held = real_fixture(*a, **kw)
        execution_lists.append(held[2])
        return held

    monkeypatch.setattr(original, '_restored_race', capture_fixture)
    if freeze_search_clock:
        monkeypatch.setattr(vs, '_clock', lambda: 1.0)
    port.test_dd2_predictions_leave_the_entire_assessment_and_check_records_unchanged(monkeypatch, 'clean')
    [executions] = execution_lists
    return executions


def test_candidate_existing_dd2_clean_comparison_really_runs_both_checks(monkeypatch):
    executions = _exercise_existing_dd2_lane(monkeypatch, freeze_search_clock=False)
    assert len(executions) == 2, 'DD-2 clean assessment comparison passed without either patch check running'


def test_control_existing_dd2_comparison_runs_with_both_clocks_frozen(monkeypatch):
    executions = _exercise_existing_dd2_lane(monkeypatch, freeze_search_clock=True)
    assert len(executions) == 2


def _compact_pair(*, predictions):
    reply = {'ok': True, 'completion_state': 'qualified-draft', 'reliability_label': 'qualified-draft',
             'assessment': {'report': 'report', 'outcome': 'insufficient_evidence',
                            'reasons': [{'stage': 'evidence', 'code': 'synthetic', 'detail': 'R' * 700}],
                            'next_actions': [], 'unknowns': []},
             'warning_card': {'code': 'G6_E_PATCH_REVIEW', 'message': 'W' * 700}}
    plain = review_reply.compact(reply, 'job', None)
    if predictions:
        stated = discriminate.explanations([
            {'id': 'a', 'said': 'A' * 300, 'predicts': 'unconfirmed_failure'},
            {'id': 'b', 'said': 'B' * 300, 'predicts': 'not_refuted'}], 'change')
        reply['assessment']['explanations'] = [discriminate.read(
            stated, 'not_refuted', check=f'check{i}', requirement='diagnosis', intent='change')
            for i in range(vs.MAX_CHECKS)]
    return plain, review_reply.compact(reply, 'job', None)


def test_candidate_compact_readings_do_not_shorten_existing_reasons_or_warning():
    plain, predicted = _compact_pair(predictions=True)
    assert predicted['assessment']['reasons'] == plain['assessment']['reasons']
    assert predicted['warning_card'] == plain['warning_card']


def test_control_plain_compact_reasons_and_warning_are_kept():
    plain, again = _compact_pair(predictions=False)
    assert plain == again
    assert len(plain['assessment']['reasons'][0]['detail']) == 700
    assert len(plain['warning_card']['message']) == 700
