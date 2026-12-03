"""Extra offline coverage of F1's provider and home scoping."""
from pathlib import Path

import pytest

from g6.core import cloud_consent as policy, llm
from tests._review_mdnofu2.test_fallback_veto import state  # noqa: F401

P, Q = 'openai:codex', 'anthropic:claude_code'


@pytest.mark.parametrize('unknown', [False, True], ids=['known-home', 'all-homes'])
def test_memo_veto_invalidates_only_its_provider_and_required_homes(monkeypatch, unknown):
    homes = [Path.cwd() / name for name in ('one', 'two')]
    text = 'synthetic source regranted under each veto'
    scope = policy.input_source(text)
    for home in homes:
        monkeypatch.setenv('G6_HOME', str(home))
        for provider in (P, Q):
            policy.unsaved_suspension(provider, remember='decline')
            assert policy._grant(scope, provider, '', 'person') == 'granted'
            assert policy.is_granted(scope, provider)
    monkeypatch.setenv('G6_HOME', str(homes[0]))
    with monkeypatch.context() as patch:
        if unknown:
            def unavailable():
                raise OSError('synthetic unknown home')
            patch.setattr(policy, '_negative_home', unavailable)
        policy.unsaved_suspension(P, remember='decline')
    for index, home in enumerate(homes):
        monkeypatch.setenv('G6_HOME', str(home))
        expected = not unknown and index == 1
        assert policy.is_granted(scope, P) is expected
        assert policy.is_granted(scope, Q)
        ref = policy.Source.text(scope, 'argument', text)
        if not expected:
            with pytest.raises(llm.LLMError, match=policy.REQUIRED):
                with policy.admission(P, (ref,), policy.sha256(text), supplied=(scope,)):
                    pytest.fail('vetoed bytes admitted')
        else:
            with policy.admission(P, (ref,), policy.sha256(text), supplied=(scope,)):
                pass
