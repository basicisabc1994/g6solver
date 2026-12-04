"""Learning ledger resource limits refuse records without escaping as resource errors."""
import json
from contextlib import nullcontext
from pathlib import Path

import pytest

from g6.core.ledger import ChainLedger, LedgerError
from g6.harness import outcome_history
from g6.workforce import receipt_store


@pytest.fixture(autouse=True)
def _lead_learning_allowed(monkeypatch):
    # LEAD NOTE 2026-12-04 (0.4.0 wave 4, ruling L2): outcome history now holds learning unless a checked session
    # frame allows it, so a plain Python call records nothing. These tests are about what is recorded and reused,
    # not the hold (tests/harness/test_outcome_history_wiring.py covers it): learning is allowed here, and every
    # assertion stays as written.
    from g6.harness import outcome_history
    monkeypatch.setattr(outcome_history, "learning_reason", lambda: "")


@pytest.mark.parametrize('failure', ['deep', 'memory'])
@pytest.mark.parametrize('operation', ['open', 'entries', 'append'])
@pytest.mark.parametrize('store', ['receipt', 'outcome'])
def test_learning_writers_refuse_decoder_limits(monkeypatch, failure, operation, store):
    def fail():
        if failure == 'memory':
            raise MemoryError
        json.loads('[' * 10000 + '0' + ']' * 10000)

    class Ledger:
        def __init__(self, path):
            if operation == 'open':
                fail()

        def entries(self):
            if operation == 'entries':
                fail()
            return []

        def append(self, *args):
            fail()

    monkeypatch.setattr(receipt_store, '_locked', lambda path: nullcontext())
    module = receipt_store if store == 'receipt' else outcome_history
    monkeypatch.setattr(module, 'store_path', lambda *args: Path('unused'))
    monkeypatch.setattr(module, 'ChainLedger', Ledger)
    if store == 'receipt':
        # Only the new sidecar fails; the existing receipt ledger is an in-memory stand-in.
        monkeypatch.setattr(receipt_store, 'store_path', lambda: None)
        monkeypatch.setattr(receipt_store, 'ChainLedger', lambda path: Ledger(path) if path else
                            ChainLedger())
        def call():
            return receipt_store._record({}, learning={'repository_id': 'a' * 64})
    else:
        monkeypatch.setattr(outcome_history, 'repository_id', lambda root: 'a' * 64)
        monkeypatch.setattr(outcome_history, '_admitted', lambda *args: True)
        def call():
            return outcome_history._record(Path('unused'), {})
    with pytest.raises(LedgerError, match='^a stored JSON record exceeds decoder limits$'):
        call()


@pytest.mark.parametrize('failure', [RecursionError, MemoryError])
@pytest.mark.parametrize('store', ['receipt', 'outcome'])
def test_learning_readers_admit_nothing_on_decoder_limits(monkeypatch, failure, store):
    def open_ledger(path):
        raise failure

    module = receipt_store if store == 'receipt' else outcome_history
    monkeypatch.setattr(module, 'ChainLedger', open_ledger)
    if store == 'receipt':
        monkeypatch.setattr(receipt_store, 'lookup', lambda *args, **kwargs: {'source_before': 'artifact'})
        assert receipt_store.lookup_learning('receipt', artifact_digest='artifact') is None
    else:
        monkeypatch.setattr(outcome_history, 'repository_id', lambda root: 'a' * 64)
        found = outcome_history.read(Path('unused'))
        assert found.rows == () and found.rejected == 1 and found.unavailable
