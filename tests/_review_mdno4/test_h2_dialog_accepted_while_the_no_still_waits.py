"""H-2: the grant tool answers ``granted`` for a grant that the "no" waiting for the consent lock then withdraws.

F-5 opens the dialog while a "no" for P is counted (it waits for the lock, behind a send that is out). If the person
accepts BEFORE the waiting "no" lands, ``_grant`` compares only revisions, appends the grant, and the tool answers
``granted``. The waiting "no" then lands after it in ledger order and withdraws that grant: the source the person was
just told is shared is refused. This is the same window F-5 closed for preview ("the grant tool no longer answers
``granted`` while a 'no' waits"), reached through the dialog instead. Fail closed: nothing is sent; the reply is wrong.
Review 3's G-1 node covers the other order (the "no" lands while the dialog is open) and is the control here.
Offline: admission only, scripted dialogs, a temporary home.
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


def send(source):
    with policy.admission(P, (policy.Source.text(source, 'file', 'synthetic file bytes'),), policy.sha256('payload')):
        pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def pending():
    policy._NEGATIVES_IN_PROGRESS[(policy._negative_home(), P)] = 1


def the_waiting_no_lands():
    policy._NEGATIVES_IN_PROGRESS.clear()
    policy.revoke('unrelated', P)


def accepts(monkeypatch, *, no_lands_first):
    async def person(*args, **kwargs):
        if no_lands_first:
            the_waiting_no_lands()
        return Consent('accepted', 'Person')
    monkeypatch.setattr(adapter, 'request_consent', person)


@pytest.mark.parametrize('earlier', [True, False], ids=['earlier-grant', 'never-decided'])
def test_control_the_no_lands_while_the_dialog_is_open_the_grant_is_recorded_and_admits(monkeypatch, earlier):
    if earlier:
        assert policy._grant('source-s', P, '', 'person') == 'granted'
    pending()
    accepts(monkeypatch, no_lands_first=True)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'source-s', P))
    assert result['status'] == 'granted'
    assert send('source-s') == 'grant'


@pytest.mark.parametrize('earlier', [True, False], ids=['earlier-grant', 'never-decided'])
def test_a_granted_answer_given_while_the_no_waits_is_still_shared_after_that_no_lands(monkeypatch, earlier):
    if earlier:
        assert policy._grant('source-s', P, '', 'person') == 'granted'
    pending()
    accepts(monkeypatch, no_lands_first=False)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'source-s', P))
    # LEAD NOTE 2026-12-02 (ruling H-2): an answer given while a no waits is not recorded and the reply is pending,
    # never granted; after that no lands nothing is shared until the person is asked again.
    assert result['status'] == 'pending', result
    the_waiting_no_lands()                               # the no that was counted before the dialog opened
    with pytest.raises(llm.LLMError):
        send('source-s')
