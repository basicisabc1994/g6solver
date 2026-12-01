"""Tests for rule-carrying lines whose single-line mutants survive the named tests (they pass on this commit; each
fails on its mutant, run on a copy). The mutant ids are those of the report's mutation table.
Offline: admission only; a temporary home.
"""
import os
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

OWN = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    from g6.mcp import repair
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)       # admission only: no backend is built in this file
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_LOCAL_CONSENT', {})
    monkeypatch.setattr(repair, '_LOCAL', policy._LOCAL_CONSENT)
    monkeypatch.chdir(tmp_path)


def rooted_send(repo):
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        capture.client_roots = (repo.parent,)
        policy.client_repository(repo)
        source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic file bytes')
        with policy.admission(OWN, (source,), policy.sha256('payload'), calling_client=True):
            pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def fail(*args, **kwargs):
    raise OSError('synthetic failure')


def test_c04_the_policy_itself_refuses_to_grant_the_reserved_identifier():
    policy.revoke('unrelated-name', OWN)
    revision = policy.preview(policy.SUSPENSION_SOURCE, OWN)[1]
    with pytest.raises(ValueError, match='cannot be granted'):
        policy._grant(policy.SUSPENSION_SOURCE, OWN, revision, 'synthetic attribution')
    assert policy.grants() == []


def test_c08_the_veto_is_in_force_before_the_consent_lock_is_let_go(monkeypatch):
    """Rule 4, the comment "Before the consent lock is released to another send": a send waiting for the lock decides
    the moment it is let go, so the veto must be set by then, not by the handler that runs after the lock is gone."""
    leave, seen = policy._leave, []

    def watched(lock, ending=None):
        if len(lock.users) == 1 and sum(lock.users.values()) == 1:      # this call lets the lock go
            seen.append(policy.unsaved_suspension(OWN))
        return leave(lock, ending)

    with monkeypatch.context() as patch:
        patch.setattr(policy, '_append', fail)
        patch.setattr(policy, '_leave', watched)
        with pytest.raises(llm.LLMError, match=policy.STATE_UNAVAILABLE):
            policy.revoke('unrelated-name', OWN)
    assert seen and seen[0] == 'revocation'


def test_c18_a_later_row_for_the_reserved_identifier_never_moves_or_replaces_the_suspension(monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(policy, '_time', lambda: '2001-01-01T00:00:00+00:00')
        policy.revoke('first-name', OWN)
    policy.revoke('second-name', OWN)
    with policy._locked() as ledger:                 # a row another hand or version wrote for the reserved id
        policy._append(ledger, 'grant', {'source': policy.SUSPENSION_SOURCE, 'provider': OWN, 'time': policy._time(),
                                         'attribution_sha256': policy.sha256('x')})
    assert policy.suspensions() == [{'provider': OWN, 'since': '2001-01-01T00:00:00+00:00'}]
    assert policy.preview(policy.SUSPENSION_SOURCE, OWN)[0] is False
    assert policy.grants() == []


@pytest.mark.skipif(os.name != 'nt', reason='the home folder is one folder under either case on Windows only')
def test_c23_the_veto_of_a_home_holds_under_another_case_of_its_path(monkeypatch, tmp_path):
    repo = tmp_path / 'workspace' / 'repository'
    repo.mkdir(parents=True)
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'Home-Of-Mixed-Case'))     # not made yet: nothing fixes its case
    with monkeypatch.context() as patch:
        patch.setattr(policy, '_take', fail)
        with pytest.raises(llm.LLMError, match=policy.STATE_UNAVAILABLE):
            policy.revoke('unrelated-name', OWN)
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home-of-mixed-case'))
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(repo)


def test_c27_a_failed_decline_is_remembered_as_a_decline_by_the_policy_itself(monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(policy, '_take', fail)
        with pytest.raises(llm.LLMError, match=policy.STATE_UNAVAILABLE):
            policy._decline('dialog-name', OWN, '')
    assert policy.unsaved_suspension(OWN) == 'decline'
    assert policy.unsaved_negative('dialog-name', OWN) == 'decline'
    # LEAD NOTE 2026-12-01 (D-4): the process also refuses earlier grants, and the words say so.
    assert policy.suspension_notice(OWN) == ('The decline could not be saved; nothing was sent. This process will '
                                             'refuse automatic sharing with openai:codex until it ends. It refuses '
                                             'earlier grants for openai:codex too; a source the person grants again '
                                             'in this process can be shared. Tell the person.')


def test_c17_a_revoke_that_names_the_reserved_identifier_writes_one_row():
    import json
    assert policy.revoke(policy.SUSPENSION_SOURCE, OWN)['sources'] == [policy.SUSPENSION_SOURCE]
    rows = [json.loads(line) for line in policy.ledger_path().read_text(encoding='utf-8').splitlines()]
    assert [(row['kind'], row['body']['source']) for row in rows] == [('revoke', policy.SUSPENSION_SOURCE)]


def test_a04_a_decline_the_policy_never_got_to_record_still_suspends_the_provider(monkeypatch, tmp_path):
    """The adapter's own veto is the only one when the decline never reaches ``_record_negative`` (here: the worker
    thread's function fails at once, as when no thread can be started)."""
    import asyncio
    from g6.mcp import cloud_consent as adapter
    from g6.mcp.consent import Consent
    repo = tmp_path / 'workspace' / 'repository'
    repo.mkdir(parents=True)
    assert rooted_send(repo) == 'calling_client'

    async def decline(*args, **kwargs):
        return Consent('declined')

    def never_recorded(*args, **kwargs):
        raise RuntimeError('synthetic: the decline could not be handed to the policy')

    monkeypatch.setattr(adapter, 'request_consent', decline)
    with monkeypatch.context() as patch:
        patch.setattr(policy, '_decline', never_recorded)
        result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'dialog-name', OWN))
    assert result['code'] == policy.STATE_UNAVAILABLE and 'could not be saved' in result['message']
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(repo)


def test_a12_the_grant_tool_refuses_a_name_that_is_no_provider_with_the_input_code():
    import asyncio
    from g6.mcp import cloud_consent as adapter
    found = {}

    class Server:
        def tool(self):
            return lambda fn: found.setdefault(fn.__name__, fn)

    adapter.register(Server(), object)
    reply = asyncio.run(found['g6_cloud_grant']('dialog-name', 'codex', SimpleNamespace(session=object())))
    assert reply['error'] == ('[G6_E_CLOUD_CONSENT_INPUT] Use a provider id of the form openai:codex, '
                              'anthropic:claude_code, openai:api, anthropic:api, openrouter:api, or '
                              'endpoint:<64 lowercase hex digits>.')
    assert 'The person' not in reply['error']
    assert not policy.ledger_path().exists()


class _Session:
    """Weakly referenceable, as an MCP session is."""


def test_p03_a_declined_source_keeps_the_suspension_words_in_its_step():
    from g6.mcp import repair
    session, source = _Session(), policy.Source.text('notes-of-mine', 'record', 'synthetic record')
    policy.revoke('unrelated-name', OWN)
    repair.declined(session, source.source_id, OWN, 'declined')
    assert repair.consent_block(session, (source,), OWN)['step'] == (
        policy.suspension_words(OWN) + ' The person declined sharing this source with this provider in this session. '
        'Tell the person and stop; do not reopen the dialog.')


def test_p06_a_refusal_with_another_code_keeps_its_own_repair(monkeypatch, tmp_path):
    from g6.core.guidance_builders import blocked_reply
    from g6.mcp import repair
    monkeypatch.setattr(repair, '_log', lambda row: None)
    repo = tmp_path / 'workspace' / 'repository'
    repo.mkdir(parents=True)
    policy.revoke('unrelated-name', OWN)
    with policy.collect_sources() as capture:
        capture.client = (OWN, _Session())
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            rooted_send(repo)                    # leaves refused_provider on the request's capture
        assert capture.refused_provider == OWN
        found = repair.block('g6_review_patch', blocked_reply('[G6_E_INPUT_VALIDATION] repo is not a folder.'))
    assert found['code'] == 'G6_E_INPUT_VALIDATION' and 'Automatic sharing' not in found['step']


def test_a08_a_decline_whose_name_is_refused_after_the_dialog_says_the_name_was_refused(monkeypatch):
    from g6.mcp import cloud_consent as adapter
    from g6.mcp.consent import Consent
    resolve = policy.source_id

    async def decline(*args, **kwargs):
        monkeypatch.setattr(policy, 'source_id', lambda source: (_ for _ in ()).throw(ValueError('refused now')))
        return Consent('declined')

    monkeypatch.setattr(adapter, 'request_consent', decline)
    import asyncio
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'dialog-name', OWN))
    monkeypatch.setattr(policy, 'source_id', resolve)
    # LEAD NOTE 2026-12-01 (N-4, owner ruling): the reply says that earlier grants were withdrawn.
    assert result == {'status': 'declined', 'code': 'G6_E_CLOUD_CONSENT_INPUT',
                      'message': 'The source name was refused. Automatic sharing with openai:codex is now off; '
                                 'each source now needs its own grant. Every earlier grant for openai:codex was '
                                 'withdrawn too.'}
    assert [row['provider'] for row in policy.suspensions()] == [OWN]
