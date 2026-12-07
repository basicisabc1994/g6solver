# SPDX-License-Identifier: Apache-2.0
"""Repair 1: stored replay references and second-layer authority refusals."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from g6.core.ledger import LedgerCorrupt, LedgerError, digest
from g6.distill import acceptance_gate as gate, records as r
from g6.distill.ledger import Stores
from tests.distill.test_records import bodies
from tests.distill.test_replay_only import replay


def test_manifest_parent_must_be_stored(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    parent, _, _, _ = replay()
    child = r.ReplayMethodManifest(**(parent.model_dump(mode='json') | {'parent_manifest_digests': [parent.content_id]}))
    store = Stores().for_model(r.ReplayMethodManifest)
    with pytest.raises(LedgerError, match='missing ReplayMethodManifest reference'):
        store.put(child)
    store.put(parent)
    store.put(child)
    assert store.get(child.content_id) == child


@pytest.mark.parametrize('reading', [False, True])
@pytest.mark.parametrize('kind', ['candidate', 'parent', 'purpose'])
def test_reference_checks_apply_on_read_and_write(monkeypatch, reading, kind):
    """Call the reference validator with in-memory typed stores in both modes."""
    from g6.distill.ledger import RecordStore
    manifest, concept, candidate, entry = replay()
    failure = r.FailureRecord(**bodies()[0][1])
    if kind == 'candidate':
        record = candidate
        rows = [failure, concept, candidate.contract]
    elif kind == 'parent':
        record = r.ReplayMethodManifest(**(manifest.model_dump(mode='json') |
                                          {'parent_manifest_digests': [digest('absent parent')]}))
        rows = []
    else:
        record = r.LibraryEntry(**(bodies()[4][1] | dict(candidate_id=candidate.content_id,
                                                       concept_id=concept.content_id)))
        rows = [failure, concept, manifest, candidate, candidate.contract]

    class Store:
        def __init__(self, model):
            self.model = model

        def _read(self, **kwargs):
            return [row for row in rows if isinstance(row, self.model)]

        _references = RecordStore._references

        @property
        def stores(self):
            return SimpleNamespace(for_model=Store)

    with pytest.raises(LedgerError, match='missing ReplayMethodManifest|purpose and candidate form'):
        Store(type(record))._references(record, writing=not reading)


def test_forged_purpose_row_reads_as_corrupt(tmp_path, monkeypatch):
    """Bypass references only to create a forged test home, then use the real reader."""
    from g6.distill.ledger import RecordStore
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    manifest, concept, candidate, _ = replay()
    for record in (r.FailureRecord(**bodies()[0][1]), concept, candidate.contract, manifest, candidate):
        Stores().for_model(type(record)).put(record)
    entry = r.LibraryEntry(**(bodies()[4][1] | dict(candidate_id=candidate.content_id, concept_id=concept.content_id)))
    with monkeypatch.context() as patch:
        patch.setattr(RecordStore, '_references', lambda *a, **k: None)
        Stores().for_model(r.LibraryEntry).put(entry)
    with pytest.raises(LedgerCorrupt, match='purpose and candidate form'):
        Stores().for_model(r.LibraryEntry).list()


def test_candidate_refuses_replay_entry_before_store_lookup(monkeypatch):
    _, _, _, entry = replay()
    monkeypatch.setattr(gate, 'Stores', lambda: pytest.fail('replay reached store lookup'))
    with pytest.raises(ValueError, match='replay'):
        gate._candidate(entry)


def test_candidate_refuses_stored_replay_form(monkeypatch):
    _, _, candidate, _ = replay()
    entry = r.LibraryEntry(**bodies()[4][1])
    monkeypatch.setattr(gate, 'Stores', lambda: SimpleNamespace(
        for_model=lambda cls: SimpleNamespace(get=lambda ident: candidate)))
    with pytest.raises(ValueError, match='replay'):
        gate._candidate(entry)


@pytest.mark.parametrize('operation', ['_run', '_guard_dependencies', '_method_identity'])
def test_second_layer_replay_refusals(operation, monkeypatch):
    _, _, candidate, _ = replay()
    if operation == '_run':
        monkeypatch.setattr(gate, 'run_memo', lambda: SimpleNamespace(snapshot=lambda: []))
        monkeypatch.setattr(gate, '_guard_dependencies', lambda *a: pytest.fail('replay reached dependency walk'))
    elif operation == '_guard_dependencies':
        monkeypatch.setattr(gate, 'run_memo', lambda: pytest.fail('replay reached run memo'))
    elif operation == '_method_identity':
        monkeypatch.setattr(gate, '_execution_contract', lambda *a: pytest.fail('replay reached executable identity'))
    args = {'_run': (candidate, SimpleNamespace(before_tests='', after_tests=''), []),
            '_guard_dependencies': (candidate, []), '_method_identity': (candidate,)}
    with pytest.raises(ValueError, match='replay'):
        getattr(gate, operation)(*args[operation])


def test_rule_derived_json_omits_absent_proposer():
    _, concept, _, _ = replay()
    assert 'proposer' not in concept.model_dump(mode='json')
    assert 'proposer' not in concept.model_dump_json()


@pytest.mark.parametrize('synthesis', [dict(kind='composition', exchange_sha256=None),
                                     dict(kind='template', exchange_sha256=digest('exchange'))])
def test_replay_candidate_refuses_synthesis_or_exchange(synthesis):
    _, _, candidate, _ = replay()
    body = candidate.model_dump(mode='json', exclude={'candidate_id'}) | {'synthesised_by': synthesis}
    with pytest.raises(ValidationError):
        r.VerifierCandidate(**body)


def test_review_second_layer_skips_a_verifier_entry_with_replay_candidate(monkeypatch):
    from g6.harness import library_review_gate as review
    _, _, candidate, _ = replay()
    entry = r.LibraryEntry(**bodies()[4][1])
    monkeypatch.setattr(review, 'status_snapshot', lambda: [entry])
    monkeypatch.setattr(review, 'require_current', lambda snapshot: snapshot)
    monkeypatch.setattr(review, 'failure_writer', lambda **kwargs: nullcontext())
    monkeypatch.setattr(review, 'Stores', lambda: SimpleNamespace(
        for_model=lambda cls: SimpleNamespace(get=lambda ident: candidate)))
    monkeypatch.setattr(review, 'record_fire', lambda *a: pytest.fail('replay fired'))
    monkeypatch.setattr(gate, '_run', lambda *a: pytest.fail('replay reached method dispatch'))
    findings = []
    assert review._check({'test_a.py': 'assert 1'}, {'test_a.py': ''}, findings=findings) == []
    assert findings == []


def test_manifest_requires_an_outcome_digest():
    manifest, _, _, _ = replay()
    with pytest.raises(ValidationError):
        r.ReplayMethodManifest(**(manifest.model_dump(mode='json') | {'outcome_row_digests': []}))


def test_replay_json_omits_absent_evidence_and_certificate():
    _, _, _, entry = replay()
    assert 'evidence' not in entry.model_dump(mode='json')
    assert 'certificate_sha256' not in entry.model_dump(mode='json')


@pytest.mark.parametrize('status,authority', [('proposed', 'A1'), ('held', 'A0'), ('withdrawn', 'A0')])
def test_replay_entry_is_only_proposed_a0(status, authority):
    _, _, _, entry = replay()
    with pytest.raises(ValidationError):
        r.LibraryEntry(**(entry.model_dump(mode='json', exclude={'entry_id'}) |
                          {'status': status, 'authority': authority}))


def test_verifier_entry_cannot_be_proposed():
    with pytest.raises(ValidationError):
        r.LibraryEntry(**(bodies()[4][1] | {'status': 'proposed', 'authority': 'A0'}))
