# Review W3a: stored-record identity compared with the base commit's records module (2d9a37f6).
"""Every record shape the base could store must keep its content id, canonical bytes and validation result.

The base module is `git show 2d9a37f6:src/g6/distill/records.py`, saved in the scratch folder and loaded by path.
"""
import copy
import itertools
import json
import subprocess
import sys
import types
from pathlib import Path

import pytest
from pydantic import ValidationError

from g6.core.ledger import canonical, digest
from g6.distill import records as new

# LEAD NOTE 2026-12-01 (hard rules): no private path; the base module is read from git at 2d9a37f6.
ROOT = Path(__file__).resolve().parents[2]
D = digest('fixture')
E = digest('second')
PREDICTION = dict(prediction_id='p1', measure='defects', before=2.0, expected=1.0)
INTERVAL = dict(point=1.0, lo95=0.8, hi95=1.0, method='wilson')
STORED = {'distill_stored_record': True}


# LEAD NOTE 2026-12-01 (hard rules): `_base` loads `git show 2d9a37f6:src/g6/distill/records.py`, not a saved file.
def _base():
    name = 'review_w3a_base_records'
    if name in sys.modules:
        return sys.modules[name]
    shown = subprocess.run(['git', '-C', str(ROOT), 'show', '2d9a37f6:src/g6/distill/records.py'],
                           capture_output=True)
    if shown.returncode:
        pytest.skip('the base commit 2d9a37f6 is not in this clone')
    module = types.ModuleType(name)
    sys.modules[name] = module      # pydantic resolves the module's postponed annotations through sys.modules
    exec(compile(shown.stdout, 'base_records.py', 'exec'), module.__dict__)
    return module


def corpus(r):
    failure = dict(kind='missed_defect', family='test_weakening', source='review', observed_by='independent',
                   case_ref=D, split='training', evidence=[dict(kind='receipt', digest=D, receipt='local')],
                   finding_class='boundary_case', met_before=[], g6_commit='abc', observed_at='2026-11-18',
                   provenance={'source': 'fixture', 'nested': {'a': [1, 2.5, None, True]}})
    f = r.FailureRecord(**failure)
    concept = dict(statement='Lost  assertions\tweaken tests', family='test_weakening', from_failures=[f.record_id],
                   observable_features=['assertions'], falsifier='Equivalent assertions  moved to a helper',
                   prediction=PREDICTION, proposer=dict(provider='fixture', model='none', prompt_sha256=D),
                   origin='model_proposed', worth=0.5, status='proposed')
    c = r.Concept(**concept)
    contract = dict(family='test_weakening', languages=['python'], frameworks=['pytest'], applies_when=[],
                    assumptions=['static  only'], inputs=['assertions'], probes=[],
                    verdict_kinds=['concern', 'abstain', 'no_concern'],
                    cost_bound=dict(wall_s=1.0, probe_runs=0, model_calls=0), escape_family='helper changes',
                    withdrawal_conditions=['regression'])
    mc = r.MethodContract(**contract)
    candidate = dict(concept_id=c.concept_id, form='predicate',
                     body="def solve(facts):\n return {'verdict': 'abstain'}", contract=contract, lineage=[],
                     synthesised_by=dict(kind='template', exchange_sha256=None), training_case_ids=[f.case_ref])
    v = r.VerifierCandidate(**candidate)
    evidence = dict(acceptance_report_sha256=D, policy_sha256=D, split_sha256=D, reuse_index=0, n_pos=30, n_neg=10,
                    tp=30, fp=0, tn=10, fn=0, abstain=0, precision=INTERVAL, recall=INTERVAL,
                    false_rejection=dict(point=0.0, lo95=0.0, hi95=0.1, method='wilson'),
                    cost=dict(median_s=0.1, p95_s=0.2))
    entry = dict(candidate_id=v.candidate_id, contract_sha256=mc.content_id, concept_id=c.concept_id,
                 family='test_weakening', version=1, parents=[], status='admitted', authority='A2',
                 evidence=evidence, regression_suite=[dict(case_ref=D, verdict='concern')],
                 field=dict(fired=20, confirmed=20, refuted=0, unlabelled=0, precision=INTERVAL),
                 decided_by=dict(gate_version='fixture', person=None), certificate_sha256=D,
                 created_at='2026-11-18', changed_at='2026-11-18', reason='fixture only')
    rows = [(r.FailureRecord, failure), (r.Concept, concept), (r.MethodContract, contract),
            (r.VerifierCandidate, candidate), (r.LibraryEntry, entry)]
    for status in ('compiled', 'rejected', 'parked'):
        rows.append((r.Concept, concept | {'status': status, 'worth': 1.0}))
    rows.append((r.VerifierCandidate, candidate | {'authority': 'proposed', 'model_calls': 3,
                                                 'synthesised_by': dict(kind='model', exchange_sha256=E)}))
    rows.append((r.VerifierCandidate, candidate | {'form': 'reuse', 'body': E}))
    rows.append((r.VerifierCandidate, candidate | {'form': 'composition',
                                                 'body': dict(op='k_of_n', entries=[D, E], k=1)}))
    rows.append((r.VerifierCandidate, candidate | {'form': 'template_instance',
                                                 'body': dict(template='weakening.v1', bindings={})}))
    for status, authority in (('probation', 'A1'), ('admitted', 'A2'), ('demoted', 'A0'), ('demoted', 'A1'),
                              ('held', 'A0'), ('withdrawn', 'A0'), ('superseded', 'A0')):
        rows.append((r.LibraryEntry, entry | {'status': status, 'authority': authority, 'version': 2}))
    rows.append((r.LibraryEntry, entry | {'held_recurrences': [f.record_id], 'status': 'held', 'authority': 'A0'}))
    rows.append((r.LibraryEntry, entry | {'inactive_cases': [dict(case_ref=E, verdict='abstain')],
                                         'status': 'withdrawn', 'authority': 'A0'}))
    rows.append((r.LibraryEntry, entry | {'evidence': evidence | {'n_units': 7}}))
    rows.append((r.LibraryEntry, entry | {'field': dict(fired=0, confirmed=0, refuted=0, unlabelled=0,
                                                       precision=None)}))
    rows.append((r.LibraryEntry, entry | {'decided_by': dict(gate_version='g', person='A Person')}))
    return rows


def test_every_base_shape_keeps_id_bytes_and_stored_validation():
    base = _base()
    old_rows, new_rows = corpus(base), corpus(new)
    assert len(old_rows) == len(new_rows) >= 20
    for (old_model, old_body), (new_model, new_body) in zip(old_rows, new_rows, strict=True):
        assert old_body == new_body
        old, fresh = old_model(**old_body), new_model(**new_body)
        assert old.content_id == fresh.content_id, old_model.__name__
        old_bytes, new_bytes = canonical(old.model_dump(mode='json')), canonical(fresh.model_dump(mode='json'))
        assert old_bytes == new_bytes, old_model.__name__
        again = new_model.model_validate_json(old_bytes, context=STORED)
        assert again.content_id == old.content_id
        assert canonical(again.model_dump(mode='json')) == old_bytes
        assert again == fresh      # (key order of a free dict differs in model_dump_json; that is not identity)


def _removals(body):
    for key in body:
        changed = copy.deepcopy(body)
        changed.pop(key)
        yield f'-{key}', changed
        changed = copy.deepcopy(body)
        changed[key] = None
        yield f'{key}=None', changed


def test_no_base_refusal_of_an_old_shape_became_an_acceptance_without_a_new_marker():
    """Removing or nulling a field: the two versions agree, except for the new shapes' own additive loosenings."""
    base = _base()
    expected_loosening = {('Concept', '-proposer'), ('Concept', 'proposer=None'),
                          ('LibraryEntry', '-evidence'), ('LibraryEntry', 'evidence=None'),
                          ('LibraryEntry', '-certificate_sha256'), ('LibraryEntry', 'certificate_sha256=None')}
    surprises = []
    for (old_model, body), (new_model, _) in zip(corpus(base)[:5], corpus(new)[:5], strict=True):
        for label, changed in _removals(body):
            def outcome(model):
                try:
                    return model(**copy.deepcopy(changed)).content_id
                except ValidationError:
                    return 'refused'
            was, now = outcome(old_model), outcome(new_model)
            if was != now:
                surprises.append((old_model.__name__, label, was, now))
    # control: the comparison does see differences where the change made one on purpose (none here: both refuse,
    # because model_proposed still needs its proposer and a verifier still needs evidence and certificate)
    assert [row for row in surprises if (row[0], row[1]) not in expected_loosening] == []
    assert surprises == []


def test_new_shapes_are_refused_by_the_base_reader():
    """An older reader must refuse, not silently accept, each new shape."""
    base = _base()
    rows = dict((model.__name__, body) for model, body in corpus(new)[:5])
    concept = rows['Concept'] | {'origin': 'rule_derived', 'derivation_digest': D}
    concept.pop('proposer')
    fresh = new.Concept(**concept)
    with pytest.raises(ValidationError):
        base.Concept.model_validate_json(canonical(fresh.model_dump(mode='json')), context=STORED)
    candidate = new.VerifierCandidate(**(rows['VerifierCandidate'] | {'form': 'replay_only', 'body': E}))
    with pytest.raises(ValidationError):
        base.VerifierCandidate.model_validate_json(canonical(candidate.model_dump(mode='json')), context=STORED)
    body = rows['LibraryEntry'] | {'purpose': 'replay_selection', 'status': 'proposed', 'authority': 'A0'}
    for keep in itertools.product((True, False), repeat=2):
        shaped = dict(body)
        if not keep[0]:
            shaped.pop('evidence')
        if not keep[1]:
            shaped.pop('certificate_sha256')
        entry = new.LibraryEntry(**shaped)
        with pytest.raises(ValidationError):
            base.LibraryEntry.model_validate_json(canonical(entry.model_dump(mode='json')), context=STORED)
    # control: an explicit default purpose is the old body exactly, and the base reads it
    explicit = new.LibraryEntry(**(rows['LibraryEntry'] | {'purpose': 'verifier'}))
    assert 'purpose' not in json.loads(canonical(explicit.model_dump(mode='json')))
    assert base.LibraryEntry.model_validate_json(canonical(explicit.model_dump(mode='json')),
                                                 context=STORED).content_id == explicit.content_id
