"""N-7: two more tools record a "no" for the provider (and so suspend automatic sharing for the life of the home) and
say nothing about it.

Rule 7: "Revoke and decline replies explain suspension too." ``g6_cloud_revoke`` and ``g6_cloud_grant`` do. The Context
Engine's tools reach the same policy and do not:
- ``g6_knowledge_add(share=True)``: the person accepts indexing and declines the second, sharing dialog.
  ``request_grant`` records the decline (a suspension for the calling client's provider); the tool keeps only
  ``grant['status']`` and answers ``"sharing": "declined"`` with ``ok: true``.
- ``g6_knowledge_revoke``: ``_revoke_sharing`` calls ``cloud_consent.revoke`` for every provider that held a grant for
  the source; the reply is ``"sharing_revoked_for": [...]``.
After either, every repository the calling client's provider was getting automatically needs its own grant, and the
person learns it only from a later refusal. Offline: the Context Engine indexes the tree's synthetic corpus on this
machine and calls no model (``G6_DISABLE_LLM`` is set so none can be built); a temporary home; the dialogs are scripted.
"""
import asyncio
import json
import os

import pytest

os.environ['FASTMCP_ENV_FILE'] = os.devnull
os.environ['FASTMCP_CHECK_FOR_UPDATES'] = 'off'

from g6.core import cloud_consent as policy  # noqa: E402
from g6.core import llm  # noqa: E402
from tests.knowledge.corpus.rig import make, serve  # noqa: E402  (the tree's own synthetic corpus and scratch home)

CLAUDE = 'anthropic:claude_code'
WORDS = 'Automatic sharing with anthropic:claude_code was switched off'


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    made = make(tmp_path, monkeypatch)                      # sets G6_HOME to a folder under tmp_path
    serve(made, monkeypatch)
    return made


def session(steps, share):
    from fastmcp import Client
    from fastmcp.client.elicitation import ElicitResult
    from mcp.types import Implementation
    from g6.mcp import build_server

    async def person(message, response_type, params, context):
        if message.startswith('Index this folder') or share == 'accept':
            return {'value': 'Person'}
        return ElicitResult(action=share)

    async def run():
        async with Client(build_server(), client_info=Implementation(name='claude-code', version='test'),
                          elicitation_handler=person) as client:
            return [(await client.call_tool(tool, arguments, raise_on_error=False)).structured_content
                    for tool, arguments in steps]
    return asyncio.run(run())


def exempt_send(repo):
    with policy.collect_sources() as capture:
        capture.client = (CLAUDE, object())
        capture.client_roots = (repo.parent,)
        policy.client_repository(repo)
        source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic file bytes')
        with policy.admission(CLAUDE, (source,), policy.sha256('payload'), calling_client=True):
            pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def test_control_the_grant_tools_own_decline_reply_says_it(rig):
    reply, = session([('g6_cloud_grant', {'source': 'notes-of-mine', 'provider': CLAUDE})], 'decline')
    assert WORDS in reply['error']


def test_a_declined_sharing_dialog_of_knowledge_add_says_automatic_sharing_is_now_off(rig, tmp_path):
    repo = tmp_path / 'workspace' / 'repository'
    repo.mkdir(parents=True)
    assert exempt_send(repo) == 'calling_client'
    added, = session([('g6_knowledge_add', {'path': str(rig.folder / 'docs'), 'share': True})], 'decline')
    assert added['result']['sharing'] == 'declined'
    assert [row['provider'] for row in policy.suspensions()] == [CLAUDE]     # control: it did suspend the provider
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        exempt_send(repo)                                                    # ... for an unrelated repository too
    print('reply:', json.dumps(added.get('result'))[:400])
    assert WORDS in json.dumps(added)                                        # observed: not a word of it


def test_a_knowledge_revoke_says_automatic_sharing_is_now_off(rig, tmp_path):
    repo = tmp_path / 'workspace' / 'repository'
    repo.mkdir(parents=True)
    added, = session([('g6_knowledge_add', {'path': str(rig.folder / 'docs'), 'share': True})], 'accept')
    assert added['result']['sharing'] == 'granted'
    assert policy.suspensions() == [] and exempt_send(repo) == 'calling_client'
    revoked, = session([('g6_knowledge_revoke', {'source': added['result']['source']})], 'accept')
    assert revoked['result']['sharing_revoked_for'] == [CLAUDE]
    assert [row['provider'] for row in policy.suspensions()] == [CLAUDE]     # control: it did suspend the provider
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        exempt_send(repo)
    print('reply:', json.dumps(revoked.get('result'))[:400])
    assert WORDS in json.dumps(revoked)                                      # observed: not a word of it
