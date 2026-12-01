"""H-1: after a "no" whose suspension row could not be saved (D-2's process veto), an input whose exact grant was made
BEFORE that "no" still goes out on its supplied bytes (basis ``client-supplied``).

After a SAVED "no", the same input's grant reads as withdrawn and rule 6 (ruling S-X) refuses its supplied bytes until
a later exact grant. After an UNSAVED "no" the grant row still reads ``grant`` in the ledger; ``_basis`` skips it (rule
4: the veto refuses earlier grants), skips the exemption (suspended), and then falls through to the supplied-bytes
branch, which admits it. The unsaved reply tells the person "It refuses earlier grants for P too". Offline: admission
only, a temporary home, the write failure is synthetic.
"""
import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

P = 'openai:codex'
S, T = 'synthetic input granted before the no', 'synthetic input never decided'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {})
    monkeypatch.setattr(policy, '_FRESH_GRANTS', {})
    monkeypatch.chdir(tmp_path)


def supplied(text):
    source = policy.input_source(text)
    ref = policy.Source.text(source, 'argument', text)
    with policy.admission(P, (ref,), policy.sha256('payload'), supplied=(source,)):
        pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def plain(text):
    """The same input, not supplied in this request: only a grant can admit it."""
    ref = policy.Source.text(policy.input_source(text), 'argument', text)
    with policy.admission(P, (ref,), policy.sha256('payload')):
        pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def grant(text):
    source = policy.input_source(text)
    assert policy._grant(source, P, policy.preview(source, P)[1], 'person') == 'granted'


def unsaved_no(monkeypatch):
    append = policy._append

    def write(ledger, kind, body):
        if kind == 'revoke':
            raise OSError('synthetic write failure')
        return append(ledger, kind, body)
    monkeypatch.setattr(policy, '_append', write)
    with pytest.raises(llm.LLMError):
        policy.revoke('unrelated', P)
    monkeypatch.setattr(policy, '_append', append)
    assert policy.unsaved_suspension(P) and policy.suspensions() == []


def test_control_after_a_saved_no_the_earlier_granted_inputs_supplied_bytes_are_refused():
    grant(S)
    policy.revoke('unrelated', P)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        supplied(S)


def test_control_after_an_unsaved_no_a_never_decided_input_goes_on_its_supplied_bytes(monkeypatch):
    unsaved_no(monkeypatch)
    assert supplied(T) == 'client-supplied'


def test_control_after_an_unsaved_no_the_earlier_grant_no_longer_admits_by_itself(monkeypatch):
    grant(S)
    assert plain(S) == 'grant'
    unsaved_no(monkeypatch)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        plain(S)


def test_after_an_unsaved_no_the_earlier_granted_inputs_supplied_bytes_are_refused(monkeypatch):
    grant(S)
    unsaved_no(monkeypatch)
    assert 'It refuses earlier grants for openai:codex too' in policy.unsaved_suspension_words(P, 'revocation')
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        print('basis:', supplied(S))                    # observed: 'client-supplied'
