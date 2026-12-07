"""Use real report reading and immutable receipts; only storage is in memory."""
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import outcome_history as h, verification_search as vs
from g6.workforce import receipt_store as rs, repo_tests as rt
from tests.harness.test_learning_review4 import memory_stores, REPOSITORY
from tests.harness.test_proposed_checks import result


@pytest.fixture(autouse=True)
def _lead_learning_allowed(monkeypatch):
    # LEAD NOTE 2026-12-04 (0.4.0 wave 4, ruling L2): outcome history now holds learning unless a checked session
    # frame allows it, so a plain Python call records nothing. These tests are about what is recorded and reused,
    # not the hold (tests/harness/test_outcome_history_wiring.py covers it): learning is allowed here, and every
    # assertion stays as written.
    from g6.harness import outcome_history
    monkeypatch.setattr(outcome_history, "learning_reason", lambda: "")

FILE = 'test_pair.py'
SOURCE = 'def test_a():\n    assert True\n\ndef test_b():\n    assert False\n'


@pytest.mark.parametrize('selection', ['leaf', 'file', 'class', 'parameterized'])
@pytest.mark.parametrize('passed', [True, False], ids=['pass', 'failure'])
def test_honest_aggregate_selection_keeps_the_live_reading(monkeypatch, selection, passed):
    memory_stores(monkeypatch)
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    requested, collected = {
        'leaf': (FILE + '::test_b', [FILE + '::test_b']),
        'file': (FILE, [FILE + '::test_a', FILE + '::test_b']),
        'class': (FILE + '::TestPair', [FILE + '::TestPair::test_b']),
        'parameterized': (FILE + '::test_b', [FILE + '::test_b[1]']),
    }[selection]
    raw = result(collected if passed else collected[:-1], [] if passed else collected[-1:],
                 messages={} if passed else {collected[-1]: 'AssertionError: bad b'})
    raw['completed'] = passed
    assert rt.read_report(raw).valid
    live = vs.reading(raw, requested)
    assert live['result'] == ('passed' if passed else 'failed'), live
    body = rs._body(started_at='s', finished_at='f', before={}, after={}, base_commit='b' * 40,
                    python='', requested=[requested], found=raw)
    binding = rt._learning_binding(raw, [requested], repository=REPOSITORY,
                                   check_digests={FILE: hashlib.sha256(SOURCE.encode()).hexdigest()})
    ident = rs._record(body, learning=binding)
    learned = rs.lookup_learning(ident, artifact_digest=body['source_before'])
    assert rs.lookup(ident, artifact_digest=body['source_before']) == body
    assert h._status(learned, requested) == (passed, not passed), learned['readings']
    h.record_stated(SimpleNamespace(repo=Path.cwd(), files=[]), {requested: SOURCE},
                    [{'receipt': ident, 'provenance': 'stated'}], artifact=body['source_before'])
    assert [row['classification'] for row in h.read(Path.cwd()).rows] == [
        'not_refuted' if passed else 'defect_detected']


def test_control_null_degraded_receipt_still_passes_learning(monkeypatch):
    memory_stores(monkeypatch)
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    node = FILE + '::test_a'
    raw = result([node])
    raw.update(completed=True)
    raw.pop('degraded')
    body = rs._body(started_at='s', finished_at='f', before={}, after={}, base_commit='b' * 40,
                    python='', requested=[node], found=raw)
    assert body['result']['degraded'] is None
    assert rs.counts_as_pass(body)
    ident = rs._record(body, learning=rt._learning_binding(
        raw, [node], repository=REPOSITORY, check_digests={FILE: hashlib.sha256(SOURCE.encode()).hexdigest()}))
    assert h._status(rs.lookup_learning(ident, artifact_digest=body['source_before']), node) == (True, False)
