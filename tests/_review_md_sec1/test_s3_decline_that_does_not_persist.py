"""S-3: a person's decline that could not be written must still stop the send it was asked about.

The dialog's decline is recorded as a revoke. When that write fails (on Windows the consent mutex gives up after
ten seconds while another G6 process holds it through a send), nothing is on record, and the calling-client
exemption admits the very next send. Offline: admission only.
"""
import asyncio
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})


def test_a_decline_that_fails_to_persist_still_stops_the_send(monkeypatch):
    from g6.mcp import cloud_consent as adapter
    from g6.mcp.consent import Consent

    provider, text = 'openai:codex', 'SYNTHETIC_PRIVATE_ARGUMENT'
    source = policy.Source.text(policy.input_source(text), 'argument', text)

    async def decline(*args, **kwargs):
        return Consent('declined')

    written = policy._append

    def revoke_cannot_be_written(ledger, kind, body):
        if kind == 'revoke':
            raise llm.LLMError(f'{policy.STATE_UNAVAILABLE}: sharing state could not be written; nothing was sent')
        return written(ledger, kind, body)

    monkeypatch.setattr(adapter, 'request_consent', decline)
    monkeypatch.setattr(policy, '_append', revoke_cannot_be_written)
    session = object()
    with policy.collect_sources() as capture:
        capture.client = (provider, session)
        capture.supplied.add(source.source_id)
        try:
            reply = asyncio.run(adapter.request_grant(SimpleNamespace(session=session), source.source_id, provider))
        except llm.LLMError:
            reply = {'status': 'unavailable'}
        assert reply['status'] != 'granted'
        with pytest.raises(llm.LLMError):
            with policy.admission(provider, (source,), policy.sha256('payload')):
                pytest.fail('sent to the provider the person had just declined')
    assert policy.disclosures() == []
