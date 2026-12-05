"""A learning-only binding must not contradict the receipt's own collected/failed nodes."""
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import outcome_history as h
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
A, B = FILE + '::test_a', FILE + '::test_b'
SOURCE = 'def test_a():\n    assert False\n\ndef test_b():\n    assert True\n'


def learn(monkeypatch, *, corrupt=False, passed_run=False):
    memory_stores(monkeypatch)
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    # A valid runner report: in the failed run A fails and B passes; in the passed run only A was collected.
    raw = (result([A]) if passed_run else result([B], [A], messages={A: 'AssertionError: bad a'}))
    raw['completed'] = passed_run
    assert rt.read_report(raw).valid
    body = rs._body(started_at='start', finished_at='finish', before={}, after={}, base_commit='b' * 40,
                    python='', requested=[FILE], found=raw)
    binding = rt._learning_binding(raw, [FILE], repository=REPOSITORY,
                                  check_digests={FILE: hashlib.sha256(SOURCE.encode()).hexdigest()})
    if corrupt:
        binding['readings'][B] = {'result': 'passed' if passed_run else 'failed', 'collection': False}
    ident = rs._record(body)  # Ordinary immutable receipt; only the separate learning row is malformed.
    binding = {'receipt': ident, **binding}
    rs.ChainLedger(rs.state_path('evidence', 'test_learning_bindings.jsonl')).append(
        'test-learning-binding', digest(binding), binding)
    assert rs.lookup(ident, artifact_digest=body['source_before']) == body
    h.record_stated(SimpleNamespace(repo=Path.cwd(), files=[]), {B: SOURCE},
                    [{'receipt': ident, 'provenance': 'stated'}], artifact=body['source_before'])
    return h.read(Path.cwd()), body


def test_control_honest_binding_does_not_claim_the_wrong_node_failed(monkeypatch):
    found, _ = learn(monkeypatch)
    assert not found.retained and [r['classification'] for r in found.rows] == ['check_error']


@pytest.mark.parametrize('passed_run', [False, True], ids=['invent-failure', 'invent-uncollected-pass'])
def test_sidecar_cannot_invent_a_node_outcome_the_receipt_contradicts(monkeypatch, passed_run):
    found, body = learn(monkeypatch, corrupt=True, passed_run=passed_run)
    assert B not in body['result']['failed_ids']
    if passed_run:
        assert B not in body['tests']['collected']
    assert all(r['classification'] == 'check_error' for r in found.rows), [r['classification'] for r in found.rows]
