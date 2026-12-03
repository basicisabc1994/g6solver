"""G-1 at 20abef20: a withdrawn row keeps its own revision. Attacks on the revision: an exact revoke during the dialog,
a re-grant by another dialog, a second "no" during a dialog opened after the first, a dialog opened under an unsaved
veto, and the reply for a dialog that is still made stale.

The passing nodes are the soundness checks. The one failing node (H-3) is the words of the ``stale`` answer, which
review 3's G-1 offered as an alternative and which remain for the stale cases G-1 keeps: the person accepted, nothing
was recorded, and the grant tool says "The person did not grant sharing". Offline: scripted dialogs, a temporary home.
"""
import asyncio
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm
from g6.mcp import cloud_consent as adapter
from g6.mcp.consent import Consent

P = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {})
    monkeypatch.setattr(policy, '_FRESH_GRANTS', {})
    monkeypatch.chdir(tmp_path)


def tools():
    found = {}

    class Server:
        def tool(self):
            return lambda fn: found.setdefault(fn.__name__, fn)
    adapter.register(Server(), object)
    return found


def send(source):
    with policy.admission(P, (policy.Source.text(source, 'file', 'synthetic file bytes'),), policy.sha256('payload')):
        pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def during_dialog(monkeypatch, step):
    async def person(*args, **kwargs):
        step()
        return Consent('accepted', 'Person')
    monkeypatch.setattr(adapter, 'request_consent', person)


def ask(source='source-s'):
    return asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), source, P))


def granted_then_withdrawn():
    assert policy._grant('source-s', P, '', 'person') == 'granted'
    held = policy._written()['source-s', P]['entry_sha256']
    policy.revoke('unrelated', P)
    assert policy.preview('source-s', P) == (False, held)            # G-1: the withdrawn row keeps its revision
    return held


def test_an_exact_revoke_of_the_source_during_the_dialog_still_makes_it_stale(monkeypatch):
    granted_then_withdrawn()
    during_dialog(monkeypatch, lambda: policy.revoke('source-s', P))
    assert ask()['status'] == 'stale'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send('source-s')


def test_a_regrant_by_another_dialog_makes_the_first_dialog_stale_and_keeps_one_grant(monkeypatch):
    held = granted_then_withdrawn()
    during_dialog(monkeypatch, lambda: policy._grant('source-s', P, held, 'person, other dialog'))
    assert ask()['status'] == 'stale'
    assert send('source-s') == 'grant'
    assert sum(1 for row in policy.grants() if row['source'] == 'source-s') == 1


def test_a_second_no_landing_during_a_dialog_opened_after_the_first_no_is_followed_by_the_acceptance(monkeypatch):
    """Answers the lead's question: a dialog opened before a later "no" and accepted after it lands is recorded after
    it in ledger order; nothing in the code knows the moment of acceptance (see the report)."""
    granted_then_withdrawn()
    during_dialog(monkeypatch, lambda: policy.revoke('other-unrelated', P))
    assert ask()['status'] == 'granted'
    assert send('source-s') == 'grant'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send('never-granted')


def test_a_dialog_opened_under_an_unsaved_veto_and_accepted_after_a_saved_no_lands_is_recorded_and_admits(monkeypatch):
    assert policy._grant('source-s', P, '', 'person') == 'granted'
    held = policy._written()['source-s', P]['entry_sha256']
    policy.unsaved_suspension(P, remember='revocation')               # a failed no's process veto (D-2)
    assert policy.preview('source-s', P) == (False, held)
    during_dialog(monkeypatch, lambda: policy.revoke('unrelated', P))
    assert ask()['status'] == 'granted'
    assert send('source-s') == 'grant'                                # fresh in this process, after both nos


def test_a_withdrawn_row_never_reads_as_granted_anywhere():
    granted_then_withdrawn()
    assert not policy.is_granted('source-s', P)
    assert all(row['source'] != 'source-s' for row in policy.grants())
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send('source-s')


def test_the_grant_tool_does_not_say_the_person_did_not_grant_when_they_accepted_a_dialog_made_stale(monkeypatch):
    granted_then_withdrawn()
    during_dialog(monkeypatch, lambda: policy.revoke('source-s', P))
    reply = asyncio.run(tools()['g6_cloud_grant']('source-s', P, SimpleNamespace(session=object())))
    print('reply:', reply)
    assert 'did not grant' not in str(reply)                          # observed: "The person did not grant sharing"
