"""Review reproductions: hash-valid outcome rows still need schema validation."""
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import outcome_history as h
from g6.workforce import receipt_store
from tests.harness.test_learning_review4 import memory_stores


@pytest.fixture(autouse=True)
def _lead_learning_allowed(monkeypatch):
    # LEAD NOTE 2026-12-04 (0.4.0 wave 4, ruling L2): outcome history now holds learning unless a checked session
    # frame allows it, so a plain Python call records nothing. These tests are about what is recorded and reused,
    # not the hold (tests/harness/test_outcome_history_wiring.py covers it): learning is allowed here, and every
    # assertion stays as written.
    from g6.harness import outcome_history
    monkeypatch.setattr(outcome_history, "learning_reason", lambda: "")


SOURCE = 'def test_edge():\n    assert False\n\ndef test_other():\n    assert True\n'
NODE = 'test_edge.py::test_edge'


def stored(monkeypatch, **overrides):
    memory_stores(monkeypatch)
    body = {
        'schema': receipt_store.SCHEMA, 'repository_id': 'c' * 64,
        'source_before': 'd' * 64, 'source_after': 'd' * 64,
        'check_digests': {'test_edge.py': hashlib.sha256(SOURCE.encode()).hexdigest()},
        'tests': {'requested': [NODE], 'collected': [NODE]},
        'readings': {NODE: {'result': 'failed', 'collection': False}},
        # LEAD NOTE 2026-12-02 (ruling LPF2-R): the receipt owns its node's phase facts, as the producer writes them.
        'test_outcomes': {NODE: {'setup': 'passed', 'call': 'failed', 'teardown': 'passed'}},
        'result': {'verdict': 'failed', 'failed_ids': [NODE], 'completed': False},
    }
    receipt = receipt_store._record(body)
    check = {'file': 'test_edge.py', 'source': SOURCE, 'sha256': body['check_digests']['test_edge.py'],
             'test': 'test_edge', 'intent': 'preserve', **overrides}
    row = {'schema': h.SCHEMA, 'repository_id': 'c' * 64, 'receipt': receipt,
           'artifact_digest': 'd' * 64, 'source_after': 'd' * 64,
           'classification': 'defect_detected', 'origin': 'proposed', 'node': NODE,
           'modules': [], 'finding': 'R', 'method': 'review', 'check': check}
    h.ChainLedger(h.store_path('c' * 64)).append(h.KIND, digest(row), row)
    return SimpleNamespace(repo=Path.cwd(), files=[])


def test_control_valid_row_can_be_retained(monkeypatch):
    change = stored(monkeypatch)
    checks, origins, skipped = h.retained_checks(change, 'R')
    assert len(checks) == 1 and origins and not skipped


def test_corrupt_test_selector_is_rejected_without_crashing(monkeypatch):
    change = stored(monkeypatch, test=[])
    checks, origins, skipped = h.retained_checks(change, 'R')
    assert checks == [] and origins == {}
    assert h.read(change.repo).rejected == 1


def test_corrupt_row_cannot_select_an_unexecuted_test(monkeypatch):
    change = stored(monkeypatch, test='test_other')
    checks, origins, skipped = h.retained_checks(change, 'R')
    assert checks == [] and origins == {}, [check.model_dump() for check in checks]
    assert h.read(change.repo).rejected == 1
