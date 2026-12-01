"""G-3 at 20abef20, the decline shape: after a declined dialog whose suspension row was saved and whose named row was
not, asking the grant tool for that source again answers with the half-saved words for a DECLINE (mutant A03 fixed the
kind to 'revocation' and survived every named test). Offline: scripted dialogs, a temporary home.
"""
import asyncio
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm
from g6.mcp import cloud_consent as adapter
from g6.mcp.consent import Consent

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


def test_after_a_half_saved_decline_the_grant_tool_gives_the_half_saved_decline_words(monkeypatch):
    append = policy._append

    def write(ledger, kind, body):
        if kind == 'revoke' and body['source'] != policy.SUSPENSION_SOURCE:
            raise OSError('synthetic write failure')
        return append(ledger, kind, body)
    monkeypatch.setattr(policy, '_append', write)

    async def declines(*args, **kwargs):
        return Consent('declined', '')
    monkeypatch.setattr(adapter, 'request_consent', declines)
    first = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'source-s', P))
    assert first['recorded'] and first['message'] == policy.half_saved_words(P, 'decline')
    monkeypatch.setattr(policy, '_append', append)
    assert [row['provider'] for row in policy.suspensions()] == [P]
    again = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'source-s', P))
    assert again['message'] == policy.half_saved_words(P, 'decline')
