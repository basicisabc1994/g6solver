"""Checks of review 2 that passed: provider spellings, cloud:unknown from a named client, provider separation, exact
negatives across a later "no", and a grant made after the "no" in another real process. Offline: admission only, a
temporary home; the child process gets the same tree and a missing host program.
"""
import os
import subprocess
import sys
import textwrap
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm
from g6.mcp import cloud_consent as adapter

OWN, CLAUDE = 'openai:codex', 'anthropic:claude_code'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {})
    monkeypatch.setattr(policy, '_FRESH_GRANTS', {})
    monkeypatch.chdir(tmp_path)


def tools():
    found = {}

    class Server:
        def tool(self):
            return lambda fn: found.setdefault(fn.__name__, fn)
    adapter.register(Server(), object)
    return found


def row(kind, source, provider):
    body = {'source': source, 'provider': provider, 'time': policy._time()}
    if kind == 'grant':
        body['attribution_sha256'] = policy.sha256('synthetic attribution')
    with policy._locked() as ledger:
        policy._append(ledger, kind, body)


def send(source, provider=OWN, *, supplied=(), calling=False, repo=None):
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        if repo is not None:
            capture.client_roots = (repo.parent,)
            policy.client_repository(repo)
            source = policy.repository_source(repo)
        ref = (policy.Source.text(source, 'argument', supplied) if supplied else
               policy.Source.text(source, 'file', 'synthetic file bytes'))
        with policy.admission(provider, (ref,), policy.sha256('payload'), calling_client=calling,
                              supplied=(ref.source_id,) if supplied else ()):
            pass
    return policy.disclosures()[-1]['sources'][0]['basis']


@pytest.mark.parametrize('spelling', ['openai_codex', 'openai-codex', 'openai:codex.', 'codex-mcp-client', 'OpenAI',
                                      ' codex', 'Openai:Codex', 'gpt-5-codex'])
def test_a_legacy_no_under_a_look_alike_spelling_suspends_the_exemption(tmp_path, spelling):
    repo = tmp_path / 'repo'
    repo.mkdir()
    assert send('', calling=True, repo=repo) == 'calling_client'
    try:
        row('revoke', 'unrelated', spelling)
    except llm.LLMError:
        pytest.skip('the ledger refuses this spelling as a provider id; it cannot be in a home')
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send('', calling=True, repo=repo)


def test_a_cloud_unknown_revoke_from_a_named_client_suspends_and_withdraws_nothing(tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir()
    assert policy._grant('granted-source', OWN, '', 'synthetic attribution') == 'granted'
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        reply = tools()['g6_cloud_revoke']('granted-source', 'cloud:unknown')
    assert reply['result']['status'] == 'revoked'
    assert policy.suspensions() == []
    assert send('granted-source') == 'grant'
    assert send('', calling=True, repo=repo) == 'calling_client'


def test_a_no_for_an_api_provider_leaves_the_calling_clients_grants_and_exemption(tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir()
    assert policy._grant('granted-source', OWN, '', 'synthetic attribution') == 'granted'
    assert policy._grant('granted-source', 'openai:api', '', 'synthetic attribution') == 'granted'
    policy.revoke('unrelated', 'openai:api')
    assert send('granted-source') == 'grant'
    assert send('', calling=True, repo=repo) == 'calling_client'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send('granted-source', 'openai:api')


def test_an_exact_negative_survives_a_later_no_against_supplied_bytes():
    text = 'exact synthetic input'
    source = policy.input_source(text)
    policy.revoke(source, OWN)                                      # the person revokes this input exactly
    assert policy._grant('other', OWN, '', 'synthetic attribution') == 'granted'
    policy.revoke('unrelated', OWN)                                 # a later "no" withdraws every earlier grant
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send(source, supplied=text)


def test_an_exact_grant_withdrawn_by_a_later_no_refuses_its_supplied_bytes():
    """LEAD NOTE 2026-12-01 (ruling S-X): revoke S exactly, grant S, then any "no": the withdrawn exact grant counts as
    a negative for S, so its supplied bytes are refused, never sent on ``client-supplied`` (fail closed)."""
    from g6.core import llm
    text = 'exact synthetic input'
    source = policy.input_source(text)
    policy.revoke(source, OWN)
    assert policy._grant(source, OWN, policy.preview(source, OWN)[1], 'synthetic attribution') == 'granted'
    # repair 2 (2026-12-02): pin against the revision captured before the no (F2)
    granted_revision = policy._written()[source, OWN]['entry_sha256']
    policy.revoke('unrelated', OWN)
    # LEAD NOTE 2026-12-01 (G-1): a withdrawn row keeps its own revision, so a grant accepted after a "no" is recorded.
    assert policy.preview(source, OWN) == (False, granted_revision)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send(source, supplied=text)


def test_a_grant_made_after_the_no_in_another_process_admits_here(tmp_path):
    policy.revoke('unrelated', OWN)
    script = textwrap.dedent(f"""
        from g6.core import cloud_consent as policy
        assert policy._grant('child-source', {OWN!r}, '', 'synthetic attribution') == 'granted'
    """)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in sys.path if p.endswith('src')),
               PYTHONDONTWRITEBYTECODE='1', G6_CLAUDE=r'C:\nonexistent\g6-no-host.exe',
               G6_CODEX=r'C:\nonexistent\g6-no-host.exe')
    done = subprocess.run([sys.executable, '-c', script], env=env, cwd=tmp_path, capture_output=True, text=True,
                          timeout=120)
    assert done.returncode == 0, done.stderr[-800:]
    assert send('child-source') == 'grant'
    assert [row['provider'] for row in policy.suspensions()] == [OWN]


def test_a_tool_cannot_revoke_under_an_alias_and_the_decline_dialog_cannot_be_answered_by_argument():
    reply = tools()['g6_cloud_revoke']('unrelated', 'Codex')
    assert reply['error'].startswith('[G6_E_CLOUD_CONSENT_INPUT]')
    assert not policy.ledger_path().exists()
    assert adapter._provider_error('cloud:unknown') is not None          # the grant tool still refuses it
    assert adapter._provider_error('cloud:unknown', revoking=True) is None


def test_a_cancelled_dialog_after_a_no_still_records_nothing_more(monkeypatch):
    import asyncio
    from g6.mcp.consent import Consent

    policy.revoke('unrelated', OWN)
    assert policy._grant('later', OWN, '', 'synthetic attribution') == 'granted'
    before = policy.ledger_path().read_bytes()

    async def cancel(*args, **kwargs):
        return Consent('cancelled')
    monkeypatch.setattr(adapter, 'request_consent', cancel)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'new-source', OWN))
    assert result['status'] == 'cancelled'
    assert policy.ledger_path().read_bytes() == before
    assert send('later') == 'grant'
