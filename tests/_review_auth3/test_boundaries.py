"""Independent authority and report checks for c96da929; synthetic inputs only."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from g6.harness import authority as a, patch_review as pr
from g6.workforce import repo_tests as rt
from tests.harness.test_investigation_authority import record
from tests._review_auth2.test_authority_boundaries import public_review
from tests._review_auth2.test_subtest_boundaries import NODE, raw


def admission(kind='symptom'):
    return {'class': kind, 'false_alarms': 1, 'n': 60, 'wilson_95_upper': .09,
            'calibration_digest': 'a' * 64, 'date': '2026-11-29'}


def test_deep_admissions_block_after_reaching_the_loader(monkeypatch):
    seen = []
    original = a.load_classes
    def observed(path=None):
        seen.append(path)
        return original(path)
    monkeypatch.setattr(a, 'load_classes', observed)
    # CPython 3.12's C decoder can exceed Python's recursion limit before it
    # refuses. First establish that this input really exceeds the decoder.
    depth = max(10000, sys.getrecursionlimit() * 4)
    text = '[' * depth + ']' * depth
    with pytest.raises(RecursionError):
        json.loads(text)
    monkeypatch.setattr(Path, 'read_text', lambda *args, **kw: text)
    got = pr.review_patch('unused', task='Addition returns the sum.',
        requirements=[{'id': 'R1', 'text': 'Addition returns the sum.', 'checks': []}],
        investigation={'results': [{'requirement_id': 'R1', 'result': record()}]})
    assert seen, got
    assert got['completion_state'] == 'blocked-escalated'


def test_deep_control_invalid_json_blocks_after_reaching_loader(monkeypatch):
    seen = []
    original = a.load_classes
    def observed(path=None):
        seen.append(path)
        return original(path)
    monkeypatch.setattr(a, 'load_classes', observed)
    monkeypatch.setattr(Path, 'read_text', lambda *args, **kw: '[')
    got = pr.review_patch('unused', task='Addition returns the sum.',
        requirements=[{'id': 'R1', 'text': 'Addition returns the sum.', 'checks': []}],
        investigation={'results': [{'requirement_id': 'R1', 'result': record()}]})
    assert seen and got['completion_state'] == 'blocked-escalated'


def test_review2_depth_control_does_not_exceed_this_decoders_limit():
    depth = sys.getrecursionlimit() + 100
    assert isinstance(json.loads('[' * depth + ']' * depth), list)


@pytest.mark.parametrize('checks_written', [set(), {'test_a.py'}, {'test_a.py', 'test_b.py'}])
def test_authorship_sentence_requires_every_stated_check(checks_written):
    checks = [{'id': name, 'provenance': 'stated', 'verdict': 'passed'}
              for name in ['test_a.py', 'test_b.py']]
    reqs = [{'id': 'R1', 'text': 'Addition returns the sum.', 'kind': 'change', 'provenance': 'stated',
             'status': pr.PASSED_ON_CHECKS, 'checks': checks}]
    lift = a.classify(record(), requirement='R1', admitted=True)
    reasons, defects = [], []
    assert pr._apply_investigation([lift], reqs, reasons, defects, ['R1']) == []
    baseline = {'tier': 2, 'check': pr.AT_BASE, 'command': 'pytest', 'verdict': 'passed', 'passed': 2,
                'failed': 0, 'tests': ['test_a.py', 'test_b.py'], 'provenance': 'stated', 'seconds': 0.0,
                'outcomes': {'test_a.py': 'passed', 'test_b.py': 'passed'}}
    got = pr._reply(SimpleNamespace(files=('calc.py',), base_commit='a' * 40), reqs, reasons, [],
                    [baseline], [], [], {}, {}, [], 'b' * 64, '', {}, pr.time.monotonic(), defects=defects,
                    issuer_inputs={'check_sha': {c['id']: 'c' * 64 for c in checks},
                                   'written': lambda c: c in checks_written, 'investigation': [lift]})['assessment']
    assert got['outcome'] == pr.SUPPORTED
    assert ('stated checks were written with the patch' in got['report']) == (len(checks_written) == 2)
    assert set(got['requirements'][0]['investigation_lift']['written_with_patch']) == checks_written


def test_an_actually_admitted_lift_cannot_lift_a_repository_failure():
    lift = a.classify(record(), requirement='R1', admitted=True)
    assert lift['disposition'] == 'positive'
    reqs = [{'id': 'R1', 'status': pr.FAILED, 'checks': [{'id': 'test_calc.py', 'verdict': 'failed'}]}]
    before = deepcopy(reqs)
    reasons, defects = [], []
    assert pr._apply_investigation([lift], reqs, reasons, defects, ['R1']) == ['R1']
    assert reqs == before and not reasons and not defects


def test_admitted_invented_receipts_with_digests_do_not_accuse(public_review, monkeypatch):
    from g6.workforce import receipt_store
    monkeypatch.setattr(Path, 'read_text', lambda *args, **kw: json.dumps([admission()]))
    seen = []
    def unknown(receipt, *, artifact_digest):
        seen.append((receipt, artifact_digest))
        return receipt_store.UNKNOWN, None
    monkeypatch.setattr(receipt_store, 'check', unknown)
    got = public_review({'results': [{'requirement_id': 'R1', 'result': record(patch='failed')}],
                         'base_digest': 'b' * 64, 'patch_digest': 'd' * 64})['assessment']
    assert seen and got['outcome'] == pr.INSUFFICIENT
    assert got['completion']['investigation'][0]['disposition'] == 'question'


@pytest.mark.parametrize('position', [0, 1])
@pytest.mark.parametrize('member', ['class', 'false_alarms', 'n', 'wilson_95_upper', 'calibration_digest', 'date'])
def test_every_duplicate_member_refuses_the_whole_file(monkeypatch, position, member):
    rows = [json.dumps(admission('variant')), json.dumps(admission('sibling'))]
    text = rows[position]
    rows[position] = '{' + json.dumps(member) + ': ' + json.dumps(admission()[member]) + ', ' + text[1:]
    monkeypatch.setattr(Path, 'read_text', lambda *args, **kw: '[' + ','.join(rows) + ']')
    with pytest.raises(ValueError, match='duplicate member'):
        a.load_classes()


def test_duplicate_control_no_duplicate_admits_both_classes(monkeypatch):
    text = json.dumps([admission('variant'), admission('sibling')])
    monkeypatch.setattr(Path, 'read_text', lambda *args, **kw: text)
    assert set(a.load_classes()) == {'variant', 'sibling'}


def test_documented_receipt_store_is_only_consulted_before_an_accusation(monkeypatch):
    """authority.py says it asks the store 'only before an accusation'."""
    from g6.workforce import receipt_store
    monkeypatch.setattr(Path, 'read_text', lambda *args, **kw: json.dumps([admission()]))
    seen = []
    def matched(receipt, *, artifact_digest):
        seen.append((receipt, artifact_digest))
        return receipt_store.MATCHED, {}
    monkeypatch.setattr(receipt_store, 'check', matched)
    got = a.prepare({'results': [{'requirement_id': 'R1', 'result': record()}],
                     'base_digest': 'b' * 64, 'patch_digest': 'd' * 64}, ['R1'])
    assert got[0]['disposition'] == 'positive'
    assert 'only before an accusation' not in a.__doc__ or seen == [], seen


def test_receipt_store_control_unadmitted_lift_does_not_consult_store(monkeypatch):
    from g6.workforce import receipt_store
    monkeypatch.setattr(Path, 'read_text', lambda *args, **kw: '[]')
    def unexpected(*args, **kw):
        raise AssertionError('unadmitted record must not consult the receipt store')
    monkeypatch.setattr(receipt_store, 'check', unexpected)
    got = a.prepare({'results': [{'requirement_id': 'R1', 'result': record()}],
                     'base_digest': 'b' * 64, 'patch_digest': 'd' * 64}, ['R1'])
    assert got[0]['disposition'] == 'note'


@pytest.mark.parametrize('parent', ['passed', 'skipped'])
@pytest.mark.parametrize('malformed', [None, {}, {'passed': 1}, {'passed': 1, 'failed': 0, 'skipped': 0,
    'messages': '', 'error': 1}])
def test_unparsed_subtests_under_passing_or_skipped_parent_are_unknown(parent, malformed):
    value = raw(passed=1, call=parent)
    value['subtests'][NODE] = malformed
    got = rt.read_report(value)
    assert not got.valid and got.body_result(NODE) == 'unknown'
    assert rt.read_report(got.wire()).body_result(NODE) == 'unknown'


def test_non_utf8_progress_is_withheld():
    def unreadable(**kw):
        raise UnicodeDecodeError('utf-8', b'\xff', 0, 1, 'invalid start byte')
    got = rt._progress({'passed': 1, 'skipped': 0, 'failures': 0, 'errors': 0},
                       SimpleNamespace(read_text=unreadable))
    assert got['expected'] is None
    assert rt._judge(0, got, '', []) == 'incomplete'
