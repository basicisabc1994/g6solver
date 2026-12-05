"""G-1: F-5's dialog, opened while a "no" waits, is answered after that "no" lands; the person's acceptance is dropped
as ``stale`` and the grant tool tells the agent "The person did not grant sharing".

F-5 made ``_decision`` refuse an old grant while a "no" for its provider is counted, keeping the old grant's revision
"so the dialog opens". The waiting "no" then lands while the dialog is open: its suspension row withdraws the old grant,
and ``_decision`` now answers ``(False, '')`` for a withdrawn row. The person accepts, ``_grant`` compares the dialog's
revision (the old grant's entry hash) with ``''`` and returns ``stale``. The person's explicit grant, made after the
"no" (the owner's rule says such a grant shares that source again), is not recorded, and the reply says the person
did not grant. Fail-closed: nothing is sent. Offline: admission only, scripted dialogs, a temporary home.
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


def dialog(monkeypatch, *, no_lands):
    """The person sees the dialog; while it is open the waiting "no" (counted before the call) lands; they accept."""
    async def person(*args, **kwargs):
        policy._NEGATIVES_IN_PROGRESS.clear()       # the waiting no takes the lock now ...
        if no_lands:
            policy.revoke('unrelated', P)           # ... and records its rows (it counts itself again meanwhile)
        return Consent('accepted', 'Person')
    monkeypatch.setattr(adapter, 'request_consent', person)


def pending():
    policy._NEGATIVES_IN_PROGRESS[(policy._negative_home(), P)] = 1


def test_control_no_no_lands_during_the_dialog_the_acceptance_is_recorded(monkeypatch):
    assert policy._grant('earlier', P, '', 'person') == 'granted'
    pending()
    dialog(monkeypatch, no_lands=False)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'earlier', P))
    assert result['status'] == 'granted'
    assert send('earlier') == 'grant'


def test_control_a_dialog_for_a_never_decided_source_accepted_after_a_no_lands_is_recorded(monkeypatch):
    pending()
    dialog(monkeypatch, no_lands=True)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'fresh', P))
    assert result['status'] == 'granted'
    assert send('fresh') == 'grant'


def test_an_acceptance_given_after_the_waiting_no_landed_is_recorded(monkeypatch):
    assert policy._grant('earlier', P, '', 'person') == 'granted'
    pending()
    dialog(monkeypatch, no_lands=True)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'earlier', P))
    print('result:', result)
    assert [row['provider'] for row in policy.suspensions()] == [P]   # control: the no landed during the dialog
    assert result['status'] == 'granted'                              # observed: 'stale'


def test_the_grant_tool_never_says_the_person_did_not_grant_when_they_accepted(monkeypatch):
    assert policy._grant('earlier', P, '', 'person') == 'granted'
    pending()
    dialog(monkeypatch, no_lands=True)
    reply = asyncio.run(tools()['g6_cloud_grant']('earlier', P, SimpleNamespace(session=object())))
    print('reply:', reply)
    assert 'did not grant' not in str(reply)                          # observed: "The person did not grant sharing"
