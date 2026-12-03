"""Offline acceptance for the lead's review-two rulings (temporary homes only)."""
import asyncio
import threading
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as policy, llm
from g6.mcp import cloud_consent as adapter
from g6.mcp.consent import Consent

P, Q = 'openai:codex', 'anthropic:claude_code'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {})
    monkeypatch.setattr(policy, '_FRESH_GRANTS', {})
    monkeypatch.chdir(tmp_path)


def test_sx_withdrawn_exact_input_grant_refuses_supplied_bytes():
    # Removing withdrawal's exact negative would let these supplied bytes escape.
    text = 'synthetic input whose grant was withdrawn'
    source = policy.input_source(text)
    policy.revoke(source, P)
    assert policy._grant(source, P, policy.preview(source, P)[1], 'person') == 'granted'
    policy.revoke('unrelated', P)
    ref = policy.Source.text(source, 'argument', text)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        with policy.admission(P, (ref,), policy.sha256('payload'), supplied=(source,)):
            pass
    assert policy.disclosures() == []
    assert policy._grant(source, P, policy.preview(source, P)[1], 'person') == 'granted'
    with policy.admission(P, (ref,), policy.sha256('payload'), supplied=(source,)):
        pass
    assert policy.disclosures()[-1]['sources'][0]['basis'] == 'grant'


def test_f1_extra_record_skips_an_intervening_grant(monkeypatch, tmp_path):
    # Removing the head check would withdraw the later grant and report an extra row.
    (tmp_path / 'project').mkdir()
    lookup = policy._negative_sources
    errors = []

    def extra(source):
        found = lookup(source)

        def grant():
            try:
                assert policy._grant('later', P, '', 'person') == 'granted'
            except BaseException as exc:
                errors.append(exc)

        worker = threading.Thread(target=grant)
        worker.start()
        worker.join(10)
        assert not worker.is_alive() and not errors
        return found

    monkeypatch.setattr(policy, '_negative_sources', extra)
    result = policy.revoke('project', P)
    assert result['sources'] == ['project']
    assert 'A folder of that name' not in result['message']
    assert policy.preview('later', P)[0]
    with policy.admission(P, (policy.Source.text('later', 'file', 'synthetic'),), policy.sha256('payload')):
        pass
    assert policy.disclosures()[-1]['sources'][0]['basis'] == 'grant'


@pytest.mark.parametrize('unknown_home', [False, True])
def test_f5_pending_no_opens_dialog_and_keeps_grant_revision(monkeypatch, unknown_home):
    # Ignoring either count key would return granted without asking the person.
    assert policy._grant('earlier', P, '', 'person') == 'granted'
    revision = policy.preview('earlier', P)[1]
    key = (None if unknown_home else policy._negative_home(), P)
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {key: 1})
    assert policy.preview('earlier', P) == (False, revision)

    async def decline(*args, **kwargs):
        return Consent('declined')

    monkeypatch.setattr(adapter, 'request_consent', decline)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'earlier', P))
    assert result['status'] == 'declined'


@pytest.mark.parametrize('failure', ['named', 'all'])
def test_f2_knowledge_revoke_continues_and_reports_each_provider(monkeypatch, tmp_path, failure):
    # A loop-wide catch would leave P granted after Q's failed write; lost notes hide the no.
    from g6._context_engine._scope import consent_scope
    from tests.knowledge.corpus.rig import make, serve
    from fastmcp import Client
    from mcp.types import Implementation
    from g6.mcp import build_server

    rig = make(tmp_path, monkeypatch)
    serve(rig, monkeypatch)

    async def person(*args, **kwargs):
        return {'value': 'Person'}

    async def run():
        async with Client(build_server(), client_info=Implementation(name='claude-code', version='test'),
                          elicitation_handler=person) as client:
            added = (await client.call_tool('g6_knowledge_add', {'path': str(rig.folder / 'docs')})).structured_content
            source = added['result']['source']
            scope = consent_scope(source)
            for provider in (Q, P):
                assert policy._grant(scope, provider, '', 'person') == 'granted'
            append = policy._append

            def fail(ledger, kind, body):
                if kind == 'revoke' and body['provider'] == Q and (
                        failure == 'all' or body['source'] != policy.SUSPENSION_SOURCE):
                    raise OSError('synthetic write failure')
                return append(ledger, kind, body)

            monkeypatch.setattr(policy, '_append', fail)
            return (await client.call_tool('g6_knowledge_revoke', {'source': source})).structured_content, scope

    reply, scope = asyncio.run(run())
    assert reply['result']['sharing_revoked_for'] == ([Q, P] if failure == 'named' else [P])
    assert not policy.preview(scope, P)[0]
    assert not policy.preview(scope, Q)[0]
    note = reply['degradation_reason']
    assert 'Every earlier grant for openai:codex was withdrawn too.' in note
    assert (policy.half_saved_words(Q, 'revocation') if failure == 'named'
            else policy.unsaved_suspension_words(Q, 'revocation')) in note
