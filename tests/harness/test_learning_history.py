"""Learning history is visible through the component and erased only by a client dialog."""

import hashlib

from pathlib import Path

from types import SimpleNamespace

from g6.harness import outcome_history as h

from g6.workforce import receipt_store
import pytest


@pytest.fixture(autouse=True)
def _lead_learning_allowed(monkeypatch):
    # LEAD NOTE 2026-12-04 (0.4.0 wave 4, ruling L2): outcome history now holds learning unless a checked session
    # frame allows it, so a plain Python call records nothing. These tests are about what is recorded and reused,
    # not the hold (tests/harness/test_outcome_history_wiring.py covers it): learning is allowed here, and every
    # assertion stays as written.
    from g6.harness import outcome_history
    monkeypatch.setattr(outcome_history, "learning_reason", lambda: "")

def test_repeated_execution_receipt_is_idempotent(monkeypatch):
    from g6.core.ledger import ChainLedger, LedgerError

    entries = []
    class MemoryLedger:
        def __init__(self, path):
            pass
        def entries(self):
            return entries.copy()
        def append(self, kind, ident, body):
            if any(e['id'] == ident for e in entries):
                raise LedgerError('duplicate')
            entries.append({'kind': kind, 'id': ident, 'body': body})
    from contextlib import nullcontext
    monkeypatch.setattr(receipt_store, 'ChainLedger', MemoryLedger)
    monkeypatch.setattr(receipt_store, '_locked', lambda path: nullcontext())
    monkeypatch.setattr(receipt_store, 'store_path', lambda: Path('synthetic'))
    body = {'source_before': 'artifact', 'result': {'verdict': 'failed'}}
    first = receipt_store._record(body)
    assert receipt_store._record(body) == first
    assert len(entries) == 1
    assert ChainLedger is not MemoryLedger


def test_notice_is_once_after_recording_and_resets_after_forget(tmp_path, monkeypatch):
    from g6.core.ledger import ChainLedger, digest
    monkeypatch.setenv('G6_HOME', str(tmp_path))
    root = Path('fixture')
    monkeypatch.setattr(h, 'repository_id', lambda root: 'a' * 64)
    assert h.take_notice(root) == ''
    value = {'schema': 'row'}
    ChainLedger(h.store_path('a' * 64)).append(h.KIND, digest(value), value)
    notice = h.take_notice(root)
    # LEAD NOTE 2026-12-04 (0.4.0 wave 4): the old notice named g6_invoke("learning_history", ...), a component that
    # does not exist in src/g6, so it told the person to call nothing. The notice now names the real switch; an
    # inspect/forget route over MCP is owed as its own change (outcome_history.forget has no surface yet).
    assert 'locally' in notice and 'G6_LEARNING=off' in notice
    assert h.take_notice(root) == ''
    h.forget(root, 'a' * 64)
    ChainLedger(h.store_path('a' * 64)).append(h.KIND, digest(value), value)
    assert h.take_notice(root) == notice


def test_learning_bindings_are_beside_unchanged_receipt(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path))
    # LEAD NOTE 2026-12-02 (ruling LPF2-R): phase facts belong to the immutable body; metadata stays beside it.
    body = {'schema': receipt_store.SCHEMA, 'source_before': 'artifact', 'source_after': 'artifact',
            'tests': {'requested': ['test_a.py::test_a'], 'collected': ['test_a.py::test_a']},
            'test_outcomes': {'test_a.py::test_a': {'setup': 'passed', 'call': 'passed', 'teardown': 'passed'}},
            'result': {'verdict': 'passed', 'completed': True, 'failed_ids': []}}
    binding = {'repository_id': 'a' * 64, 'check_digests': {'test_a.py': hashlib.sha256(b'check').hexdigest()},
               'readings': {'test_a.py::test_a': {'result': 'passed', 'collection': False}}}
    ident = receipt_store._record(body, learning=binding)
    assert receipt_store.lookup(ident, artifact_digest='artifact') == body
    learned = receipt_store.lookup_learning(ident, artifact_digest='artifact')
    assert learned['repository_id'] == binding['repository_id']
    # LEAD NOTE 2026-12-02 (ruling LPF2-R): inspect the stored sidecar too, so it cannot supply phase authority.
    assert learned['test_outcomes'] == body['test_outcomes']
    [sidecar] = receipt_store.ChainLedger(receipt_store.state_path('evidence', 'test_learning_bindings.jsonl')).entries()
    assert sidecar['body'] == {**binding, 'receipt': ident}
    assert 'test_outcomes' not in sidecar['body']
    assert learned['result'] == body['result']


def test_original_receipt_result_shape_stays_pinned(monkeypatch):
    from tests.harness.test_proposed_checks import result

    monkeypatch.setattr(receipt_store, '_executable', lambda python: {'path': python})
    ran = result(['test_edge.py::test_edge'])
    body = receipt_store._body(started_at='start', finished_at='end', before={}, after={},
                               base_commit='base', python='fixture', requested=['test_edge.py::test_edge'], found=ran)
    assert set(body['result']) == {'verdict', 'passed', 'failed', 'not_passed', 'total',
                                  'failed_ids', 'completed', 'degraded'}
    # LEAD NOTE 2026-12-02 (ruling LPF2-R): pin the whole body with exactly additive test_outcomes; result keys above stay pinned.
    assert set(body) == {'schema', 'execution_id', 'started_at', 'finished_at', 'g6_version',
                         'source_before', 'source_after', 'base_commit', 'executable', 'tests', 'test_outcomes',
                         'command', 'isolation', 'ignored_inputs', 'repo_env', 'env_set_by_g6', 'result'}


def test_learning_binding_never_overrides_receipt_outcome_and_ambiguous_bindings_fail_closed(monkeypatch):
    from g6.core.ledger import digest

    # LEAD NOTE 2026-12-02 (ruling LPF2-R): give the failed receipt its in-body call facts before challenging bindings.
    body = {'source_before': 'artifact', 'result': {'verdict': 'failed'},
            'test_outcomes': {'test_a.py::test_a': {'setup': 'passed', 'call': 'failed', 'teardown': 'passed'}}}
    binding = {'receipt': 'owned', 'repository_id': 'a' * 64, 'check_digests': {},
               'result': {'verdict': 'passed'}}
    entries = [{'kind': 'test-learning-binding', 'id': digest(binding), 'body': binding}]
    monkeypatch.setattr(receipt_store, 'lookup', lambda *args, **kwargs: body)
    monkeypatch.setattr(receipt_store, 'ChainLedger', lambda path: SimpleNamespace(entries=lambda: entries))
    learned = receipt_store.lookup_learning('owned', artifact_digest='artifact')
    assert learned['result'] == {'verdict': 'failed'}
    entries.append({'kind': 'test-learning-binding', 'id': 'forged', 'body': binding})
    assert receipt_store.lookup_learning('owned', artifact_digest='artifact') == learned
    other = {**binding, 'repository_id': 'b' * 64}
    entries.append({'kind': 'test-learning-binding', 'id': digest(other), 'body': other})
    assert receipt_store.lookup_learning('owned', artifact_digest='artifact') is None


