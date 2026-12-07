"""N-6: three replies of this change state something about the record that is not what was recorded.

Rule 7: "Words distinguish recorded suspension from a process-local unsaved veto." and the brief's R7: "Words only state
what was recorded."

(a) The suspension row is written first; when only the NAMED row then fails, ``_record_negative`` raises the same
    "could not be saved" error as when nothing was written. The reply says "The revocation could not be saved. This
    process will refuse automatic sharing with <P> until it ends." while the suspension IS in the ledger, is listed by
    the status reply with its time, and lasts for the life of the home. (The named source's own revoke is the part that
    was not saved, and the reply does not say which part.)
(b) The same reply and the refused-name reply ("... Automatic sharing with <P> is now off ...") both carry the fixed
    sentence "The operation was blocked before any state change; no rollback is required." after a state change.
Offline: the revoke tool only; a temporary home.
"""
import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

OWN = 'openai:codex'
UNTIL_IT_ENDS = 'This process will refuse automatic sharing with openai:codex until it ends.'
NO_STATE_CHANGE = 'blocked before any state change'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)       # the revoke tool only: no backend is built in this file
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.chdir(tmp_path)


def tools():
    from g6.mcp import cloud_consent as adapter
    found = {}

    class Server:
        def tool(self):
            return lambda fn: found.setdefault(fn.__name__, fn)

    adapter.register(Server(), object)
    return found


def failing_append(monkeypatch, which):
    """Let every ledger write through except the ``which``-th of this call (1: the suspension, 2: the named row)."""
    append, count = policy._append, []

    def write(ledger, kind, body):
        count.append(body.get('source'))
        if len(count) == which:
            raise llm.LLMError(f'{policy.STATE_UNAVAILABLE}: synthetic write failure')
        return append(ledger, kind, body)

    monkeypatch.setattr(policy, '_append', write)


def test_control_when_nothing_was_written_the_words_describe_a_process_veto(monkeypatch):
    with monkeypatch.context() as patch:
        failing_append(patch, 1)
        reply = tools()['g6_cloud_revoke']('named-thing', OWN)
    # LEAD NOTE 2026-12-01 (D-4): the process also refuses earlier grants, and the words say so.
    assert reply['error'] == ('[G6_E_CLOUD_CONSENT_STATE] The revocation could not be saved. ' + UNTIL_IT_ENDS +
        ' It refuses earlier grants for openai:codex too; a source the person grants again in this process can be'
        ' shared. Tell the person.')
    assert policy.suspensions() == []                       # nothing recorded: the words are what happened
    assert policy.unsaved_suspension(OWN) == 'revocation'


def test_a_reply_does_not_call_a_recorded_suspension_a_veto_that_ends_with_the_process(monkeypatch):
    with monkeypatch.context() as patch:
        failing_append(patch, 2)                            # the suspension row is saved; the named row is not
        reply = tools()['g6_cloud_revoke']('named-thing', OWN)
    recorded = policy.suspensions()
    assert [row['provider'] for row in recorded] == [OWN]   # control: the suspension is recorded, for the home's life
    assert policy.suspension_notice(OWN) == policy.suspension_words(OWN)
    assert policy.preview('named-thing', OWN) == (False, '')            # and the named revoke is what was lost
    print('reply:', reply['error'])
    assert UNTIL_IT_ENDS not in reply['error']              # observed: the reply says exactly this


def test_a_reply_made_after_the_suspension_was_written_does_not_say_no_state_changed():
    reply = tools()['g6_cloud_revoke']('..', OWN)           # a name the resolver refuses; the suspension stands
    # LEAD NOTE 2026-12-01 (N-4, owner ruling): the reply says that earlier grants were withdrawn.
    assert reply['error'] == ('[G6_E_CLOUD_CONSENT_INPUT] The source name was refused. '
                              'Automatic sharing with openai:codex is now off; each source now needs its own grant. '
                              'Every earlier grant for openai:codex was withdrawn too.')
    assert [row['provider'] for row in policy.suspensions()] == [OWN]   # control: state did change
    assert NO_STATE_CHANGE not in str(reply.get('rollback_or_containment'))     # observed: it says so


def test_control_a_refused_provider_changes_no_state_and_says_so():
    reply = tools()['g6_cloud_revoke']('named-thing', 'codex')
    assert reply['error'].startswith('[G6_E_CLOUD_CONSENT_INPUT] Use a provider id of the form ')
    assert not policy.ledger_path().exists()
    assert NO_STATE_CHANGE in reply['rollback_or_containment']
