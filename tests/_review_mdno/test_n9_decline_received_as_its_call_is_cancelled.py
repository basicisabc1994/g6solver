"""N-9: a decline G6 has already received is dropped when its tool call is cancelled before the write starts.

``request_grant`` learns the person's answer (``consent.status == 'declined'``) and only then awaits
``anyio.to_thread.run_sync(policy._decline, ...)``. ``run_sync`` begins with a checkpoint, so a cancellation of the
call that is pending at that moment (the client withdrew the tool call as the person answered; MCP allows a
``notifications/cancelled`` for any request in flight) is raised there: the worker thread never starts, nothing is
written, no veto is set, and no code path remembers that the answer was "no". The exemption goes on. The rule's own
words are that the suspension is recorded first, before anything that can fail; here a cancellation point sits between
receiving the "no" and recording anything. (A revoke is different: its body runs in a thread that is abandoned, not
stopped, on cancel, so it still lands.) Offline: admission only; the dialog is a stub that answers "decline"; a
temporary home.
"""
from types import SimpleNamespace

import anyio
import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

OWN = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    from g6.mcp import repair
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)       # admission only: no backend is built in this file
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_LOCAL_CONSENT', {})
    monkeypatch.setattr(repair, '_LOCAL', policy._LOCAL_CONSENT)
    monkeypatch.chdir(tmp_path)


def rooted_send(repo):
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        capture.client_roots = (repo.parent,)
        policy.client_repository(repo)
        source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic file bytes')
        with policy.admission(OWN, (source,), policy.sha256('payload'), calling_client=True):
            pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def declined_dialog(monkeypatch, *, cancelled_as_it_answers):
    """Run the grant tool's dialog path; the person declines. Returns what the call returned (None if cancelled)."""
    from g6.mcp import cloud_consent as adapter
    from g6.mcp.consent import Consent

    async def main():
        with anyio.CancelScope() as call:
            async def decline(*args, **kwargs):
                if cancelled_as_it_answers:
                    call.cancel()                 # the client withdraws the tool call as the answer arrives
                return Consent('declined')        # ... and the answer G6 received is "no"

            monkeypatch.setattr(adapter, 'request_consent', decline)
            return await adapter.request_grant(SimpleNamespace(session=object()), 'unrelated-name', OWN)
        return None

    return anyio.run(main)


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / 'workspace' / 'repository'
    folder.mkdir(parents=True)
    return folder


def test_control_a_decline_whose_call_is_not_cancelled_is_recorded(monkeypatch, repo):
    assert rooted_send(repo) == 'calling_client'
    assert declined_dialog(monkeypatch, cancelled_as_it_answers=False)['status'] == 'declined'
    assert [row['provider'] for row in policy.suspensions()] == [OWN]
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(repo)


def test_a_decline_received_as_its_call_is_cancelled_is_recorded_or_vetoed(monkeypatch, repo):
    assert rooted_send(repo) == 'calling_client'
    ended = declined_dialog(monkeypatch, cancelled_as_it_answers=True)
    print('the call returned:', ended)                       # observed: None, the call ended by cancellation
    before = policy.disclosures()
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(repo)                                    # observed: admitted, basis calling_client
    assert policy.disclosures() == before
