"""Offline review: later adapter fallback vetoes must withdraw earlier fresh grants."""
import asyncio
from pathlib import Path
import threading
from types import SimpleNamespace
from uuid import uuid4

import pytest

from g6.core import cloud_consent as policy, llm
from g6.mcp import cloud_consent as adapter, repair
from g6.mcp.consent import Consent

P = 'openai:codex'
TEXT = 'synthetic bytes regranted after the first failed no'


@pytest.fixture(autouse=True)
def state(monkeypatch):
    root = Path(__file__).resolve().parents[2] / '.review' / 'fu2cases' / uuid4().hex
    root.mkdir(parents=True)
    monkeypatch.chdir(root)
    monkeypatch.setenv('G6_HOME', str(root / 'home'))
    monkeypatch.setenv('G6_CLAUDE', r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_CODEX', r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    for name in ('_UNSAVED_NEGATIVES', '_NEGATIVES_IN_PROGRESS', '_NEGATIVE_GENERATIONS',
                 '_FRESH_GRANTS', '_LOCAL_CONSENT'):
        monkeypatch.setattr(policy, name, {})
    monkeypatch.setattr(repair, '_LOCAL', policy._LOCAL_CONSENT)
    monkeypatch.setattr(repair, '_log', lambda row: None)


def initial_failed_no(monkeypatch):
    append = policy._append

    def fail(ledger, kind, body):
        if kind == 'revoke':
            raise OSError('synthetic first no write failure')
        return append(ledger, kind, body)

    with monkeypatch.context() as patch:
        patch.setattr(policy, '_append', fail)
        with pytest.raises(llm.LLMError, match=policy.STATE_UNAVAILABLE):
            policy.revoke('first-unrelated', P)
    assert policy.unsaved_suspension(P)


def fresh_grant(monkeypatch, scope):
    initial_failed_no(monkeypatch)
    assert policy._grant(scope, P, '', 'person after first no') == 'granted'
    assert policy.is_granted(scope, P)


def send(scope, *, supplied=False):
    ref = policy.Source.text(scope, 'argument' if scope.startswith('input:') else 'file', TEXT)
    with policy.admission(P, (ref,), policy.sha256(TEXT), supplied=(scope,) if supplied else ()):
        pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def test_control_regrant_after_first_failed_no_admits(monkeypatch):
    scope = policy.input_source(TEXT)
    fresh_grant(monkeypatch, scope)
    assert send(scope, supplied=True) == 'grant'


def test_control_later_decline_with_working_worker_withdraws_fresh_grant(monkeypatch):
    scope = policy.input_source(TEXT)
    fresh_grant(monkeypatch, scope)

    async def declines(*args, **kwargs):
        return Consent('declined', '')

    monkeypatch.setattr(adapter, 'request_consent', declines)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'second-unrelated', P))
    assert result['status'] == 'declined'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send(scope, supplied=True)


def test_control_known_home_revoke_failure_during_freshness_registration_is_refused(monkeypatch):
    scope = policy.input_source(TEXT)
    appended, release = threading.Event(), threading.Event()
    append = policy._append
    results, errors = [], []

    def pause(ledger, kind, body):
        append(ledger, kind, body)
        if kind == 'grant':
            appended.set()
            assert release.wait(10)

    def grant():
        try:
            results.append(policy._grant(scope, P, '', 'person'))
        except BaseException as exc:
            errors.append(exc)

    monkeypatch.setattr(policy, '_append', pause)
    worker = threading.Thread(target=grant)
    worker.start()
    try:
        assert appended.wait(10)
        with monkeypatch.context() as patch:
            def fail_lock():
                raise OSError('synthetic known-home lock failure')
            patch.setattr(policy, '_take', fail_lock)
            with pytest.raises(llm.LLMError, match=policy.STATE_UNAVAILABLE):
                policy.revoke('unrelated', P)
    finally:
        release.set()
        worker.join(10)
    assert not worker.is_alive()
    assert not errors, errors
    assert results == ['granted']
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send(scope, supplied=True)


@pytest.mark.parametrize('unknown_home', [False, True], ids=['home', 'unknown-home'])
@pytest.mark.parametrize('basis_scope', ['input', 'model_inputs', 'repository'])
def test_later_decline_worker_failure_must_withdraw_earlier_fresh_grant(monkeypatch, unknown_home, basis_scope):
    scope = (policy.input_source(TEXT) if basis_scope == 'input' else
             policy.repository_source(Path.cwd()) if basis_scope == 'repository' else basis_scope)
    fresh_grant(monkeypatch, scope)
    run_sync = adapter.anyio.to_thread.run_sync

    async def declines(*args, **kwargs):
        return Consent('declined', '')

    async def worker_unavailable(fn, *args, **kwargs):
        if fn is policy._decline:
            # Fail the scheduling operation, before _record_negative can run.
            if unknown_home:
                def no_home():
                    raise OSError('synthetic unknown home during fallback')
                monkeypatch.setattr(policy, '_negative_home', no_home)
            raise RuntimeError('synthetic decline worker unavailable')
        return await run_sync(fn, *args, **kwargs)

    original_home = policy._negative_home
    monkeypatch.setattr(adapter, 'request_consent', declines)
    monkeypatch.setattr(adapter.anyio.to_thread, 'run_sync', worker_unavailable)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'second-unrelated', P))
    monkeypatch.setattr(policy, '_negative_home', original_home)
    assert result['status'] == 'declined'
    assert result['code'] == policy.STATE_UNAVAILABLE
    assert 'It refuses earlier grants' in result['message']
    assert policy.unsaved_suspension(P)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        print('basis after second no:', send(scope, supplied=basis_scope == 'input'))


def test_grant_written_before_known_home_fallback_no_must_not_become_fresh(monkeypatch):
    """Real adapter fallback after append, without any earlier veto/fresh marker."""
    appended, release = threading.Event(), threading.Event()
    scope = policy.input_source(TEXT)
    append = policy._append
    results, errors = [], []

    def pause_after_append(ledger, kind, body):
        append(ledger, kind, body)
        if kind == 'grant':
            appended.set()
            assert release.wait(10)

    def grant_worker():
        try:
            results.append(policy._grant(scope, P, '', 'person'))
        except BaseException as exc:
            errors.append(exc)

    async def scenario():
        worker = None

        async def decline_after_other_grant_is_written(*args, **kwargs):
            nonlocal worker
            # Preview of the declined source is already complete. The other
            # grant now holds the consent lock with its row already appended.
            worker = threading.Thread(target=grant_worker)
            worker.start()
            assert appended.wait(10)
            return Consent('declined', '')

        run_sync = adapter.anyio.to_thread.run_sync

        async def unavailable(fn, *args, **kwargs):
            if fn is policy._decline:
                raise RuntimeError('synthetic decline worker unavailable')
            return await run_sync(fn, *args, **kwargs)

        monkeypatch.setattr(adapter, 'request_consent', decline_after_other_grant_is_written)
        monkeypatch.setattr(adapter.anyio.to_thread, 'run_sync', unavailable)
        try:
            result = await adapter.request_grant(SimpleNamespace(session=object()), 'unrelated', P)
            assert result['code'] == policy.STATE_UNAVAILABLE
            assert policy.unsaved_suspension(P) == 'decline'
        finally:
            release.set()
            if worker is not None:
                worker.join(10)
                assert not worker.is_alive()

    monkeypatch.setattr(policy, '_append', pause_after_append)
    asyncio.run(scenario())
    assert not errors, errors
    assert results == ['granted']
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        print('basis after interleaved fallback no:', send(scope, supplied=True))
