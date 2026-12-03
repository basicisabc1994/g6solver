"""T-1: a revocation that could not be written must still stop the calling client's own exempted send.

Repair 1 gave the process-lifetime veto to one caller only: the dialog's decline (``mcp.cloud_consent.request_grant``).
``g6_cloud_revoke`` is the only way a person can say "no" to a source the exemption already covers (no dialog is ever
opened for it), and when its write fails (on Windows the consent mutex gives up after ten seconds while another G6
process holds it through a send) the reply is "no sharing was authorized", nothing is remembered, and the next send to
the caller's own provider is admitted on ``calling_client``. Offline: admission only, nothing is sent.
"""
import asyncio
from uuid import uuid4

import pytest
from mcp.types import Implementation

from g6.core import cloud_consent as policy
from g6.core import llm

PROVIDER = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})


def supplied_source():
    text = 'SYNTHETIC_PRIVATE_ARGUMENT ' + uuid4().hex      # unique: a process-lifetime veto must not meet another test
    return policy.Source.text(policy.input_source(text), 'argument', text)


def revoke_over_mcp(source):
    from fastmcp import Client
    from g6.mcp import build_server
    server = build_server()

    async def run():
        async with Client(server, client_info=Implementation(name='codex', version='test')) as client:
            return await client.call_tool('g6_cloud_revoke', {'source': source.source_id, 'provider': PROVIDER},
                                          raise_on_error=False)
    return asyncio.run(run())


def own_provider_send(source):
    with policy.collect_sources() as capture:
        capture.client = (PROVIDER, object())
        capture.supplied.add(source.source_id)
        with policy.admission(PROVIDER, (source,), policy.sha256('payload'), calling_client=True):
            pass


def test_control_a_written_revoke_stops_the_exempted_send():
    source = supplied_source()
    revoke_over_mcp(source)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        own_provider_send(source)
    assert policy.disclosures() == []


def test_a_revoke_that_fails_to_persist_still_stops_the_exempted_send(monkeypatch):
    source = supplied_source()
    written = policy._append

    def revoke_cannot_be_written(ledger, kind, body):
        if kind == 'revoke':
            raise llm.LLMError(f'{policy.STATE_UNAVAILABLE}: sharing state could not be written; nothing was sent')
        return written(ledger, kind, body)

    monkeypatch.setattr(policy, '_append', revoke_cannot_be_written)
    revoke_over_mcp(source)                                  # the person's "no"; its write fails
    assert policy.preview(source.source_id, PROVIDER) == (False, '')     # nothing is on record
    with pytest.raises(llm.LLMError):
        own_provider_send(source)                            # current code: admitted, basis calling_client
    assert policy.disclosures() == []
