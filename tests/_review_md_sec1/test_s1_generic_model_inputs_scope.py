"""S-1: the generic ``model_inputs`` scope must still join every model send's sources.

Release 1744ed40: ``model_sources()`` always carried ``model_inputs`` beside the constructed origins, so a
missing grant or a recorded revoke of it stopped every send to that provider. The merge returns it only when
no other origin exists. Offline: admission only, nothing is sent.
"""
import pytest

from g6.core import cloud_consent as policy
from g6.core import llm
from g6.core.consent_declarations import model_sources


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})


def request_source():
    text = 'synthetic request arguments'
    return policy.Source.text(policy.input_source(text), 'producer-declaration', text)


def test_the_generic_scope_joins_constructed_origins():
    with policy.request_sources((request_source(),)):
        assert 'model_inputs' in {ref.source_id for ref in model_sources()}


@pytest.mark.parametrize('provider', ['openai:api', 'openrouter:api', 'anthropic:api'])
def test_another_provider_still_needs_the_generic_grant(provider):
    source = request_source()
    assert policy._grant(source.source_id, provider, '', 'synthetic attribution') == 'granted'
    with policy.collect_sources(), policy.request_sources((source,)):
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            with policy.admission(provider, model_sources(), policy.sha256('payload')):
                pytest.fail('sent to another provider with no grant for model_inputs')
    assert policy.disclosures() == []


@pytest.mark.parametrize('provider', ['openai:api', 'anthropic:claude_code', 'openai:codex'])
def test_a_revoked_generic_scope_stops_the_send_for_every_provider(provider):
    source = request_source()
    assert policy._grant(source.source_id, provider, '', 'synthetic attribution') == 'granted'
    policy.revoke('model_inputs', provider)
    with policy.collect_sources() as capture:
        capture.client = (provider, object())          # for the two hosts: the caller's own provider
        capture.supplied.add(source.source_id)
        with policy.request_sources((source,)):
            with pytest.raises(llm.LLMError, match=policy.REQUIRED):
                policy.refuse_unshared(provider, model_sources())
            with pytest.raises(llm.LLMError, match=policy.REQUIRED):
                with policy.admission(provider, model_sources(), policy.sha256('payload')):
                    pytest.fail('a recorded revoke of model_inputs did not stop the send')
    assert policy.disclosures() == []
