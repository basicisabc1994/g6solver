"""Review 4: in-memory checks; disk integration is separately sandbox-limited."""
import sys
from types import SimpleNamespace

import pytest

from g6.core.ledger import LedgerError
from g6.distill import ledger, records as r
from tests._review_w3a3.test_w3a3_references import _deep, memory_stores
from tests.distill.test_records import bodies


def test_deep_write_refuses_before_any_persistence_call(monkeypatch):
    values = _deep(sys.getrecursionlimit())
    store = ledger.RecordStore.__new__(ledger.RecordStore)
    store.model = r.ReplayMethodManifest
    store.stores = SimpleNamespace(for_model=memory_stores(values[:-1]))
    store._read = lambda **kwargs: []

    def persisted(*args, **kwargs):
        pytest.fail('refused reference walk reached persistence')

    store.path = SimpleNamespace(parent=SimpleNamespace(mkdir=persisted))
    monkeypatch.setattr(ledger.RecordStore, '_object', persisted)
    monkeypatch.setattr(ledger, 'retain_before_write', persisted)
    monkeypatch.setattr(ledger, 'append_retained', persisted)
    with pytest.raises(LedgerError, match='reference chain is too deep to check'):
        store._put_locked(values[-1])


def test_control_shallow_reference_chain_is_accepted():
    values = _deep(20)
    memory_stores(values[:-1])(r.ReplayMethodManifest)._references(values[-1])


def test_version_rule_refuses_a_nonincrease_before_persistence(monkeypatch):
    values = [model(**body) for model, body in bodies()[:5]]
    previous = values[-1]
    same = r.LibraryEntry(**(previous.model_dump(mode='json', exclude={'entry_id'})
                             | {'reason': 'same version in review four'}))
    store = ledger.RecordStore.__new__(ledger.RecordStore)
    store.model = r.LibraryEntry
    store.stores = SimpleNamespace(for_model=memory_stores(values))
    store._read = lambda **kwargs: values[-1:]

    def persisted(*args, **kwargs):
        pytest.fail('non-increasing version reached persistence')

    store.path = SimpleNamespace(parent=SimpleNamespace(mkdir=persisted))
    monkeypatch.setattr(ledger.RecordStore, '_object', persisted)
    monkeypatch.setattr(ledger, 'retain_before_write', persisted)
    monkeypatch.setattr(ledger, 'append_retained', persisted)
    with pytest.raises(LedgerError, match='version must increase'):
        store._put_locked(same)
