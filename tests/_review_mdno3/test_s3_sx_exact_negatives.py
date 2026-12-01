"""Ruling S-X at c07e307a: a withdrawn exact grant is a negative for that input only, and a later exact grant of that
input lifts it. Attacks: another input, another provider, a second "no", a re-grant of one input after a "no" that
withdrew two, and the listing and revision surfaces that read the read-only ``withdrawn`` marker. Offline: admission
only, a temporary home.
"""
import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

P, Q = 'openai:codex', 'anthropic:claude_code'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {})
    monkeypatch.setattr(policy, '_FRESH_GRANTS', {})
    monkeypatch.chdir(tmp_path)


def supplied(text, provider=P):
    source = policy.input_source(text)
    ref = policy.Source.text(source, 'argument', text)
    with policy.admission(provider, (ref,), policy.sha256('payload'), supplied=(source,)):
        pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def grant(source, provider=P):
    assert policy._grant(source, provider, policy.preview(source, provider)[1], 'person') == 'granted'


S, T = 'synthetic input s', 'synthetic input t'


def test_control_a_never_decided_input_goes_on_its_supplied_bytes_before_any_no():
    assert supplied(S) == 'client-supplied'


def test_a_withdrawn_grant_of_one_input_never_refuses_another_never_decided_input():
    grant(policy.input_source(S))
    policy.revoke('unrelated', P)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        supplied(S)
    assert supplied(T) == 'client-supplied'


def test_a_withdrawn_grant_for_one_provider_never_refuses_the_same_input_for_another_provider():
    grant(policy.input_source(S))
    policy.revoke('unrelated', P)
    assert supplied(S, Q) == 'client-supplied'


def test_a_later_exact_grant_lifts_its_own_input_only():
    grant(policy.input_source(S))
    grant(policy.input_source(T))
    policy.revoke('unrelated', P)
    grant(policy.input_source(S))
    assert supplied(S) == 'grant'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        supplied(T)


def test_a_second_no_withdraws_the_regrant_again_and_a_third_grant_lifts_it_again():
    source = policy.input_source(S)
    grant(source)
    policy.revoke('unrelated', P)
    grant(source)
    policy.revoke('other-unrelated', P)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        supplied(S)
    grant(source)
    assert supplied(S) == 'grant'


def test_the_withdrawn_marker_never_reaches_the_grants_listing_or_a_ledger_row():
    grant(policy.input_source(S))
    # repair 2 (2026-12-02): pin against the revision captured before the no (F2)
    granted_revision = policy._written()[policy.input_source(S), P]['entry_sha256']
    policy.revoke('unrelated', P)
    assert all(row['source'] != policy.input_source(S) for row in policy.grants())
    text = policy.ledger_path().read_text(encoding='utf-8')
    assert 'withdrawn' not in text
    # LEAD NOTE 2026-12-01 (G-1): a withdrawn row keeps its own revision, so a grant accepted after a "no" is recorded.
    source = policy.input_source(S)
    assert policy.preview(source, P) == (False, granted_revision)


def test_a_cloud_unknown_requester_reply_is_not_refused_by_a_named_providers_withdrawal():
    """The withdrawal is per provider: a ``cloud:unknown`` row-is-None check sees no marker for an input whose grant
    for a named provider was withdrawn."""
    grant(policy.input_source(S))
    policy.revoke('unrelated', P)
    decisions = policy._written()
    assert (policy.input_source(S), 'cloud:unknown') not in decisions
