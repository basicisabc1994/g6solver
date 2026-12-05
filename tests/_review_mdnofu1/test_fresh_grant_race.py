"""Offline review probes; no hosts, network, or model calls.

The test owns ordinary directories under .review; it does not use pytest's
numbered temporary-directory fixture or alter the blocked review-4 tests.
"""
import asyncio
from pathlib import Path
import threading
from types import SimpleNamespace
from uuid import uuid4

import anyio
import pytest

from g6.core import cloud_consent as policy, llm
from g6.mcp import cloud_consent as adapter
from g6.mcp.consent import Consent

P = 'openai:codex'
TEXT = 'synthetic bytes granted before the failed no'


@pytest.fixture(autouse=True)
def state(monkeypatch):
    root = Path(__file__).resolve().parents[2] / '.review' / 'cases' / uuid4().hex
    root.mkdir(parents=True)
    monkeypatch.setenv('G6_HOME', str(root / 'home'))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setenv('G6_CLAUDE', r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_CODEX', r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {})
    monkeypatch.setattr(policy, '_FRESH_GRANTS', {})
    monkeypatch.setattr(policy, '_LOCAL_CONSENT', {})
    monkeypatch.chdir(root)


def tools():
    found = {}

    class Server:
        def tool(self):
            return lambda fn: found.setdefault(fn.__name__, fn)

    adapter.register(Server(), object)
    return found


def supplied():
    scope = policy.input_source(TEXT)
    with policy.admission(P, (policy.Source.text(scope, 'argument', TEXT),),
                          policy.sha256(TEXT), supplied=(scope,)):
        pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def fail_no_before_lock(monkeypatch):
    original = policy._negative_home
    owner = threading.get_ident()

    def unavailable():
        if threading.get_ident() == owner:
            raise OSError('synthetic failure to resolve the no home')
        return original()

    with monkeypatch.context() as patch:
        patch.setattr(policy, '_negative_home', unavailable)
        with pytest.raises(llm.LLMError, match=policy.STATE_UNAVAILABLE):
            policy.revoke('unrelated', P)
    assert policy.unsaved_suspension(P)


def test_control_completed_grant_then_failed_no_is_refused(monkeypatch):
    scope = policy.input_source(TEXT)
    assert policy._grant(scope, P, '', 'person') == 'granted'
    fail_no_before_lock(monkeypatch)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        supplied()


def test_control_failed_no_then_new_grant_is_allowed(monkeypatch):
    fail_no_before_lock(monkeypatch)
    assert policy._grant(policy.input_source(TEXT), P, '', 'person') == 'granted'
    assert supplied() == 'grant'


def test_control_second_pending_no_keeps_k6_exact_supplied_rule(monkeypatch):
    fail_no_before_lock(monkeypatch)
    assert policy._grant(policy.input_source(TEXT), P, '', 'person') == 'granted'
    policy._NEGATIVES_IN_PROGRESS[policy._negative_home(), P] = 1
    assert supplied() == 'client-supplied'


def test_grant_written_before_failed_no_must_not_become_fresh_after_it(monkeypatch):
    scope = policy.input_source(TEXT)
    appended, release = threading.Event(), threading.Event()
    append = policy._append
    result, errors = [], []

    async def accept(*args, **kwargs):
        return Consent('accepted', 'person')

    monkeypatch.setattr(adapter, 'request_consent', accept)

    def pause_after_append(ledger, kind, body):
        append(ledger, kind, body)
        if kind == 'grant':
            appended.set()
            assert release.wait(10), 'review synchronization timed out'

    def grant():
        try:
            result.append(asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), scope, P)))
        except BaseException as exc:
            errors.append(exc)

    monkeypatch.setattr(policy, '_append', pause_after_append)
    worker = threading.Thread(target=grant)
    worker.start()
    try:
        assert appended.wait(10), 'grant was never appended'
        # Real revoke: fails before the consent lock; its fallback veto and
        # clearing of fresh grants run while the grant thread holds that lock.
        fail_no_before_lock(monkeypatch)
    finally:
        release.set()
        worker.join(10)
    assert not worker.is_alive()
    assert not errors, errors
    assert [reply['status'] for reply in result] == ['granted']
    assert policy.suspensions() == []
    assert policy.unsaved_suspension(P)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        print('basis after later failed no:', supplied())


def test_stale_state_changed_before_dialog_must_not_be_dated_while_open(monkeypatch):
    preview = policy.preview
    chronology = []

    def prepare(source, provider):
        old = preview(source, provider)
        policy.revoke(source, provider)
        chronology.append('no completed before opening dialog')
        return old

    async def accept(*args, **kwargs):
        chronology.append('dialog opened and accepted')
        return Consent('accepted', 'person')

    monkeypatch.setattr(policy, 'preview', prepare)
    monkeypatch.setattr(adapter, 'request_consent', accept)
    reply = asyncio.run(tools()['g6_cloud_grant']('source-s', P, SimpleNamespace(session=object())))
    monkeypatch.setattr(policy, 'preview', preview)
    assert chronology == ['no completed before opening dialog', 'dialog opened and accepted']
    assert not reply['ok']
    assert not policy.is_granted('source-s', P)
    assert 'while the dialog was open' not in reply['error'], reply['error']


def test_control_stale_state_changed_during_dialog(monkeypatch):
    async def accept(*args, **kwargs):
        policy.revoke('source-s', P)
        return Consent('accepted', 'person')

    monkeypatch.setattr(adapter, 'request_consent', accept)
    reply = asyncio.run(tools()['g6_cloud_grant']('source-s', P, SimpleNamespace(session=object())))
    assert not reply['ok']
    assert 'sharing state changed' in reply['error']
    assert 'did not grant' not in reply['error']


def test_l1_window_can_be_held_open_by_worker_capacity_with_no_admitted_send(monkeypatch):
    """The write can wait before even attempting the consent lock."""
    entered, release = threading.Event(), threading.Event()
    chronology = []

    async def scenario():
        accepted = asyncio.Event()
        blocker = None
        limiter = anyio.to_thread.current_default_thread_limiter()
        old_tokens = limiter.total_tokens
        limiter.total_tokens = 1

        def occupy_only_worker():
            entered.set()
            assert release.wait(10), 'review synchronization timed out'

        async def accept(*args, **kwargs):
            nonlocal blocker
            blocker = asyncio.create_task(anyio.to_thread.run_sync(occupy_only_worker))
            while not entered.is_set():
                await asyncio.sleep(0)
            chronology.append('accepted')
            accepted.set()
            return Consent('accepted', 'person')

        monkeypatch.setattr(adapter, 'request_consent', accept)
        grant = asyncio.create_task(adapter.request_grant(SimpleNamespace(session=object()), 'source-s', P))
        try:
            await asyncio.wait_for(accepted.wait(), 10)
            # No admission has occurred; the consent lock is free throughout
            # the worker-capacity wait after acceptance.
            assert policy._CURRENT is None
            assert not grant.done()
            policy.revoke('unrelated', P)
            chronology.append('no completed')
            assert policy._CURRENT is None
        finally:
            release.set()
            if blocker is not None:
                await blocker
            limiter.total_tokens = old_tokens
        result = await grant
        assert result['status'] == 'granted'
        chronology.append('grant written')

    asyncio.run(scenario())
    assert chronology == ['accepted', 'no completed', 'grant written']
    with policy.admission(P, (policy.Source.text('source-s', 'file', 'synthetic'),), policy.sha256('payload')):
        pass
    assert policy.disclosures()[-1]['sources'][0]['basis'] == 'grant'
    contract = Path(__file__).resolve().parents[2] / 'docs/superpowers/specs/2026-11-17-model-on-by-default.md'
    assert 'Cost: the window lasts as long as the consent lock is held by an admitted send.' not in contract.read_text(encoding='utf-8')


def test_control_grant_written_then_saved_no_is_refused():
    assert policy._grant('source-s', P, '', 'person') == 'granted'
    policy.revoke('unrelated', P)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        with policy.admission(P, (policy.Source.text('source-s', 'file', 'synthetic'),), policy.sha256('payload')):
            pass


def test_control_answer_while_no_counted_can_grant_if_its_write_lands_after_no(monkeypatch):
    """L-1: acceptance time is not stored; simulate the pending count as review 4 does."""
    grant = policy._grant

    async def accept(*args, **kwargs):
        policy._NEGATIVES_IN_PROGRESS[policy._negative_home(), P] = 1
        return Consent('accepted', 'person')

    def no_wins_the_lock(*args):
        # The waiting no lands before the accepted answer's worker gets the lock.
        policy._NEGATIVES_IN_PROGRESS.clear()
        policy.revoke('unrelated', P)
        return grant(*args)

    monkeypatch.setattr(adapter, 'request_consent', accept)
    monkeypatch.setattr(policy, '_grant', no_wins_the_lock)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'source-s', P))
    assert result['status'] == 'granted'
    with policy.admission(P, (policy.Source.text('source-s', 'file', 'synthetic'),), policy.sha256('payload')):
        pass
    assert policy.disclosures()[-1]['sources'][0]['basis'] == 'grant'
