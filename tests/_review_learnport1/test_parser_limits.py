"""An accepted proposal that exhausts the AST parser must not break learning."""
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import outcome_history as h, verification_search as vs
from g6.workforce import receipt_store
from tests.harness.test_learning_review4 import memory_stores


@pytest.mark.parametrize('depth', [1, 5000], ids=['control', 'deep'])
def test_record_check_handles_parser_depth(monkeypatch, depth):
    memory_stores(monkeypatch)
    source = 'def test_edge():\n    assert ' + '-' * depth + '1\n'
    [check] = vs.proposed_checks([{'id': 'edge', 'requirement_id': 'R', 'intent': 'preserve',
                                 'file': 'test_edge.py', 'source': source}], {'R'})
    node = vs._node(check, vs.placement(check))
    body = {'schema': receipt_store.SCHEMA, 'repository_id': 'c' * 64,
            'source_before': 'd' * 64, 'source_after': 'd' * 64,
            'check_digests': {node.partition('::')[0]: hashlib.sha256(source.encode()).hexdigest()},
            'tests': {'requested': [node], 'collected': []},
            'readings': {node: {'result': 'error', 'collection': True}},
            # LEAD NOTE 2026-12-02 (ruling LPF2-R, review lpfu3 F2): the receipt owns its phase facts as the producer
            # writes them; this run stopped during collection, so it collected no node and did not complete.
            'test_outcomes': {},
            'result': {'verdict': 'collection_error', 'completed': False}}
    receipt = receipt_store._record(body)
    h.record_check(SimpleNamespace(repo=Path.cwd(), files=['calc.py']), check, node,
                   {'receipt': receipt, 'source_before': 'd' * 64}, None, 'check_error')
    assert not h.read(Path.cwd()).retained
