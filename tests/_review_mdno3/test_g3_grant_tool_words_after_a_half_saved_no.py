"""G-3: after a half-saved "no" (suspension row saved, named row failed), asking the grant tool for that source again
answers with the UNSAVED words: "The revocation could not be saved ... This process will refuse automatic sharing with
P until it ends." The suspension and the withdrawal of every earlier grant were saved and outlast the process (F-4 now
relies on exactly that: no provider memo is kept). The half-saved words exist (``half_saved_words``) and the revoke
reply used them; ``request_grant`` picks ``unsaved_suspension_words`` for any failed exact negative. Offline: scripted
dialog never opens (the reply comes first), a temporary home.
"""
import asyncio
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm
from g6.mcp import cloud_consent as adapter

P = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {})
    monkeypatch.setattr(policy, '_FRESH_GRANTS', {})
    monkeypatch.chdir(tmp_path)


def failing(monkeypatch, which):
    append = policy._append

    def write(ledger, kind, body):
        if kind == 'revoke' and (which == 'all' or body['source'] != policy.SUSPENSION_SOURCE):
            raise OSError('synthetic write failure')
        return append(ledger, kind, body)
    monkeypatch.setattr(policy, '_append', write)
    return lambda: monkeypatch.setattr(policy, '_append', append)


def ask(source):
    async def never(*args, **kwargs):
        raise AssertionError('no dialog expected')
    return asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), source, P))


def revoke(source):
    try:
        policy.revoke(source, P)
    except llm.LLMError:
        pass


def test_control_after_an_unsaved_no_the_unsaved_words_are_true(monkeypatch):
    restore = failing(monkeypatch, 'all')
    revoke('named-source')
    restore()
    assert policy.suspensions() == []
    reply = ask('named-source')
    assert reply['message'] == policy.unsaved_suspension_words(P, 'revocation')


def test_after_a_half_saved_no_the_grant_tool_does_not_say_the_no_could_not_be_saved(monkeypatch):
    restore = failing(monkeypatch, 'named')
    revoke('named-source')
    restore()
    assert [row['provider'] for row in policy.suspensions()] == [P]     # control: the suspension is saved
    assert not policy.unsaved_suspension(P)                             # control: F-4, no provider memo
    reply = ask('named-source')
    print('reply:', reply)
    assert 'until it ends' not in reply['message'].split('by name')[0]  # observed: the unsaved words
