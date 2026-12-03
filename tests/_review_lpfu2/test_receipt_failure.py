"""A failed pytest ID can be an infrastructure phase failure, not a body failure."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import outcome_history as h, verification_search as vs
from g6.workforce import receipt_store as rs, repo_tests as rt
from tests.harness.test_learning_port_followup import FILE, SHA, SOURCE
from tests.harness.test_learning_review4 import memory_stores, REPOSITORY
from tests.harness.test_proposed_checks import result


@pytest.mark.parametrize('selector', [FILE, FILE + '::test_b'], ids=['file', 'leaf'])
@pytest.mark.parametrize('phase', ['call', 'setup', 'teardown'], ids=['control-body', 'setup-error', 'teardown-error'])
def test_failed_id_is_not_alone_a_receipted_body_failure(monkeypatch, selector, phase):
    memory_stores(monkeypatch)
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    leaf = FILE + '::test_b'
    raw = result(failed=[leaf], messages={leaf: 'AssertionError: broken ' + phase})
    raw['completed'] = False
    if phase == 'setup':
        raw['test_outcomes'][leaf] = {'setup': 'failed', 'teardown': 'passed'}
    elif phase == 'teardown':
        raw['test_outcomes'][leaf] = {'setup': 'passed', 'call': 'passed', 'teardown': 'failed'}
        raw.update(passed=1, total=2)
    assert rt.read_report(raw).valid
    assert vs.reading(raw, selector)['result'] == ('failed' if phase == 'call' else 'error')
    original = rs._body(started_at='s', finished_at='f', before={}, after={}, base_commit='b' * 40,
                        python='', requested=[FILE], found=raw)
    binding = rt._learning_binding(raw, [selector], repository=REPOSITORY, check_digests={FILE: SHA})
    binding['readings'][selector] = {'result': 'failed', 'collection': False}
    ident = rs._record(original, learning=binding)
    learned = rs.lookup_learning(ident, artifact_digest=original['source_before'])
    assert rs.lookup(ident, artifact_digest=original['source_before']) == original
    h.record_stated(SimpleNamespace(repo=Path.cwd(), files=[]), {selector: SOURCE},
                    [{'receipt': ident, 'provenance': 'stated'}], artifact=original['source_before'])
    assert h._status(learned, selector) == ((False, True) if phase == 'call' else (False, False)), (
        original['result'], learned['readings'], [r['classification'] for r in h.read(Path.cwd()).rows])
