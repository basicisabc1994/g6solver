# SPDX-License-Identifier: Apache-2.0
"""Replay metadata never becomes an executable verifier."""
import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from g6.core.ledger import digest
from g6.distill import acceptance_gate as gate, records as r
from g6.distill.ledger import Stores
from g6.distill.library import Library
from tests.distill.test_records import bodies

D = digest('replay fixture')
HISTORICAL = {
    'FailureRecord': 'db4a06e49f96c3cb4dbf2801fff663ee99ec6130a0d6dbbc566b665f60aea378',
    'Concept': '4ac055a9cde178d9dc2822116f95c57f0ca6628dc0ff8fdc5da2ba341e5aa49b',
    'MethodContract': '926e2ccba290d5fd6f95804be5ab88700f600c49a72db31c786b6e1dabbed949',
    'VerifierCandidate': '039de3587a3084dc8db11bb64ad750fa3ff6aa67c9fcc05627a4c235956273b0',
    'LibraryEntry': 'cbcd79f9cef8b249b5f317319f4f47eef2dd58657e34ed1828db714a3ed81888',
}


def replay():
    manifest = r.ReplayMethodManifest(schema='replay_method_v1', scope_id=D, outcome_row_digests=[D],
        check_sha256=D, judge_descriptor_digest=D, symbol_key_digests=[D],
        consistency_receipt_digests=[D], parent_manifest_digests=[], created_at='2026-11-30')
    concept = r.Concept(**(bodies()[1][1] | {'origin': 'rule_derived', 'proposer': None, 'derivation_digest': D}))
    candidate = r.VerifierCandidate(**(bodies()[3][1] | {
        'concept_id': concept.content_id, 'form': 'replay_only', 'body': manifest.content_id}))
    body = bodies()[4][1] | dict(candidate_id=candidate.content_id, concept_id=concept.content_id,
        purpose='replay_selection', status='proposed', authority='A0')
    body.pop('evidence')
    body.pop('certificate_sha256')
    return manifest, concept, candidate, r.LibraryEntry(**body)


def test_replay_selection_roundtrips_without_verifier_authority(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    manifest, concept, candidate, entry = replay()
    values = [r.FailureRecord(**bodies()[0][1]), concept, candidate.contract, manifest, candidate, entry]
    for value in values:
        Stores().for_model(type(value)).put(value)
        assert Stores().for_model(type(value)).get(value.content_id) == value
    assert Library().by_status('proposed') == [entry]
    assert entry.authority == 'A0' and entry.evidence is None and entry.certificate_sha256 is None


def test_replay_shapes_are_data_only_and_bounded():
    manifest, concept, candidate, entry = replay()
    assert r.ReplayMethodManifest.model_validate_json(manifest.model_dump_json()) == manifest
    assert r.LibraryEntry.model_validate_json(entry.model_dump_json()) == entry
    for status, authority in [('probation', 'A1'), ('admitted', 'A2'), ('demoted', 'A1')]:
        with pytest.raises(ValidationError):
            r.LibraryEntry(**(entry.model_dump() | {'entry_id': None, 'status': status, 'authority': authority}))
    for changes in [{'form': 'predicate'}, {'body': 'not a digest'}, {'model_calls': 1},
                    {'synthesised_by': {'kind': 'model', 'exchange_sha256': D}}]:
        with pytest.raises(ValidationError):
            r.VerifierCandidate(**(candidate.model_dump() | {'candidate_id': None} | changes))
    for key, count in [('outcome_row_digests', 6), ('symbol_key_digests', 51),
                       ('consistency_receipt_digests', 11), ('parent_manifest_digests', 51)]:
        with pytest.raises(ValidationError):
            r.ReplayMethodManifest(**(manifest.model_dump() | {key: [D] * count}))
    with pytest.raises(ValidationError):
        r.Concept(**(concept.model_dump() | {'concept_id': None, 'origin': 'model_proposed'}))
    for key in ['evidence', 'certificate_sha256']:
        with pytest.raises(ValidationError):
            r.LibraryEntry(**(bodies()[4][1] | {key: None}))


def test_generic_paths_refuse_replay_before_evaluation_or_write(monkeypatch):
    _, _, candidate, entry = replay()
    assert gate._active([entry]) == []
    # Even a forged authority-shaped object cannot enter active selection by purpose.
    assert gate._active([entry.model_copy(update={'status': 'probation', 'authority': 'A1'})]) == []
    for execute in [gate._execute, gate._execute_uncached]:
        args = (candidate, SimpleNamespace(before_tests='', after_tests=''), [])
        with pytest.raises(ValueError, match='replay'):
            execute(*args, *([frozenset()] if execute is gate._execute_uncached else []))
    monkeypatch.setattr(gate, '_registration', lambda *a, **k: pytest.fail('replay reached registered gate'))
    result, = gate._decide_batch([candidate], Library(), '')
    assert result.verdict in {'block', 'refuse'} and 'replay' in ' '.join(result.reasons)
    monkeypatch.setattr(gate, '_registration', lambda *a, **k: None)
    monkeypatch.setattr(gate, '_snapshot', lambda *a: entry)
    for operation in [gate.recheck, gate.promote, gate.restore]:
        result = operation(entry.entry_id, Library(), '')
        assert result.verdict in {'block', 'refuse'} and 'replay' in ' '.join(result.reasons)


def test_partial_or_failing_replay_preserves_old_selection_head(monkeypatch):
    _, _, candidate, old = replay()
    writes = []
    monkeypatch.setattr(gate, '_write_report', lambda *a: writes.append(a))
    with pytest.raises(ValueError, match='replay'):
        gate._activate(candidate, None, None, [], SimpleNamespace(acceptance=[]), {}, [old], '2026-11-30')
    with pytest.raises(ValueError, match='replay'):
        gate._persist(candidate, None, None, [], SimpleNamespace(acceptance=[]), {}, Library(), snapshot=[old])
    assert writes == [] and old.version == 1


def test_review_skips_replay_and_personal_ancestors_stay_local(monkeypatch):
    from contextlib import nullcontext
    from g6.harness import library_review_gate as review
    from g6.distill import library as library_module
    _, _, candidate, entry = replay()
    monkeypatch.setattr(review, 'status_snapshot', lambda: [entry])
    monkeypatch.setattr(review, 'require_current', lambda snapshot: snapshot)
    monkeypatch.setattr(review, 'failure_writer', lambda **kwargs: nullcontext())
    monkeypatch.setattr(review, 'Stores', lambda: pytest.fail('replay reached verifier lookup'))
    assert review.check({'test_a.py': 'assert 1'}, {'test_a.py': ''}) == []
    with pytest.raises(ValueError, match='replay'):
        review.observation(entry, 'concern')
    # Exercise the existing export origin guard without a filesystem fixture.
    rows = [model(**body) for model, body in bodies()[:5]]
    by_model = {type(row): row for row in rows}
    class Store:
        def for_model(self, model):
            return SimpleNamespace(get=lambda ident: by_model[model], list=lambda: [by_model[model]])
    monkeypatch.setattr(library_module, 'Stores', Store)
    monkeypatch.setattr(Library, 'list', lambda self: [rows[-1]])
    with pytest.raises(ValueError, match='local|archive|origin'):
        Library().export(rows[-1].entry_id)


def test_stored_historical_record_ids_are_unchanged():
    for model, body in bodies():
        if model.__name__ in HISTORICAL:
            record = model(**body)
            assert record.content_id == HISTORICAL[model.__name__]
            assert model.model_validate_json(json.dumps(record.model_dump(mode='json'))).content_id == record.content_id
