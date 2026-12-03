"""F-4: a "no" whose suspension row WAS saved, and whose named row then failed (half saved), also sets the provider-wide
unsaved veto. Since D-2 that veto refuses every grant for the provider that this process did not itself record after the
veto. So a grant recorded after the "no" by another G6 process (or an older G6) is refused here until this process ends,
though the "no" is in the ledger and the grant comes after it in ledger order.

The owner's rule: an explicit grant for an exact source made AFTER the "no" lets that source be shared. D-2 makes an
exception only for a "no" that could not be saved. The half-saved reply's words (``half_saved_words``) say that
automatic sharing is off, that earlier grants were withdrawn, and that "this process will refuse that source until it
ends" - nothing about refusing later grants of other sources. The other process is stood in for by appending its grant
row under the lock directly, as the tree's own D-2 test does. Offline: admission only, a temporary home.
"""
import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

OWN = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {})
    monkeypatch.setattr(policy, '_FRESH_GRANTS', {})
    monkeypatch.chdir(tmp_path)


def send(source):
    ref = policy.Source.text(source, 'file', 'synthetic file bytes')
    with policy.admission(OWN, (ref,), policy.sha256('payload')):
        pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def grant_from_another_process(source):
    with policy._locked() as ledger:
        policy._append(ledger, 'grant', {'source': source, 'provider': OWN, 'time': policy._time(),
                                         'attribution_sha256': policy.sha256('synthetic attribution')})


def no(monkeypatch, failing):
    append = policy._append

    def write(ledger, kind, body):
        if kind == 'revoke' and body['source'] == failing:
            raise OSError('synthetic write failure')
        return append(ledger, kind, body)

    with monkeypatch.context() as patch:
        patch.setattr(policy, '_append', write)
        try:
            return policy.revoke('notes', OWN)
        except llm.LLMError as exc:
            return exc


def test_control_a_saved_no_then_another_processes_grant_admits(monkeypatch):
    assert no(monkeypatch, 'nothing-fails')['status'] == 'revoked'
    grant_from_another_process('later-source')
    assert send('later-source') == 'grant'


def test_control_a_no_that_was_not_saved_refuses_another_processes_later_grant_as_d2_rules(monkeypatch):
    assert isinstance(no(monkeypatch, policy.SUSPENSION_SOURCE), llm.LLMError)
    grant_from_another_process('later-source')
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send('later-source')


def test_a_half_saved_no_does_not_refuse_a_grant_recorded_after_it(monkeypatch):
    failed = no(monkeypatch, 'notes')                          # the suspension row is saved, the named row is not
    assert isinstance(failed, policy.NegativeNameUnsaved)
    assert [row['provider'] for row in policy.suspensions()] == [OWN]       # the "no" is in the ledger
    grant_from_another_process('later-source')                  # after it, in ledger order
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send('notes')                                            # the half-saved name stays vetoed, as its words say
    print('unsaved suspension memo:', policy.unsaved_suspension(OWN))
    assert send('later-source') == 'grant'                      # observed: refused (D-2's fresh-grant exception)
