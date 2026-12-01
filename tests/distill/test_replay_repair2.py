# SPDX-License-Identifier: Apache-2.0
"""Repair 2: per-walk reference memoization and replay parent scopes."""
from collections import Counter
from types import SimpleNamespace

import pytest

from g6.core.ledger import LedgerError, digest
from g6.distill import records as r
from g6.distill.ledger import RecordStore
from tests.distill.test_records import bodies


def manifest(index, parents=(), scope='local'):
    return r.ReplayMethodManifest(
        schema='replay_method_v1', scope_id=digest(scope), outcome_row_digests=[digest(index)],
        check_sha256=digest('check'), judge_descriptor_digest=digest('judge'), symbol_key_digests=[],
        consistency_receipt_digests=[], parent_manifest_digests=list(parents), created_at=str(index))


def memory_stores(rows, reads):
    class Store:
        def __init__(self, model):
            self.model = model

        def _read(self, **kwargs):
            reads[self.model] += 1
            assert sum(reads.values()) < 500, 'reference walk ran away'
            return [row for row in rows if isinstance(row, self.model)]

        _references = RecordStore._references

        @property
        def stores(self):
            return SimpleNamespace(for_model=Store)

    return Store


@pytest.mark.parametrize('kind', ['manifest', 'library'])
def test_shared_parents_read_each_store_once_per_reference_walk(kind, monkeypatch):
    rows = [model(**body) for model, body in bodies()]
    values = []
    for index in range(8):
        parents = [row.content_id for row in values[-2:]]
        value = (manifest(index, parents) if kind == 'manifest' else
                 r.LibraryEntry(**(bodies()[4][1] | {'version': index + 1, 'parents': parents})))
        values.append(value)
    rows.extend(values[:-1])
    model, field = ((r.ReplayMethodManifest, 'parent_manifest_digests') if kind == 'manifest' else
                    (r.LibraryEntry, 'parents'))
    visits = Counter()
    original = model.__getattribute__

    def attribute(row, name):
        if name == field:
            visits[id(row)] += 1
        return original(row, name)

    monkeypatch.setattr(model, '__getattribute__', attribute)
    reads = Counter()
    store = memory_stores(rows, reads)(type(values[-1]))
    store._references(values[-1])
    assert reads and all(count == 1 for count in reads.values()), reads
    assert len(visits) == len(values) and all(count == 1 for count in visits.values()), visits


@pytest.mark.parametrize('writing', [False, True])
def test_parent_scope_is_checked_on_read_and_write(writing):
    foreign = manifest(0, scope='foreign')
    child = manifest(1, [foreign.content_id])
    store = memory_stores([foreign], Counter())(r.ReplayMethodManifest)
    with pytest.raises(LedgerError, match='scope'):
        store._references(child, writing=writing)


def test_reference_memo_does_not_outlive_one_top_level_call():
    parent = manifest(0)
    child = manifest(1, [parent.content_id])
    rows, reads = [parent], Counter()
    store = memory_stores(rows, reads)(r.ReplayMethodManifest)
    store._references(child)
    rows.clear()
    with pytest.raises(LedgerError, match='missing ReplayMethodManifest'):
        store._references(child)
