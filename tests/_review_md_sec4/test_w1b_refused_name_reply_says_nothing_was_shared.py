"""W-1 (the reply's words): a revoke whose name G6 refuses must not answer that nothing was shared while the send goes on.

Every name ``source_id`` refuses (the client's own root given as its ``file://`` URI, a path through a link, ``..``,
a ``\\\\?\\`` path) leaves ``g6_cloud_revoke`` with a ``ValueError``; the adapter answers
"[G6_E_CLOUD_CONSENT_STATE] Sharing state is unavailable; this operation could not be completed." and the reply's
repair step (``refusals``: G6_E_CLOUD_CONSENT_STATE) adds "G6 could not read its sharing state, so nothing was shared.
Tell the person." The sharing state was read without trouble; nothing was recorded and nothing is vetoed; the folder is
still sent to the calling client's own provider on ``calling_client``. Acceptable: the send is stopped, or the reply
does not say that nothing was shared. Offline: admission only, nothing is sent.
"""
import asyncio
import json
from uuid import uuid4

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

OWN = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})


def exempt_send_is_admitted(root):
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        capture.client_roots = (root,)
        policy.client_repository(root)
        source = policy.Source.text(policy.repository_source(root), 'file', 'synthetic file bytes')
        try:
            with policy.admission(OWN, (source,), policy.sha256('payload'), calling_client=True):
                return True
        except llm.LLMError:
            return False


@pytest.mark.parametrize('spelling', ['root-uri', 'dot-dot'])
def test_a_refused_name_does_not_answer_that_nothing_was_shared(tmp_path, monkeypatch, spelling):
    from fastmcp import Client
    from mcp.types import Implementation
    from g6.mcp import build_server

    project = tmp_path / ('project-' + uuid4().hex)
    project.mkdir()
    monkeypatch.chdir(project)                       # the server's folder is the project, and so is the client's root
    source = project.as_uri() if spelling == 'root-uri' else '..'
    server = build_server()

    async def revoke_in_client():
        async with Client(server, roots=[project.as_uri()],
                          client_info=Implementation(name='codex', version='test')) as client:
            return await client.call_tool('g6_cloud_revoke', {'source': source, 'provider': OWN}, raise_on_error=False)

    assert exempt_send_is_admitted(project)                          # exempt before the "no"
    reply = asyncio.run(revoke_in_client()).structured_content
    if not exempt_send_is_admitted(project):
        return                                                       # the "no" took effect: any words are true
    assert 'nothing was shared' not in json.dumps(reply), reply.get('repair', {}).get('step')
