"""W-2: a revoke that names the project by its own folder name must not answer ``revoked`` and stop nothing.

The T-2 repair looks a relative name up UNDER the server's folder and UNDER each root the client declared. In the
ordinary layout (the client starts the server in the project, and the project is the client's root) the project's own
name is found under neither: ``<project>/<project>`` does not exist. ``g6_cloud_revoke(source='<project>')`` then
records the opaque id only and answers ``{'status': 'revoked', 'source': '<project>', 'sources': ['<project>']}``,
with no word that no folder was matched, and the project is still sent to the calling client's own provider on
``calling_client``. Any of these is acceptable: the revoke refuses; or it stops the send; or its reply says in words
that only an identifier was recorded. Offline: admission only, nothing is sent.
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


@pytest.fixture
def project(tmp_path, monkeypatch):
    folder = tmp_path / ('project-' + uuid4().hex)     # unique: a process-lifetime veto must not meet another test
    folder.mkdir()
    monkeypatch.chdir(folder)                          # the server's folder is the project, and so is the client's root
    return folder


def rooted_send(root):
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        capture.client_roots = (root,)
        policy.client_repository('.')
        source = policy.Source.text(policy.repository_source('.'), 'file', 'synthetic file bytes')
        with policy.admission(OWN, (source,), policy.sha256('payload'), calling_client=True):
            pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def test_control_the_same_revoke_by_dot_stops_the_send(project):
    assert rooted_send(project) == 'calling_client'
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        capture.client_roots = (project,)
        assert policy.revoke('.', OWN)['status'] == 'revoked'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(project)


def test_a_revoke_by_the_projects_own_name_is_refused_or_stops_the_send_or_says_so(project):
    assert rooted_send(project) == 'calling_client'                 # exempt before the "no"
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        capture.client_roots = (project,)
        try:
            reply = policy.revoke(project.name, OWN)                # what g6_cloud_revoke runs
        except (ValueError, llm.LLMError):
            return                                                  # refused loudly: nothing claimed to be revoked
    assert reply['status'] == 'revoked'
    if reply.get('message'):
        return                                                      # words beside the identifiers: the person is told
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(project)                                        # current code: admitted, basis calling_client


def test_the_real_revoke_tool_by_the_projects_own_name(project):
    from fastmcp import Client
    from mcp.types import Implementation
    from g6.mcp import build_server

    server = build_server()

    async def revoke_in_client():
        async with Client(server, roots=[project.as_uri()],
                          client_info=Implementation(name='codex', version='test')) as client:
            return await client.call_tool('g6_cloud_revoke', {'source': project.name, 'provider': OWN},
                                          raise_on_error=False)

    reply = asyncio.run(revoke_in_client()).structured_content
    print('reply:', reply)
    result = reply.get('result') or {}
    if reply.get('ok') is not True or result.get('message'):
        return                                                      # refused, or told in words
    assert result['status'] == 'revoked'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(project)                                        # current code: admitted, basis calling_client
