"""W-3: a revoke whose provider is not a provider id must not answer ``revoked`` while the client's own send goes on.

``g6_cloud_grant`` refuses a provider outside ``_PROVIDER`` (``status: invalid``). ``g6_cloud_revoke`` takes any text:
``provider='codex'`` (the key file's own name for it, ``G6_LLM_PROVIDER=codex``), ``'openai'`` or ``'OPENAI:CODEX'``
is written as a revoke row for a recipient that does not exist, and the reply is ``{'status': 'revoked', ...,
'message': 'A folder of that name was recorded too.'}``. In the release that left nothing going out unless a grant
existed. With the exemption the repository is still sent to ``openai:codex`` on ``calling_client``. Acceptable: the
revoke refuses (as the grant does), or it stops the send. Offline: admission only, nothing is sent.
"""
import asyncio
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


def rooted_send(root, repo):
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        capture.client_roots = (root,)
        policy.client_repository(repo)
        source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic file bytes')
        with policy.admission(OWN, (source,), policy.sha256('payload'), calling_client=True):
            pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def revoke_over_mcp(root, source, provider):
    from fastmcp import Client
    from mcp.types import Implementation
    from g6.mcp import build_server

    server = build_server()

    async def run():
        async with Client(server, roots=[root.as_uri()],
                          client_info=Implementation(name='codex', version='test')) as client:
            return await client.call_tool('g6_cloud_revoke', {'source': source, 'provider': provider},
                                          raise_on_error=False)
    return asyncio.run(run()).structured_content


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / 'workspace'
    root.mkdir()
    monkeypatch.chdir(root)                          # the server's folder is the client's root
    return root


def repository(root):
    name = 'repository-' + uuid4().hex               # unique: a process-lifetime veto must not meet another test
    (root / name).mkdir()
    return name


def test_control_the_revoke_for_the_real_provider_id_stops_the_send(workspace):
    name = repository(workspace)
    assert rooted_send(workspace, workspace / name) == 'calling_client'
    assert revoke_over_mcp(workspace, name, OWN)['result']['status'] == 'revoked'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(workspace, workspace / name)


@pytest.mark.parametrize('provider', ['codex', 'openai', 'OPENAI:CODEX'])
def test_a_revoke_for_a_name_that_is_no_provider_is_refused_or_stops_the_send(workspace, provider):
    name = repository(workspace)
    assert rooted_send(workspace, workspace / name) == 'calling_client'     # exempt before the "no"
    reply = revoke_over_mcp(workspace, name, provider)
    if reply.get('ok') is not True or (reply.get('result') or {}).get('status') != 'revoked':
        return                                                              # refused: nothing claimed to be revoked
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(workspace, workspace / name)                            # current code: admitted, calling_client
