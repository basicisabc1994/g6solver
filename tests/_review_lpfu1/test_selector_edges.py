"""Selector boundaries against stored receipts, including Windows spelling differences."""
import pytest

from g6.harness import outcome_history as h
from g6.workforce import receipt_store as rs
from tests.harness.test_learning_review4 import memory_stores, REPOSITORY
from tests.harness.test_proposed_checks import result


@pytest.mark.parametrize('selector,leaf,covered', [
    ('test_x.py', 'test_x.py::test_a', True),
    ('test_x.py', 'test_xy.py::test_a', False),
    ('test_x.py::test_a', 'test_x.py::test_ab', False),
    ('test_x.py::test_a', 'test_x.py::test_a[1]', True),
    ('test_x.py::test_a[1]', 'test_x.py::test_a[2]', False),
    ('test_x.py::test_a[1]', 'test_x.py::test_a[1][2]', False),
    ('test_x.py::test_a[1]', 'test_x.py::test_a[1]', True),
    ('test_x.py::TestA', 'test_x.py::TestA::test_a', True),
    ('test_x.py::TestA', 'test_x.py::TestAB::test_a', False),
    ('test_x.py::TestA', 'test_x.py::TestA::TestNested::test_a', True),
    ('test_x.py::TestA::TestNested', 'test_x.py::TestA::TestNested::test_a[p::q]', True),
    ('test_x.py::TestA::TestNested::test_a[p::q]',
     'test_x.py::TestA::TestNested::test_a[p::q]', True),
    ('test_x.py::', 'test_x.py::test_a', False),
    ('test_x.py::::test_a', 'test_x.py::test_a', False),
    ('', 'test_x.py::test_a', False),
    ('::test_a', 'test_x.py::test_a', False),
    ('test_other.py', 'test_x.py::test_a', False),
    ('tests/test_x.py', 'tests/test_x.py::test_a', True),
    ('tests\\test_x.py', 'tests/test_x.py::test_a', False),
    ('TEST_X.py', 'test_x.py::test_a', False),
    ('test_x.py::TestA', 'test_x.py::testa::test_a', False),
])
def test_scope_boundaries(monkeypatch, selector, leaf, covered):
    memory_stores(monkeypatch)
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    raw = result([leaf])
    raw['completed'] = True
    body = rs._body(started_at='s', finished_at='f', before={}, after={}, base_commit='b' * 40,
                    python='', requested=[selector], found=raw)
    ident = rs._record(body, learning={'repository_id': REPOSITORY,
        'readings': {selector: {'result': 'passed', 'collection': False}}})
    learned = rs.lookup_learning(ident, artifact_digest=body['source_before'])
    assert h._status(learned, selector) == ((True, False) if covered else (False, False))


def test_empty_collection_cannot_admit_a_pass(monkeypatch):
    memory_stores(monkeypatch)
    body = {'schema': rs.SCHEMA, 'source_before': 'a', 'source_after': 'a',
            'tests': {'requested': ['test_x.py'], 'collected': [], 'omitted': []},
            'result': {'verdict': 'passed', 'completed': True, 'degraded': False, 'failed_ids': []}}
    ident = rs._record(body, learning={'repository_id': REPOSITORY,
        'readings': {'test_x.py': {'result': 'passed', 'collection': False}}})
    # LEAD NOTE 2026-12-02 (ruling LPF2-R): a receipt without in-body per-node facts gives no learning view at all
    # (None), which also cannot admit a pass.
    learned = rs.lookup_learning(ident, artifact_digest='a')
    assert learned is None or not learned['readings']
