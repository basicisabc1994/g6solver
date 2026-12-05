"""N-2: a revoke of a GRANTED source that could not be saved must still stop that source in this process.

Rule 4: a failed negative leaves a process veto "keyed by ledger folder and provider, or provider alone if the folder is
unknown". ``_record_negative.veto`` stores the provider-wide suspension AND the named scope under the folder it knew at
that moment (``home``, None when ``_negative_home`` raised). ``unsaved_suspension`` reads the provider-alone fallback;
``unsaved_negative`` (what ``_basis`` asks for the exact source, through ``unsaved_decline``) reads only the key of the
folder as it is NOW. So when the folder could not be determined at the moment of the "no", the exact veto is stored under
a key nobody reads: the source the person just revoked goes on being sent on its old grant, in the same process, while
the reply says the revocation could not be saved. At the base (523a7788) the exact veto was keyed by source and provider
alone and held whatever failed. Offline: admission only; a temporary home.
"""
import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

OWN = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)       # admission only: no backend is built in this file
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})


def tools():
    from g6.mcp import cloud_consent as adapter
    found = {}

    class Server:
        def tool(self):
            return lambda fn: found.setdefault(fn.__name__, fn)

    adapter.register(Server(), object)
    return found


def granted_send(scope, provider=OWN):
    """A send of a source that has no exemption at all (no client capture): only its recorded grant can admit it."""
    source = policy.Source.text(scope, 'record', 'synthetic record')
    with policy.admission(provider, (source,), policy.sha256('payload')):
        pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def fail(*args, **kwargs):
    raise OSError('synthetic: the folder of the sharing state cannot be determined')


@pytest.mark.parametrize('failure', ['_take', '_append', '_open'])
def test_control_a_failed_revoke_of_a_granted_source_vetoes_it_when_the_folder_is_known(monkeypatch, failure):
    scope = 'notes-' + failure.strip('_')
    assert policy._grant(scope, OWN, '', 'synthetic attribution') == 'granted'
    assert granted_send(scope) == 'grant'
    with monkeypatch.context() as patch:
        patch.setattr(policy, failure, fail)
        reply = tools()['g6_cloud_revoke'](scope, OWN)
    assert reply['error'].startswith('[G6_E_CLOUD_CONSENT_STATE] The revocation could not be saved.')
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        granted_send(scope)


def test_a_failed_revoke_of_a_granted_source_vetoes_it_when_the_folder_is_unknown(monkeypatch):
    scope = 'notes-unknown-folder'
    assert policy._grant(scope, OWN, '', 'synthetic attribution') == 'granted'
    assert granted_send(scope) == 'grant'
    with monkeypatch.context() as patch:
        patch.setattr(policy, 'ledger_path', fail)          # the failure the tree's own rule-4 test uses for this case
        reply = tools()['g6_cloud_revoke'](scope, OWN)
    assert reply['error'].startswith('[G6_E_CLOUD_CONSENT_STATE] The revocation could not be saved.')
    assert policy.unsaved_suspension(OWN) == 'revocation'   # the provider-wide half of the veto did fall back
    before = policy.disclosures()
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        granted_send(scope)                                  # observed: admitted, basis grant
    assert policy.disclosures() == before
