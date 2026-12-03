# Review W3a: replay records against the store and every public gate/library function (commit cfd4cf9e).
"""Findings R1-R3 with controls, then the sound checks over the acceptance gate, the library and the review gate."""
import pytest
from pydantic import ValidationError

from g6.core.ledger import LedgerError, digest
from g6.distill import acceptance_gate as gate, records as r
from g6.distill.ledger import Stores
from g6.distill.library import Library
from tests.distill.test_records import bodies

D = digest('replay fixture')
E = digest('another digest')


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_LEARNING', raising=False)
    return tmp_path / 'home'


def put(value):
    return Stores().for_model(type(value)).put(value)


def manifest_of(**changes):
    body = dict(schema='replay_method_v1', scope_id=D, outcome_row_digests=[D], check_sha256=D,
                judge_descriptor_digest=D, symbol_key_digests=[D], consistency_receipt_digests=[D],
                parent_manifest_digests=[], created_at='2026-11-30T00:00:00+00:00')
    return r.ReplayMethodManifest(**(body | changes))


def base_rows():
    """The fixture verifier chain of tests/distill/test_records.py: failure, concept, contract, candidate, entry."""
    return [model(**body) for model, body in bodies()[:5]]


def replay_rows(body=None):
    failure, concept, contract, candidate, entry = base_rows()
    manifest = manifest_of()
    rule = r.Concept(**(bodies()[1][1] | {'origin': 'rule_derived', 'proposer': None, 'derivation_digest': D}))
    replay = r.VerifierCandidate(**(bodies()[3][1] | {
        'concept_id': rule.content_id, 'form': 'replay_only', 'body': body or manifest.content_id}))
    shaped = bodies()[4][1] | dict(candidate_id=replay.content_id, concept_id=rule.content_id,
                                   purpose='replay_selection', status='proposed', authority='A0')
    shaped.pop('evidence')
    shaped.pop('certificate_sha256')
    return failure, rule, contract, manifest, replay, r.LibraryEntry(**shaped)


def store_replay():
    rows = replay_rows()
    for value in rows:
        put(value)
    return rows


# --------------------------------------------------------------------------------------------------------------
# R1: a replay candidate's body need not name any stored manifest (policy: 'is the content id of its stored
#     manifest'); nor need a manifest's parents exist

def test_r1_a_replay_candidate_whose_body_names_no_stored_manifest_is_refused(home):
    failure, rule, contract, manifest, replay, entry = replay_rows(body=digest('no manifest has this id'))
    for value in (failure, rule, contract):
        put(value)
    assert Stores().for_model(r.ReplayMethodManifest).list() == []
    with pytest.raises(LedgerError):
        put(replay)


def test_r1_a_replay_candidate_whose_body_names_a_verifier_entry_is_refused(home):
    rows = base_rows()
    for value in rows:
        put(value)
    admitted = rows[-1]
    rule = r.Concept(**(bodies()[1][1] | {'origin': 'rule_derived', 'proposer': None, 'derivation_digest': D}))
    put(rule)
    replay = r.VerifierCandidate(**(bodies()[3][1] | {
        'concept_id': rule.content_id, 'form': 'replay_only', 'body': admitted.entry_id}))
    with pytest.raises(LedgerError):        # the body is the id of an admitted A2 verifier entry, not of a manifest
        put(replay)


def test_r1_control_other_references_are_checked_and_a_true_manifest_is_accepted(home):
    failure, rule, contract, manifest, replay, entry = store_replay()
    assert Stores().for_model(r.VerifierCandidate).get(replay.candidate_id) == replay
    assert Stores().for_model(r.ReplayMethodManifest).get(replay.body) == manifest
    reuse = r.VerifierCandidate(**(bodies()[3][1] | {'concept_id': rule.content_id, 'form': 'reuse',
                                                    'body': digest('no entry has this id')}))
    with pytest.raises(LedgerError, match='missing LibraryEntry reference'):
        put(reuse)
    orphan = r.VerifierCandidate(**(bodies()[3][1] | {'concept_id': digest('no concept'), 'form': 'replay_only',
                                                     'body': manifest.content_id}))
    with pytest.raises(LedgerError, match='missing Concept reference'):
        put(orphan)


# --------------------------------------------------------------------------------------------------------------
# R2: the store accepts an entry whose purpose disagrees with its candidate's form, in both directions

def test_r2_a_verifier_entry_for_a_replay_candidate_is_refused_by_the_store(home):
    failure, rule, contract, manifest, replay, entry = store_replay()
    assert gate._active(Library().list()) == []
    forged = r.LibraryEntry(**(bodies()[4][1] | dict(
        candidate_id=replay.candidate_id, concept_id=rule.content_id, version=2, status='probation',
        authority='A1')))                      # purpose defaults to verifier; evidence and certificate are any digests
    try:
        put(forged)
    except LedgerError:
        return
    active = gate._active(Library().list())
    print('active now:', [(row.purpose, row.status, row.authority) for row in active])
    assert active == [], 'a replay_only candidate holds an A1 probation head counted by _active'


def test_r2_a_replay_selection_row_cannot_replace_a_verifiers_head(home):
    rows = base_rows()
    for value in rows:
        put(value)
    candidate, admitted = rows[3], rows[4]
    assert candidate.form == 'predicate' and gate._active(Library().list()) == [admitted]
    shaped = bodies()[4][1] | dict(version=2, purpose='replay_selection', status='proposed', authority='A0')
    shaped.pop('evidence')
    shaped.pop('certificate_sha256')
    try:
        put(r.LibraryEntry(**shaped))          # no evidence, no certificate, no person, no gate journal row
    except LedgerError:
        pass
    head = Library().list()
    print('head now:', [(row.purpose, row.status, row.authority, row.version) for row in head])
    assert gate._active(head) == [admitted]


def test_r2_control_the_store_does_refuse_other_disagreements_and_keeps_a_true_replay_entry(home):
    failure, rule, contract, manifest, replay, entry = store_replay()
    assert Library().by_status('proposed') == [entry] and gate._active(Library().list()) == []
    wrong = bodies()[4][1] | dict(candidate_id=replay.candidate_id, concept_id=digest('other concept'), version=2)
    with pytest.raises(LedgerError):           # candidate and entry concept disagree: checked today
        put(r.LibraryEntry(**wrong))
    for status, authority in (('probation', 'A1'), ('admitted', 'A2'), ('demoted', 'A1'), ('held', 'A0'),
                              ('withdrawn', 'A0'), ('proposed', 'A1')):
        with pytest.raises(ValidationError):   # the record itself keeps a replay_selection at proposed/A0
            r.LibraryEntry(**(entry.model_dump(mode='json', exclude={'entry_id'})
                              | {'status': status, 'authority': authority, 'version': 2}))
    with pytest.raises(ValidationError):       # and proposed is nobody else's status
        r.LibraryEntry(**(bodies()[4][1] | {'status': 'proposed', 'authority': 'A0'}))


# --------------------------------------------------------------------------------------------------------------
# R3: the 'digest-only' manifest takes any text as its date

def test_r3_the_manifests_date_is_a_date():
    """W3 step 7: 'All strings except date/schema are digests; no duplicate source storage.'"""
    # LEAD NOTE 2026-12-01 (R-F9R3): free text as the date is a stated Limit; the date is inside the content id.
    assert manifest_of(created_at='C:\\Users\\someone\\repo\\tests\\test_pay.py: assert charge(card) == 100')


def test_r3_control_the_other_fields_are_digests_and_bounded():
    assert manifest_of().content_id == manifest_of().content_id
    for key in ('scope_id', 'check_sha256', 'judge_descriptor_digest'):
        with pytest.raises(ValidationError):
            manifest_of(**{key: 'tests/test_pay.py'})
    for key, most in (('outcome_row_digests', 5), ('symbol_key_digests', 50), ('consistency_receipt_digests', 10),
                      ('parent_manifest_digests', 50)):
        assert manifest_of(**{key: [digest(str(i)) for i in range(most)]})
        with pytest.raises(ValidationError):
            manifest_of(**{key: [digest(str(i)) for i in range(most + 1)]})
        with pytest.raises(ValidationError):
            manifest_of(**{key: ['not a digest']})
    with pytest.raises(ValidationError):
        manifest_of(outcome_row_digests=[])
    with pytest.raises(ValidationError):
        manifest_of(schema='replay_method_v2')
    with pytest.raises(ValidationError):
        manifest_of(check_source='assert 1')
    body = manifest_of().model_dump(mode='json')
    assert set(body) == {'schema', 'scope_id', 'outcome_row_digests', 'check_sha256', 'judge_descriptor_digest',
                         'symbol_key_digests', 'consistency_receipt_digests', 'parent_manifest_digests',
                         'created_at'}


# --------------------------------------------------------------------------------------------------------------
# Sound: every public function of the gate and the library, on stored replay rows

def _rows():
    return [(row.entry_id, row.status, row.authority, row.version) for row in Stores().for_model(r.LibraryEntry).list()]


@pytest.mark.parametrize('registered', [False, True])
def test_sound_every_public_gate_function_refuses_a_stored_replay_entry_and_writes_no_row(
        home, monkeypatch, registered):
    failure, rule, contract, manifest, replay, entry = store_replay()
    before = _rows()
    if registered:      # so that the replay refusal, not the empty registration, is what stops each call
        monkeypatch.setattr(gate, '_registration', lambda *a, **k: None)
    library = Library()
    answers = {
        'decide': gate.decide(replay, library, ''),
        'decide_batch': gate.decide_batch((replay,), library, '')[0],
        'restore': gate.restore(entry.entry_id, library, ''),
        'recheck': gate.recheck(entry.entry_id, library, ''),
        'promote': gate.promote(entry.entry_id, library, ''),
        'ablate': gate.ablate(entry.entry_id, library, ''),
        'monitor': gate.monitor(entry.entry_id, library),
        'withdraw': gate.withdraw(entry.entry_id, library, reason='owner asks', person='Fixture Person'),
        'demote': gate.demote(entry.entry_id, library, reason='owner asks', person='Fixture Person'),
        'lift_hold': gate.lift_hold(entry.entry_id, library, reason='owner asks', person='Fixture Person'),
    }
    for name, answer in answers.items():
        assert answer.verdict in {'block', 'refuse'}, (name, answer)
        assert not answer.entry_id, (name, answer)
    if registered:
        for name in ('decide', 'decide_batch', 'restore', 'recheck', 'promote'):
            assert 'replay' in ' '.join(answers[name].reasons), (name, answers[name])
    assert _rows() == before
    assert gate._active(Library().list()) == [] and Library().by_status('proposed') == [entry]
    assert not (home / 'distill' / 'acceptance_gate_reports').exists()


def test_sound_a_mixed_batch_admits_nothing_and_a_method_built_on_a_replay_entry_is_blocked(home, monkeypatch):
    failure, rule, contract, manifest, replay, entry = store_replay()
    verifier = r.VerifierCandidate(**bodies()[3][1])
    put(r.Concept(**bodies()[1][1]))
    put(verifier)
    monkeypatch.setattr(gate, '_registration', lambda *a, **k: None)
    mixed = gate.decide_batch((verifier, replay), Library(), '')
    assert [answer.verdict for answer in mixed] == ['block', 'block']
    assert all('replay' in ' '.join(answer.reasons) for answer in mixed)
    composed = r.VerifierCandidate(**(bodies()[3][1] | {
        'form': 'composition', 'body': dict(op='any', entries=[entry.entry_id]),
        'synthesised_by': dict(kind='composition', exchange_sha256=None)}))
    put(composed)                               # (the store lets a composition name a replay entry)
    answer = gate.decide(composed, Library(), '')
    assert answer.verdict in {'block', 'refuse'} and 'replay' in ' '.join(answer.reasons), answer
    reused = r.VerifierCandidate(**(bodies()[3][1] | {'form': 'reuse', 'body': entry.entry_id}))
    put(reused)
    assert gate.decide(reused, Library(), '').verdict in {'block', 'refuse'}
    assert gate._active(Library().list()) == [] and len(_rows()) == 1


def test_sound_library_views_and_the_review_gate_give_a_replay_entry_no_check(home):
    from g6.distill import surface
    from g6.harness import library_review_gate as review
    failure, rule, contract, manifest, replay, entry = store_replay()
    library = Library()
    assert library.get(entry.entry_id) == entry and library.list() == [entry]
    assert library.by_scope(family='test_weakening') == [entry]
    for status in ('probation', 'admitted', 'held', 'demoted', 'withdrawn', 'superseded'):
        assert library.by_status(status) == []
    with pytest.raises(ValueError, match='only admitted methods may leave local custody'):
        library.export(entry.entry_id)
    shown = surface.library('list')['entries']
    assert [(row['purpose'], row['status'], row['authority']) for row in shown] == [
        ('replay_selection', 'proposed', 'A0')]
    assert 'evidence' not in shown[0] and 'certificate_sha256' not in shown[0]
    before, after = {'tests/test_a.py': 'def test_a():\n    assert 1\n'}, {'tests/test_a.py': 'def test_a():\n    pass\n'}
    assert review.check(before, after) == []
    assert review.check(before, after, entry_id=entry.entry_id) == []
    reasons, runs = [], []
    review.apply_review(before, after, reasons, runs)
    assert reasons == [] and runs == []
    with pytest.raises(ValueError, match='replay'):
        review.observation(entry, 'concern')
    assert not (home / 'distill' / 'field_fires_ledger.jsonl').exists()
