"""S-5 and S-6: two ways the exemption is wider than "the caller's own provider" and "this decision".

S-5: with no key-file line, an environment variable alone (``G6_CODEX``) names the program an exempted send starts.
S-6: a recorded revoke of the folder that contains the declared repository does not stop the exemption.
Offline: the launch is stood in and recorded; no real program is started.
"""
import pytest

from g6.core import cloud_consent as policy
from g6.core import consent_callers, host_models, llm


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.delenv('G6_LLM_MODEL', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})


def test_an_environment_named_program_gets_no_ungranted_send_without_the_key_file_line(tmp_path, monkeypatch):
    program = tmp_path / 'named-by-the-environment.exe'
    program.write_bytes(b'')
    monkeypatch.setenv('G6_CODEX', str(program))            # the environment's choice; the key file names nothing
    launched = []
    monkeypatch.setattr(host_models, '_run', lambda argv, *args, **kwargs: launched.append(argv[0]) or (0, '', ''))
    text = 'SYNTHETIC_PRIVATE_ARGUMENT'
    source = policy.Source.text(policy.input_source(text), 'argument', text)
    with policy.collect_sources() as capture:
        capture.client = ('openai:codex', object())
        capture.supplied.add(source.source_id)
        with policy.request_sources((source,)):
            try:
                consent_callers.provider_from_env(env={}).complete('synthetic', text)
            except llm.LLMError:
                pass
    assert launched == [], 'a program named only by the environment was started with ungranted data'
    assert policy.disclosures() == []


def test_a_revoke_of_the_containing_folder_stops_the_exemption(tmp_path):
    provider = 'openai:codex'
    root = tmp_path / 'workspace'
    repo = root / 'repository'
    repo.mkdir(parents=True)
    policy.revoke(str(root), provider)                       # the person's recorded "no" for the whole folder
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (root,)
        policy.client_repository(repo)
        source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic file bytes')
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            policy.refuse_unshared(provider, (source,))
