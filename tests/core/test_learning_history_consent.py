# SPDX-License-Identifier: Apache-2.0
"""The issued learning-history contract applies to its separately registered handler."""
import asyncio
from types import SimpleNamespace

from fastmcp import Client
from mcp.types import Implementation
import pytest

from g6.core import cloud_consent as cloud
from g6.mcp import build_server, learning_history


@pytest.mark.parametrize('revoked', [False, True])
def test_learning_history_keeps_repository_consent(tmp_path, monkeypatch, accepted_cloud_dialog, revoked):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    root = tmp_path / 'project'
    root.mkdir()
    monkeypatch.setattr(learning_history.repo_tests, 'checked_repo', lambda repo: root)
    monkeypatch.setattr(learning_history.history, 'read', lambda root: SimpleNamespace(
        repository='synthetic-root-id', rows=(), retained=(), rejected=0, unavailable=False))
    monkeypatch.setattr(learning_history.history, 'store_path',
                        lambda repository: tmp_path / 'PLANTED_HISTORY_METADATA')
    monkeypatch.setattr(learning_history.history, 'learning_reason', lambda **kwargs: '')
    scope = cloud.repository_source(root)
    if revoked:
        cloud.revoke(scope, 'openai:codex')
    else:
        accepted_cloud_dialog(scope, 'openai:codex', text='synthetic repository')
    # Renew history after the negative: a provider withdrawal must not obscure
    # the exact repository refusal this test challenges.
    accepted_cloud_dialog('completion_history', 'openai:codex', text='synthetic history')

    async def run():
        async with Client(build_server(), client_info=Implementation(name='codex', version='test')) as client:
            return (await client.call_tool('g6_learning_history', {'repo': str(root)})).data

    result = asyncio.run(run())
    assert ('PLANTED_HISTORY_METADATA' in str(result)) is not revoked
    if revoked:
        assert result['cloud_consent_code'] == cloud.REQUIRED
