"""G-2: F-2's per-provider loop revokes under the provider text of the grant row, not under the provider it means.

``_revoke_sharing`` takes each provider from ``cloud_consent.grants()``, which returns grant row bodies with their raw
provider text, and calls ``cloud_consent.revoke(scope, that_text)``. ``_decisions`` reads an older row's alias
spelling (``codex``) as ``openai:codex``, so such a grant admits ``openai:codex`` sends. When the "no" cannot be saved,
``_record_negative`` keeps its process veto under the raw text (``(home, 'codex')``), which ``unsaved_suspension`` and
``_basis`` never read for ``openai:codex``: the reply tells the person "This process will refuse automatic sharing
with codex until it ends", and the calling-client exemption for ``openai:codex`` still admits in this process. The
in-progress count of the "no" is keyed the same way.

The spelling (D-3) ``gpt-5-codex`` is a second shape: its suspension row suspends both coding clients and withdraws no
grant, while the reply says only that sharing with ``gpt-5-codex`` was switched off and that every earlier grant for it
was withdrawn.

Both need an older G6's grant row in the home (the grant tool has validated canonical ids since 8381ba19); the rows are
appended here directly under the lock, as review 2's legacy-row tests do. Offline: a temporary home, no model.
"""
from pathlib import Path

import pytest

from g6._context_engine import _engine
from g6._context_engine._scope import consent_scope
from g6.core import cloud_consent as policy
from g6.core import llm

P, Q = 'openai:codex', 'anthropic:claude_code'
REGISTRATION = 'src-00000000000000ab'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {})
    monkeypatch.setattr(policy, '_FRESH_GRANTS', {})
    monkeypatch.chdir(tmp_path)


def legacy_grant(source, spelling):
    with policy._locked() as ledger:
        policy._append(ledger, 'grant', {'source': source, 'provider': spelling, 'time': policy._time(),
                                         'attribution_sha256': policy.sha256('older G6 person')})


def calling_send(tmp_path, provider=P):
    repo = tmp_path / 'repo'
    repo.mkdir(exist_ok=True)
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (repo.parent,)
        policy.client_repository(repo)
        ref = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic file bytes')
        with policy.admission(provider, (ref,), policy.sha256('payload'), calling_client=True):
            pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def failing_suspension_writes(monkeypatch):
    append = policy._append

    def write(ledger, kind, body):
        if kind == 'revoke':
            raise OSError('synthetic write failure')
        return append(ledger, kind, body)
    monkeypatch.setattr(policy, '_append', write)


def test_control_the_older_alias_grant_admits_the_canonical_provider():
    scope = consent_scope(REGISTRATION)
    legacy_grant(scope, 'codex')
    assert policy.preview(scope, P)[0]
    assert [row['provider'] for row in policy.grants()] == ['codex']          # the raw text the loop revokes under


def test_control_a_canonical_grant_whose_no_is_unsaved_vetoes_the_exemption(monkeypatch, tmp_path):
    scope = consent_scope(REGISTRATION)
    assert policy._grant(scope, P, '', 'person') == 'granted'
    assert calling_send(tmp_path) == 'calling_client'
    failing_suspension_writes(monkeypatch)
    notes = []
    assert _engine._revoke_sharing(REGISTRATION, notes=notes) == []
    assert 'This process will refuse automatic sharing with openai:codex until it ends.' in ' '.join(notes)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        calling_send(tmp_path)


def test_an_unsaved_no_for_an_older_alias_grant_vetoes_the_exemption_the_reply_names(monkeypatch, tmp_path):
    scope = consent_scope(REGISTRATION)
    legacy_grant(scope, 'codex')
    assert calling_send(tmp_path) == 'calling_client'
    failing_suspension_writes(monkeypatch)
    notes = []
    _engine._revoke_sharing(REGISTRATION, notes=notes)
    print('notes:', notes)
    assert 'This process will refuse automatic sharing with codex until it ends.' in ' '.join(notes)
    assert policy.unsaved_suspension(P)                         # observed: '' - the veto is kept under 'codex'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        calling_send(tmp_path)                                  # observed: admitted on 'calling_client'


def test_after_an_unsaved_no_for_an_older_alias_grant_no_calling_client_send_is_admitted(monkeypatch, tmp_path):
    scope = consent_scope(REGISTRATION)
    legacy_grant(scope, 'codex')
    failing_suspension_writes(monkeypatch)
    _engine._revoke_sharing(REGISTRATION, notes=[])
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        print('basis:', calling_send(tmp_path))               # observed: 'calling_client'


G2B_LIMIT = ('Limit: when a knowledge revoke reads an unknown provider spelling from a ledger grant row, its reply '
             'names that spelling, not the two calling-client providers its no suspends.')
G2B_COST = ('Cost: the person must infer which clients were suspended; the reply does not describe D-3\'s effect on '
            'those clients.')


def normalised(text):
    return ' '.join(text.split())


# LEAD NOTE 2026-12-01 (ruling G-2(b), stated limit): the lead ruled that a "no" read from an unknown provider
# spelling in a ledger grant row names that spelling in its reply, not the two calling-client providers it suspends,
# and wrote this as a stated limit in docs/superpowers/specs/2026-11-17-model-on-by-default.md. This node asserted
# the opposite (both providers named in the reply); it now asserts what the code does (the reply names the
# spelling), the ruling's effect (both calling-client providers are suspended), and the Limit and Cost sentences
# verbatim from the spec.
def test_a_no_for_an_unknown_spelling_names_the_spelling_not_the_clients_it_suspends_is_a_stated_limit(tmp_path):
    scope = consent_scope(REGISTRATION)
    legacy_grant(scope, 'gpt-5-codex')
    assert policy._grant('other-source', P, '', 'person') == 'granted'
    notes = []
    assert _engine._revoke_sharing(REGISTRATION, notes=notes) == ['gpt-5-codex']
    note = ' '.join(notes)
    print('note:', note)
    assert 'gpt-5-codex' in note                                               # what the code does: names the spelling
    assert sorted(row['provider'] for row in policy.suspensions()) == [Q, P]   # the ruling's effect: both suspended
    assert policy.preview('other-source', P)[0]                                # control: and withdraws no grant
    spec = Path(__file__).resolve().parents[2] / 'docs' / 'superpowers' / 'specs' / '2026-11-17-model-on-by-default.md'
    text = normalised(spec.read_text(encoding='utf-8'))
    assert normalised(G2B_LIMIT) in text
    assert normalised(G2B_COST) in text
