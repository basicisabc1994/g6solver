# SPDX-License-Identifier: Apache-2.0
"""Review 2 of W3a at 182e6f1a: RecordStore._references for replay records.

Every test sets G6_HOME to a folder under tmp_path. Inputs are small (at most 18 manifests); the read counter
aborts a walk after CAP reads so no test can run away.
"""
import pytest

from g6.core.ledger import LedgerCorrupt, LedgerError, digest
from g6.distill import records as r
from g6.distill.ledger import RecordStore, Stores
from tests.distill.test_records import bodies
from tests.distill.test_replay_only import replay

CAP = 2000


class Runaway(Exception):
    pass


def manifest(index, parents=(), scope=None):
    return r.ReplayMethodManifest(schema='replay_method_v1', scope_id=scope or digest('review two scope'),
                                  outcome_row_digests=[digest(f'outcome {index}')], check_sha256=digest('check'),
                                  judge_descriptor_digest=digest('judge'), symbol_key_digests=[],
                                  consistency_receipt_digests=[], parent_manifest_digests=list(parents),
                                  created_at=f'2026-11-{index + 1:02d}')


def store_unchecked(monkeypatch, values):
    """Write a test home without the reference walk (as the builder's own forged-row test does)."""
    with monkeypatch.context() as patch:
        patch.setattr(RecordStore, '_references', lambda *a, **k: None)
        for value in values:
            Stores().for_model(type(value)).put(value)


def counted_reads(monkeypatch):
    reads = []
    real = RecordStore._read

    def read(self, *args, **kwargs):
        reads.append(self.kind)
        if len(reads) > CAP:
            raise Runaway(len(reads))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(RecordStore, '_read', read)
    return reads


# ---------------------------------------------------------------------------------------------------------------
# N2. The new manifest-parent walk (on read and on write) re-reads the whole store for every ancestor on every
# path, with no memory of what it already checked. Manifests that share ancestors (consolidation keeps every
# parent) cost a number of store reads that grows exponentially with depth; reading 18 such manifests needs
# more than CAP reads.

def _diamond_chain(count):
    values = [manifest(0)]
    values.append(manifest(1, [values[0].content_id]))
    for index in range(2, count):
        values.append(manifest(index, [values[-1].content_id, values[-2].content_id]))
    return values


def test_n2_reading_manifests_that_share_parents_stays_polynomial(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    count = 18
    values = _diamond_chain(count)
    store_unchecked(monkeypatch, values)
    reads = counted_reads(monkeypatch)
    try:
        Stores().for_model(r.ReplayMethodManifest).get(values[-1].content_id)
        outcome = 'finished'
    except Runaway:
        outcome = 'aborted'
    print(f'{count} manifests: {len(reads)} store reads ({outcome}); bound {count * count}')
    assert outcome == 'finished' and len(reads) <= count * count, (outcome, len(reads))


def test_n2_writing_one_manifest_on_shared_parents_stays_polynomial(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    count = 18
    values = _diamond_chain(count)
    store_unchecked(monkeypatch, values[:-1])
    reads = counted_reads(monkeypatch)
    try:
        Stores().for_model(r.ReplayMethodManifest).put(values[-1])
        outcome = 'finished'
    except Runaway:
        outcome = 'aborted'
    print(f'put of manifest {count}: {len(reads)} store reads ({outcome})')
    assert outcome == 'finished' and len(reads) <= count * count, (outcome, len(reads))


def test_n2_probe_growth_by_depth(tmp_path, monkeypatch):
    """Observation only: store reads for one get, by number of diamond-chained manifests."""
    found = {}
    for count in (4, 6, 8, 10, 12):
        monkeypatch.setenv('G6_HOME', str(tmp_path / f'home{count}'))
        values = _diamond_chain(count)
        store_unchecked(monkeypatch, values)
        with monkeypatch.context() as patch:
            reads = counted_reads(patch)
            Stores().for_model(r.ReplayMethodManifest).get(values[-1].content_id)
            found[count] = len(reads)
    print('store reads by depth:', found)
    assert found[12] > found[10] > found[8]


def test_n2_control_a_linear_chain_reads_within_the_same_bound(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    count = 18
    values = [manifest(0)]
    for index in range(1, count):
        values.append(manifest(index, [values[-1].content_id]))
    store_unchecked(monkeypatch, values)
    reads = counted_reads(monkeypatch)
    assert Stores().for_model(r.ReplayMethodManifest).get(values[-1].content_id) == values[-1]
    print(f'linear chain of {count}: {len(reads)} store reads')
    assert len(reads) <= count * count


# ---------------------------------------------------------------------------------------------------------------
# N3. A manifest may name as parent a stored manifest of another custodian scope. The store checks that the parent
# exists, not that it belongs to the same scope (W3: replay closures authenticate only within the custodian's
# explicit scope; scope ids are per custodian).

def test_n3_a_parent_manifest_of_another_scope_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    foreign = manifest(0, scope=digest('another custodian'))
    store = Stores().for_model(r.ReplayMethodManifest)
    store.put(foreign)
    child = manifest(1, [foreign.content_id])
    with pytest.raises(LedgerError):
        store.put(child)


def test_n3_control_a_parent_of_the_same_scope_is_accepted_and_an_absent_one_refused(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    store = Stores().for_model(r.ReplayMethodManifest)
    parent = manifest(0)
    with pytest.raises(LedgerError, match='missing ReplayMethodManifest'):
        store.put(manifest(1, [parent.content_id]))
    store.put(parent)
    store.put(manifest(1, [parent.content_id]))
    assert len(store.list()) == 2


# ---------------------------------------------------------------------------------------------------------------
# Sound checks (expected to pass).

def test_sound_base_shaped_rows_still_read_after_the_new_checks(tmp_path, monkeypatch):
    """A verifier entry whose candidate is a base form still writes and reads through the new branch."""
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    rows = dict((model, model(**body)) for model, body in bodies())
    for model in (r.FailureRecord, r.Concept, r.MethodContract, r.VerifierCandidate, r.LibraryEntry):
        Stores().for_model(model).put(rows[model])
    assert Stores().for_model(r.LibraryEntry).list() == [rows[r.LibraryEntry]]


def test_sound_a_replay_entry_on_a_forged_missing_manifest_reads_as_corrupt(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    manifest_row, concept, candidate, entry = replay()
    store_unchecked(monkeypatch, [r.FailureRecord(**bodies()[0][1]), concept, candidate.contract, candidate, entry])
    with pytest.raises(LedgerCorrupt, match='missing ReplayMethodManifest'):
        Stores().for_model(r.VerifierCandidate).list()
    with pytest.raises(LedgerCorrupt):
        Stores().for_model(r.LibraryEntry).list()


def test_sound_a_replay_selection_entry_on_a_verifier_candidate_is_refused_on_write(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    _, _, _, entry = replay()
    rows = dict((model, model(**body)) for model, body in bodies())
    for model in (r.FailureRecord, r.Concept, r.MethodContract, r.VerifierCandidate):
        Stores().for_model(model).put(rows[model])
    forged = r.LibraryEntry(**(entry.model_dump(mode='json', exclude={'entry_id'}) | dict(
        candidate_id=rows[r.VerifierCandidate].content_id, concept_id=rows[r.Concept].content_id)))
    with pytest.raises(LedgerError, match='purpose and candidate form'):
        Stores().for_model(r.LibraryEntry).put(forged)
    assert Stores().for_model(r.LibraryEntry).list() == []
