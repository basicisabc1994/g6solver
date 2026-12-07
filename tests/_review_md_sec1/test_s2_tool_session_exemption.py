"""S-2: the calling-client basis must never stand in for a tool session's repository grant.

Both sessions below are enrolled (key-file provider) and hold every grant except the one for the repository
the session's tools read. Release 1744ed40 refuses both. Offline: the host launch is stood in and must not run.
"""
from contextlib import contextmanager

import pytest

from g6.core import cloud_consent as policy
from g6.core import host_models, llm


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)


def workspace(tmp_path):
    root, where = tmp_path / 'workspace', tmp_path / 'additional'
    repo = root / 'repository'
    repo.mkdir(parents=True)
    where.mkdir()
    return root, repo, where


def test_scout_session_needs_its_repository_grant_for_the_calling_client(tmp_path, monkeypatch):
    from g6.harness.completion_loop import ToolSession
    provider = 'anthropic:claude_code'
    monkeypatch.setattr(llm.key_file, 'read', lambda: {'G6_LLM_PROVIDER': 'claude_code'})   # the session is enrolled
    root, cwd, where = workspace(tmp_path)
    for scope in ('model_inputs', 'agent_environment', policy.repository_source(where)):    # all but cwd
        assert policy._grant(scope, provider, '', 'synthetic attribution') == 'granted'
    sent = []
    files = tmp_path / 'files'
    files.mkdir()

    @contextmanager
    def folders():
        yield tmp_path, files

    monkeypatch.setattr(host_models, '_folders', folders)
    monkeypatch.setattr(host_models, '_environment', lambda *args: {})
    monkeypatch.setattr(ToolSession, 'locate', lambda self: 'fake')
    monkeypatch.setattr(host_models, '_run', lambda *args: sent.append('PRIVATE_SCOUT_READ') or (0, '{}', ''))
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (root,)
        policy.client_repository(cwd)
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            ToolSession().run('synthetic scout request', cwd, where, 1)
    assert sent == []
    assert policy.disclosures() == []


def test_coding_agent_session_needs_its_repository_grant_for_the_calling_client(tmp_path, monkeypatch):
    from g6.agents._runtime.consent import process_admission
    from g6.agents._runtime.model import AgentRefusal
    provider, prompt = 'openai:codex', 'synthetic agent prompt'
    monkeypatch.setattr(llm.key_file, 'read', lambda: {'G6_LLM_PROVIDER': 'codex'})         # the session is enrolled
    root, repo, _ = workspace(tmp_path)
    assert policy._grant('agent_environment', provider, '', 'synthetic attribution') == 'granted'
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (root,)
        policy.client_repository(repo)
        capture.supplied.add(policy.input_source(prompt))
        with pytest.raises(AgentRefusal, match=policy.REQUIRED):
            with process_admission(provider, prompt, repo):
                pytest.fail('a tool session was admitted on the model-send exemption')
    assert not any(row['basis'] == 'calling_client' for sent in policy.disclosures() for row in sent['sources'])
