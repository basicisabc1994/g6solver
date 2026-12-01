"""Offline timing probe for the pending reply, using a real counted revoke.

The no thread is paused immediately before taking the consent lock. This makes
the worker ordering deterministic without replacing either decision function.
"""
import asyncio
import threading
from types import SimpleNamespace

from g6.core import cloud_consent as policy
from g6.mcp import cloud_consent as adapter
from g6.mcp.consent import Consent
from tests._review_mdnofu2.test_fallback_veto import state  # noqa: F401

P = 'openai:codex'


def scenario(monkeypatch, *, no_before_answer):
    counted, release = threading.Event(), threading.Event()
    chronology, errors, workers = [], [], []
    take = policy._take
    run_sync = adapter.anyio.to_thread.run_sync

    def paused_take():
        if threading.current_thread().name == 'fu3-no':
            assert policy._NEGATIVES_IN_PROGRESS[policy._negative_home(), P] == 1
            chronology.append('no counted')
            counted.set()
            assert release.wait(10), 'no was not released'
        return take()

    def revoke():
        try:
            policy.revoke('unrelated', P)
        except BaseException as exc:
            errors.append(exc)

    def start_no():
        worker = threading.Thread(target=revoke, name='fu3-no')
        workers.append(worker)
        worker.start()
        assert counted.wait(10), 'no was not counted'

    async def accepts(*args, **kwargs):
        if no_before_answer:
            start_no()
        chronology.append('accepted')
        return Consent('accepted', 'person')

    async def scheduled(fn, *args, **kwargs):
        if fn is policy._grant and not no_before_answer:
            # The adapter has already received the accepted answer; its grant
            # worker has not yet started. A later no now begins waiting.
            assert chronology == ['accepted']
            start_no()
        return await run_sync(fn, *args, **kwargs)

    tools = {}

    class Server:
        def tool(self):
            return lambda fn: tools.setdefault(fn.__name__, fn)

    monkeypatch.setattr(policy, '_take', paused_take)
    monkeypatch.setattr(adapter, 'request_consent', accepts)
    monkeypatch.setattr(adapter.anyio.to_thread, 'run_sync', scheduled)
    adapter.register(Server(), object)
    try:
        reply = asyncio.run(tools['g6_cloud_grant']('source-s', P, SimpleNamespace(session=object())))
        assert not reply['ok']
        assert 'nothing was recorded' in reply['error']
        assert policy.grants() == []
        chronology.append('pending reply')
    finally:
        release.set()
        for worker in workers:
            worker.join(10)
            assert not worker.is_alive()
    assert not errors, errors
    assert not policy.is_granted('source-s', P)
    return reply, chronology


def test_control_pending_reply_when_no_really_started_before_answer(monkeypatch):
    reply, chronology = scenario(monkeypatch, no_before_answer=True)
    assert chronology == ['no counted', 'accepted', 'pending reply']
    assert 'Ask again' in reply['error']


def test_pending_reply_must_not_backdate_a_later_no_to_the_answer(monkeypatch):
    reply, chronology = scenario(monkeypatch, no_before_answer=False)
    assert chronology == ['accepted', 'no counted', 'pending reply']
    assert 'when the person answered' not in reply['error'], reply['error']
