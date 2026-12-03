"""Learning history is visible through the component and erased only by a client dialog."""

import hashlib

from pathlib import Path

from types import SimpleNamespace

from g6.harness import outcome_history as h

from g6.workforce import receipt_store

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
    assert 'locally' in notice and 'g6_invoke' in notice and 'forget' in notice
    assert h.take_notice(root) == ''
    h.forget(root, 'a' * 64)
    ChainLedger(h.store_path('a' * 64)).append(h.KIND, digest(value), value)
    assert h.take_notice(root) == notice


def test_learning_bindings_are_beside_unchanged_receipt(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path))
    body = {'schema': receipt_store.SCHEMA, 'source_before': 'artifact', 'source_after': 'artifact',
            'result': {'verdict': 'passed'}}
    binding = {'repository_id': 'a' * 64, 'check_digests': {'test_a.py': hashlib.sha256(b'check').hexdigest()},
               'test_outcomes': {'test_a.py::test_a': {'call': 'passed'}}}
    ident = receipt_store._record(body, learning=binding)
    assert receipt_store.lookup(ident, artifact_digest='artifact') == body
    learned = receipt_store.lookup_learning(ident, artifact_digest='artifact')
    assert learned['repository_id'] == binding['repository_id']
    assert learned['test_outcomes'] == binding['test_outcomes']
    assert learned['result'] == body['result']


def test_original_receipt_result_shape_stays_pinned(monkeypatch):
    from tests.harness.test_proposed_checks import result

    monkeypatch.setattr(receipt_store, '_executable', lambda python: {'path': python})
    ran = result(['test_edge.py::test_edge'])
    body = receipt_store._body(started_at='start', finished_at='end', before={}, after={},
                               base_commit='base', python='fixture', requested=['test_edge.py::test_edge'], found=ran)
    assert set(body['result']) == {'verdict', 'passed', 'failed', 'not_passed', 'total',
                                  'failed_ids', 'completed', 'degraded'}
    assert not {'repository_id', 'check_digests', 'test_outcomes'} & body.keys()


def test_learning_binding_never_overrides_receipt_outcome_and_ambiguous_bindings_fail_closed(monkeypatch):
    from g6.core.ledger import digest

    body = {'source_before': 'artifact', 'result': {'verdict': 'failed'}}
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


