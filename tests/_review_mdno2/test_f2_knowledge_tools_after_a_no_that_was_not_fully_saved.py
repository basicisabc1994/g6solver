"""F-2 (N-7 partly open): the knowledge tools carry the "no" words only when every write of the "no" succeeded.

``g6_knowledge_add(share=True)`` sets its note only when the sharing dialog's result has the code
``G6_E_CLOUD_CONSENT_REQUIRED``. When the person declines and the decline is half saved (the suspension row is written,
which withdraws every earlier grant for the provider, and the named row fails), or not saved at all (the process veto
then refuses every earlier grant for the provider), ``request_grant`` answers with ``G6_E_CLOUD_CONSENT_STATE`` and the
knowledge tool drops its words: the reply is ``ok: true``, ``"sharing": "declined"``, and says nothing about the
suspension, the withdrawal or the process veto. The grant tool's own reply in the same cases does say it (control).

``g6_knowledge_revoke``: ``_revoke_sharing`` stops at the first provider whose revoke raises and swallows the error, so a
provider whose suspension and withdrawal were recorded (half saved) is missing from ``sharing_revoked_for`` and from the
note, and the providers after it keep their grant of the source.

Offline: the Context Engine indexes the tree's synthetic corpus on this machine and calls no model (``G6_DISABLE_LLM``
is set so none can be built); a temporary home; the dialogs are scripted.
"""
import asyncio
import json
import os

import pytest

os.environ['FASTMCP_ENV_FILE'] = os.devnull
os.environ['FASTMCP_CHECK_FOR_UPDATES'] = 'off'

from g6.core import cloud_consent as policy  # noqa: E402
from g6.core import llm  # noqa: E402
from tests.knowledge.corpus.rig import make, serve  # noqa: E402

CLAUDE = 'anthropic:claude_code'
CODEX = 'openai:codex'
WITHDRAWN = 'Every earlier grant for anthropic:claude_code was withdrawn too.'
UNSAVED = 'This process will refuse automatic sharing with anthropic:claude_code until it ends.'


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {})
    monkeypatch.setattr(policy, '_FRESH_GRANTS', {})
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


def failing(monkeypatch, which, provider=CLAUDE):
    """``which``: 'named' fails only the named revoke row (half saved); 'all' fails the suspension row too."""
    append = policy._append

    def write(ledger, kind, body):
        if kind == 'revoke' and body['provider'] == provider and (
                which == 'all' or body['source'] != policy.SUSPENSION_SOURCE):
            raise OSError('synthetic write failure')
        return append(ledger, kind, body)
    monkeypatch.setattr(policy, '_append', write)


@pytest.mark.parametrize('which', ['named', 'all'])
def test_control_the_grant_tools_own_reply_says_it(rig, monkeypatch, which):
    failing(monkeypatch, which)
    reply, = session([('g6_cloud_grant', {'source': 'notes-of-mine', 'provider': CLAUDE})], 'decline')
    assert (WITHDRAWN if which == 'named' else UNSAVED) in reply['error']


@pytest.mark.parametrize('which', ['named', 'all'])
def test_a_declined_sharing_dialog_of_knowledge_add_that_was_not_fully_saved_says_what_the_no_did(rig, monkeypatch,
                                                                                                 which):
    assert policy._grant('earlier-source', CLAUDE, '', 'synthetic attribution') == 'granted'
    failing(monkeypatch, which)
    added, = session([('g6_knowledge_add', {'path': str(rig.folder / 'docs'), 'share': True})], 'decline')
    assert added['ok'] is True and added['result']['sharing'] == 'declined'
    assert not policy.preview('earlier-source', CLAUDE)[0]           # control: the earlier grant is refused now
    if which == 'named':
        assert [row['provider'] for row in policy.suspensions()] == [CLAUDE]   # control: the suspension is recorded
    text = json.dumps(added)
    print('reply:', text[:600])
    assert (WITHDRAWN if which == 'named' else UNSAVED) in text      # observed: not a word of it


def test_control_a_knowledge_revoke_whose_writes_all_succeed_names_every_provider(rig):
    added, = session([('g6_knowledge_add', {'path': str(rig.folder / 'docs'), 'share': True})], 'accept')
    from g6._context_engine._scope import consent_scope
    scope = consent_scope(added['result']['source'])
    assert policy._grant(scope, CODEX, '', 'synthetic attribution') == 'granted'
    revoked, = session([('g6_knowledge_revoke', {'source': added['result']['source']})], 'accept')
    assert revoked['result']['sharing_revoked_for'] == sorted([CLAUDE, CODEX])


def test_a_knowledge_revoke_names_a_provider_whose_no_was_recorded_and_revokes_the_rest(rig, monkeypatch):
    added, = session([('g6_knowledge_add', {'path': str(rig.folder / 'docs'), 'share': True})], 'accept')
    from g6._context_engine._scope import consent_scope
    scope = consent_scope(added['result']['source'])
    assert policy._grant(scope, CODEX, '', 'synthetic attribution') == 'granted'
    failing(monkeypatch, 'named', CLAUDE)                     # the first provider's "no" is half saved
    revoked, = session([('g6_knowledge_revoke', {'source': added['result']['source']})], 'accept')
    # LEAD NOTE 2026-12-01 (ruling F-2): the revoke goes on past the half-saved first "no", so every provider's "no"
    # is recorded and both are suspended.
    assert sorted(row['provider'] for row in policy.suspensions()) == sorted([CLAUDE, CODEX])
    print('reply:', json.dumps(revoked)[:600])
    print('grants left:', policy.grants())
    assert CLAUDE in revoked['result']['sharing_revoked_for']  # observed: [] - the recorded "no" is not reported
    assert not policy.preview(scope, CODEX)[0]                 # the reply's promise: every grant for it is revoked
