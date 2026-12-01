# SPDX-License-Identifier: Apache-2.0
"""Review 3 of W3a at 0645a164: the memoised reference walk in RecordStore._references.

Every test sets G6_HOME to a folder under tmp_path. The deep-chain test uses an in-memory store (no disk) and is
run under the review's 512 MB job-object bound.
"""
import sys
from types import SimpleNamespace

import pytest

from g6.core.ledger import LedgerCorrupt, LedgerError, digest
from g6.distill import records as r
from g6.distill.ledger import RecordStore, Stores
from tests.distill.test_records import bodies
from tests.distill.test_replay_only import replay

A, B = digest('scope a'), digest('scope b')


def manifest(index, parents=(), scope=A):
    return r.ReplayMethodManifest(schema='replay_method_v1', scope_id=scope,
                                  outcome_row_digests=[digest(f'outcome {index}')], check_sha256=digest('check'),
                                  judge_descriptor_digest=digest('judge'), symbol_key_digests=[],
                                  consistency_receipt_digests=[], parent_manifest_digests=list(parents),
                                  created_at=f'2026-11-{index % 28 + 1:02d}T{index}')


def store_unchecked(monkeypatch, values):
    with monkeypatch.context() as patch:
        patch.setattr(RecordStore, '_references', lambda *a, **k: None)
        for value in values:
            Stores().for_model(type(value)).put(value)


def replay_candidate(concept, body, lineage=()):
    return r.VerifierCandidate(**(bodies()[3][1] | {'concept_id': concept.content_id, 'form': 'replay_only',
                                                    'body': body, 'lineage': list(lineage)}))


def replay_entry(candidate, concept):
    body = bodies()[4][1] | dict(candidate_id=candidate.content_id, concept_id=concept.content_id,
                                 purpose='replay_selection', status='proposed', authority='A0')
    body.pop('evidence')
    body.pop('certificate_sha256')
    return r.LibraryEntry(**body)


def lineage_case(parent_scope):
    """C2 (body Q, scope B) and its entry E2 are valid. C1 has lineage [E2] and body P, whose parent is Q.

    The walk of C1 checks E2 -> C2 -> Q first (memoising Q), then reaches Q again as P's parent.
    """
    _, concept, _, _ = replay()
    q = manifest(0, scope=B)
    c2 = replay_candidate(concept, q.content_id)
    e2 = replay_entry(c2, concept)
    p = manifest(1, [q.content_id], scope=parent_scope)
    c1 = replay_candidate(concept, p.content_id, lineage=[e2.content_id])
    return [r.FailureRecord(**bodies()[0][1]), concept, c2.contract, q, c2, e2, p], c1


def test_sound_a_memoised_parent_still_gets_its_referrer_scope_check(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    stored, c1 = lineage_case(parent_scope=A)       # P (scope A) names Q (scope B): forged, written unchecked
    store_unchecked(monkeypatch, stored)
    with pytest.raises(LedgerError, match='scope disagrees'):
        Stores().for_model(r.VerifierCandidate).put(c1)
    with pytest.raises(LedgerCorrupt, match='scope disagrees'):
        Stores().for_model(r.ReplayMethodManifest).list()


def test_sound_control_the_same_lineage_with_a_same_scope_parent_is_accepted(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    stored, c1 = lineage_case(parent_scope=B)
    for value in stored:                              # written through the real checks
        Stores().for_model(type(value)).put(value)
    Stores().for_model(r.VerifierCandidate).put(c1)
    assert c1 in Stores().for_model(r.VerifierCandidate).list()


def test_sound_an_unvalidated_library_row_cannot_be_passed_by_a_new_entry_write(tmp_path, monkeypatch):
    """The version check now reads LibraryEntry rows through the walk's unvalidated cache; `_put_locked`'s own
    validated read must still refuse a store holding a row with a broken reference."""
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    rows = dict((model, model(**body)) for model, body in bodies())
    for model in (r.FailureRecord, r.Concept, r.MethodContract, r.VerifierCandidate):
        Stores().for_model(model).put(rows[model])
    _, concept, candidate, broken = replay()            # its candidate and manifest are never stored
    store_unchecked(monkeypatch, [broken])
    with pytest.raises(LedgerCorrupt, match='missing VerifierCandidate'):
        Stores().for_model(r.LibraryEntry).put(rows[r.LibraryEntry])
    assert len(Stores().for_model(r.LibraryEntry).chain.entries()) == 1


def test_sound_reads_per_top_level_walk_on_disk(tmp_path, monkeypatch):
    """One get of a store of N manifests in a diamond: one store read per row walk (N + 1 in all)."""
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    values = [manifest(0), manifest(1)]
    values[1] = manifest(1, [values[0].content_id])
    for index in range(2, 24):
        values.append(manifest(index, [values[-1].content_id, values[-2].content_id]))
    store_unchecked(monkeypatch, values)
    reads = []
    real = RecordStore._read
    monkeypatch.setattr(RecordStore, '_read', lambda self, *a, **k: reads.append(self.kind) or real(self, *a, **k))
    assert Stores().for_model(r.ReplayMethodManifest).get(values[-1].content_id) == values[-1]
    assert len(reads) <= len(values) + 1, len(reads)


# ---------------------------------------------------------------------------------------------------------------
# Deep chains: the walk recurses two frames per ancestor. A linear chain of replay manifests deeper than the
# interpreter's recursion limit raises RecursionError (not LedgerError / LedgerCorrupt) on every read and write.
# Same recursion at 182e6f1a; the memo does not change depth.

def memory_stores(rows):
    class Store:
        def __init__(self, model):
            self.model = model

        def _read(self, **kwargs):
            return [row for row in rows if isinstance(row, self.model)]

        _references = RecordStore._references

        @property
        def stores(self):
            return SimpleNamespace(for_model=Store)

    return Store


def _deep(count):
    values = [manifest(0)]
    for index in range(1, count):
        values.append(manifest(index, [values[-1].content_id]))
    return values


def test_limit_a_deep_replay_chain_is_refused_as_a_ledger_error_not_a_recursion_error():
    values = _deep(sys.getrecursionlimit())
    store = memory_stores(values[:-1])(r.ReplayMethodManifest)
    try:
        store._references(values[-1])
        outcome = 'accepted'
    except LedgerError as error:
        outcome = f'LedgerError: {error}'
    except RecursionError:
        outcome = 'RecursionError'
    print(f'chain of {len(values)} (recursion limit {sys.getrecursionlimit()}):', outcome)
    assert outcome != 'RecursionError'


def test_probe_the_depth_at_which_the_walk_first_raises_recursion_error():
    """Observation only."""
    low, high = 2, sys.getrecursionlimit()
    values = _deep(high)
    while high - low > 1:
        middle = (low + high) // 2
        try:
            memory_stores(values[:middle - 1])(r.ReplayMethodManifest)._references(values[middle - 1])
            low = middle
        # LEAD NOTE 2026-12-01 (ruling N10): a too-deep chain now raises LedgerError, not RecursionError.
        except (RecursionError, LedgerError):
            high = middle
    print('first chain length that raises RecursionError or LedgerError:', high, 'stack depth here:',
          len(__import__('inspect').stack(0)))


def test_limit_control_a_chain_of_two_hundred_is_accepted():
    values = _deep(200)
    memory_stores(values[:-1])(r.ReplayMethodManifest)._references(values[-1])


# Review 4 of W3a, ruling R4-3: adopted from review 4. A write whose reference chain is too deep is refused with the
# LedgerError before any persistence call (kills the mutant that returns success after the recursion failure).
def test_deep_write_refuses_before_any_persistence_call(monkeypatch):
    from g6.distill import ledger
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


# ---------------------------------------------------------------------------------------------------------------
# Pin (T3): the write-side version rule now reads LibraryEntry rows through the walk's cache. No builder or review
# test refuses a non-increasing version on write; with the check dropped the row is appended and the whole
# library then reads as LedgerCorrupt.

def test_pin_a_library_version_that_does_not_increase_is_refused_on_write(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    rows = dict((model, model(**body)) for model, body in bodies())
    for model in (r.FailureRecord, r.Concept, r.MethodContract, r.VerifierCandidate, r.LibraryEntry):
        Stores().for_model(model).put(rows[model])
    same = r.LibraryEntry(**(rows[r.LibraryEntry].model_dump(mode='json', exclude={'entry_id'})
                             | {'reason': 'same version again'}))
    with pytest.raises(LedgerError, match='version must increase'):
        Stores().for_model(r.LibraryEntry).put(same)
    assert Stores().for_model(r.LibraryEntry).list() == [rows[r.LibraryEntry]]
