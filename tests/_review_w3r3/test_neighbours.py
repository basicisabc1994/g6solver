"""Offline contract controls for repair 2; no host or probe execution."""
from contextlib import contextmanager
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from g6.core import keys
from g6.core.llm import NoModel
from g6.harness import completion_defaults as defaults, completion_loop as loop, investigator as inv


@pytest.fixture(autouse=True)
def synthetic_settings(monkeypatch):
    monkeypatch.setattr(keys, 'read', lambda: {})


def probe():
    return dict(id='rule', kind='symptom', path='tests/test_rule.py',
                quotes=['add returns the sum'], target='calc:add', rationale='Exercise the rule')


@pytest.mark.parametrize('masked', [False, True])
@pytest.mark.parametrize('value', [('x"\\\n\U0001f9ea') * 1000, 'password = \'abcd\' ' * 1000,
                                   '-----BEGIN ' 'PRIVATE KEY-----\nsynthetic'])
def test_six_results_escaped_masked_and_dropped_are_counted(masked, value):
    results = []
    for index in range(7):
        record = inv.ProbeResult(probe=probe() | dict(id=f'rule{index}', target=value,
            path=f'tests/test_rule{index}.py'), quotes_verified=True, base='failed', patch='passed',
            receipts=inv.Receipts(base='b', patch='p'), written_by='investigator', round=index // 2 + 1)
        results.append(record.model_dump(mode='json'))
    report = inv.InvestigationReport(results=results, not_reached=['\U0001f9ea' * 400] * 6)
    original = report.model_dump(mode='json')
    token = loop._STOP_INVESTIGATION.set({'report': report})
    try:
        prefix = loop._reproduction_prefix(masked=masked)
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    assert len(prefix) <= 16000 and report.model_dump(mode='json') == original
    data = json.loads(prefix.split('\n', 2)[2])
    assert len(data['results']) + data.get('results_dropped', 0) == 7
    assert len(data['not_reached']) + data.get('not_reached_dropped', 0) == 6
    for shown, original in zip(data['results'], results):
        for key in ('receipts', 'base', 'patch', 'round', 'quotes_verified'):
            assert shown[key] == original[key]
        # JSON decoding and UTF-8 encoding must preserve complete code points.
        assert shown['probe']['target'].encode('utf-8')
    if masked:
        assert 'abcd' not in prefix


@pytest.mark.parametrize('source', ['#' + 'a' * 7990 + "\n# password = 'abcd'\n" + 'b' * 500,
                                   '#'+ 'a' * 7990 + '\U0001f9ea' + 'b' * 500])
def test_source_mask_and_unicode_crossing_cut_are_bounded_and_visible(source):
    report = inv.InvestigationReport(results=[dict(probe=probe(), base='failed', patch='passed',
        receipts=dict(base='b', patch='p'))], sources={probe()['path']: source})
    token = loop._STOP_INVESTIGATION.set({'report': report})
    try:
        prefix = loop._reproduction_prefix(masked=True)
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    data = json.loads(prefix.split('\n', 2)[2])
    shown = data['sources'][probe()['path']]
    assert len(prefix) <= 16000 and len(shown) <= 8000
    assert shown.endswith('[cut]') and shown.encode('utf-8')
    assert 'abcd' not in prefix


@pytest.mark.parametrize('failure', ['session', 'workspace', 'immediate'])
def test_failed_or_early_investigation_still_allows_fresh_final_review(tmp_path, monkeypatch, failure):
    from g6.harness import verification_proposer
    from g6.mcp import review_standard
    from g6.workforce import patch_checks

    now, calls, deadlines = [100.0], [], []
    change = SimpleNamespace(repo=tmp_path)
    monkeypatch.setattr(loop, '_clock', lambda: now[0])
    monkeypatch.setattr(inv.time, 'monotonic', lambda: now[0])
    monkeypatch.setattr(loop.repo_tests, 'change', lambda *args: change)
    monkeypatch.setattr(loop.repo_tests, 'snapshot', lambda *args: {'calc.py': 'same'})
    monkeypatch.setattr(inv, '_prepare', lambda *args: ('add returns the sum', 'diff'))
    monkeypatch.setattr(inv, '_context', lambda *args: ({}, [], {}))

    @contextmanager
    def workspace(*args):
        if failure == 'workspace':
            raise OSError('synthetic workspace failure')
        yield tmp_path

    def session(request):
        if failure == 'session':
            raise RuntimeError('synthetic session failure')

    monkeypatch.setattr(inv, '_workspace', workspace)
    monkeypatch.setattr(inv, '_run', lambda *args, **kwargs: pytest.fail('probe must not run'))
    factory = inv.SessionFactory({'codex': lambda: inv.ScriptedSession([session])})
    monkeypatch.setattr(defaults, 'default_critic', lambda: object())
    monkeypatch.setattr(defaults, 'investigator_factory', lambda *args: factory)
    monkeypatch.setattr(verification_proposer, 'default_caller', NoModel)
    # LEAD NOTE 2026-12-06: 340653ba moved the function to review_standard; stand-in follows it
    monkeypatch.setattr(review_standard, 'reviewed', lambda *args, **kwargs:
                        calls.append(kwargs) or {'assessment': {'report': 'offline review'}})
    monkeypatch.setattr(patch_checks, 'review_change', lambda *args, **kwargs:
                        deadlines.append(kwargs['deadline']) or {})
    token = loop._STOP_INVESTIGATION.set({})
    try:
        with defaults.client_scope('anthropic:claude_code', str(tmp_path), 'add returns the sum'):
            slot = loop._ensure_investigation(change, 'add returns the sum')
            assert slot['report'].runs_used == 0
            now[0] += 650
            review = loop._final_review(tmp_path, 'add returns the sum', 'HEAD')
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    assert len(calls) == 1 and calls[0]['timeout_s'] == loop.REVIEW_S - 30
    assert deadlines == [now[0] + loop.REVIEW_S]
    assert '## Investigated' in review
    reason = slot['report'].stop_reason
    assert ('session failed' in reason if failure == 'session' else
            'investigation unavailable' in reason if failure == 'workspace' else reason == 'no new probes')


def test_control_final_review_without_stop_has_no_investigator(tmp_path, monkeypatch):
    from g6.harness import verification_proposer
    from g6.mcp import review_standard
    from g6.workforce import patch_checks

    monkeypatch.setattr(inv, 'investigate', lambda *args, **kwargs: pytest.fail('ordinary review investigated'))
    monkeypatch.setattr(verification_proposer, 'default_caller', NoModel)
    calls = []
    # LEAD NOTE 2026-12-06: 340653ba moved the function to review_standard; stand-in follows it
    monkeypatch.setattr(review_standard, 'reviewed', lambda *args, **kwargs:
                        calls.append(kwargs) or {'assessment': {'report': 'offline review'}})
    monkeypatch.setattr(patch_checks, 'review_change', lambda *args, **kwargs: {})
    monkeypatch.setattr(loop.repo_tests, 'change', lambda *args: SimpleNamespace(repo=tmp_path))
    token = loop._STOP_INVESTIGATION.set(None)
    try:
        text = loop._final_review(tmp_path, 'add returns the sum', 'HEAD')
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    assert len(calls) == 1 and 'investigation' not in calls[0]
    assert 'Investigated' not in text
