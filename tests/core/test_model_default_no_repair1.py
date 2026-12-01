"""Offline regressions for the adopted 2026-12-01 follow-up repair rulings."""
import asyncio
import errno
import importlib.util
import json
import os
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
from uuid import uuid4

import anyio
import pytest

from g6.core import cloud_consent as policy, llm
from g6.mcp import cloud_consent as adapter, repair
from g6.mcp.consent import Consent

P, Q = 'openai:codex', 'anthropic:claude_code'
WORDS = ('Automatic sharing with openai:codex was switched off by an earlier "no"; '
         'each source now needs its own grant.')
WITHDRAWN = 'Every earlier grant for openai:codex was withdrawn too.'
CONTAINMENT = 'The "no" for openai:codex was recorded before this reply; nothing needs to be rolled back.'


@pytest.fixture
def tmp_path():
    path = Path(__file__).resolve().parents[2] / '.build' / 'tmp' / uuid4().hex
    path.mkdir(parents=True)
    return path


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_LOCAL_CONSENT', {})
    # The defaults let the new tests run red on the unchanged base.
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {}, raising=False)
    monkeypatch.setattr(policy, '_FRESH_GRANTS', {}, raising=False)
    monkeypatch.setattr(policy, '_NEGATIVE_GENERATIONS', {}, raising=False)
    monkeypatch.setattr(repair, '_LOCAL', policy._LOCAL_CONSENT)
    monkeypatch.setattr(repair, '_log', lambda row: None)
    monkeypatch.chdir(tmp_path)


def tools():
    found = {}

    class Server:
        def tool(self):
            return lambda fn: found.setdefault(fn.__name__, fn)

    adapter.register(Server(), object)
    return found


def send(repo, provider=P):
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (repo.parent,)
        policy.client_repository(repo)
        ref = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic')
        with policy.admission(provider, (ref,), policy.sha256('payload'), calling_client=True):
            pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def grant(repo, provider=P):
    scope = policy.repository_source(repo)
    assert policy._grant(scope, provider, policy.preview(scope, provider)[1], 'person') == 'granted'


def legacy(scope, provider, kind='revoke'):
    body = {'source': scope, 'provider': provider, 'time': policy._time()}
    if kind == 'grant':
        body['attribution_sha256'] = policy.sha256('person')
    with policy._locked() as ledger:
        policy._append(ledger, kind, body)


@pytest.mark.parametrize('alias', ['codex', 'openai', 'OPENAI:CODEX'])
def test_n1_legacy_alias_suspends_unrelated_repository(tmp_path, alias):
    repo = tmp_path / 'repo'
    repo.mkdir()
    legacy('unrelated', alias)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send(repo)


def test_n1_alias_grant_is_withdrawn(tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir()
    grant(repo)
    scope = policy.repository_source(repo)
    granted_revision = policy.preview(scope, P)[1]
    legacy('unrelated', 'Codex')
    # LEAD NOTE 2026-12-01 (G-1): a withdrawn row keeps its own revision, so a grant accepted after a "no" is recorded.
    assert policy.preview(scope, P) == (False, granted_revision)
    assert policy.grants() == []


def test_followup_h1_unsaved_no_refuses_earlier_granted_supplied_input(monkeypatch):
    text = 'earlier granted exact input'
    scope = policy.input_source(text)
    assert policy._grant(scope, P, '', 'person') == 'granted'
    append = policy._append

    def fail_no(ledger, kind, body):
        if kind == 'revoke':
            raise OSError('synthetic write failure')
        return append(ledger, kind, body)

    with monkeypatch.context() as patch:
        patch.setattr(policy, '_append', fail_no)
        with pytest.raises(llm.LLMError):
            policy.revoke('unrelated', P)
    ref = policy.Source.text(scope, 'argument', text)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        with policy.admission(P, (ref,), policy.sha256(text), supplied=(scope,)):
            pass
    assert policy.disclosures() == []
    other = policy.Source.text(policy.input_source('never decided'), 'argument', 'never decided')
    with policy.admission(P, (other,), policy.sha256('other'), supplied=(other.source_id,)):
        pass
    assert policy.disclosures()[-1]['sources'][0]['basis'] == 'client-supplied'
    assert policy._grant(scope, P, policy.preview(scope, P)[1], 'person again') == 'granted'
    with policy.admission(P, (ref,), policy.sha256(text), supplied=(scope,)):
        pass
    assert policy.disclosures()[-1]['sources'][0]['basis'] == 'grant'


@pytest.mark.parametrize('unknown_home', [False, True], ids=['home', 'unknown-home'])
@pytest.mark.parametrize('earlier', [False, True], ids=['never-decided', 'earlier-grant'])
def test_followup_h2_accepted_dialog_waits_for_pending_no(monkeypatch, unknown_home, earlier):
    scope = 'source-s'
    if earlier:
        assert policy._grant(scope, P, '', 'person') == 'granted'
    before = policy.grants()
    policy._NEGATIVES_IN_PROGRESS[(None if unknown_home else policy._negative_home(), P)] = 1

    async def accept(*args, **kwargs):
        return Consent('accepted', 'person')

    monkeypatch.setattr(adapter, 'request_consent', accept)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), scope, P))
    assert result['status'] == 'pending'
    assert policy.grants() == before
    reply = asyncio.run(tools()['g6_cloud_grant'](scope, P, SimpleNamespace(session=object())))
    assert not reply['ok']
    assert 'nothing was recorded' in reply['error']
    assert 'Ask again' in reply['error']
    assert 'did not grant' not in reply['error']
    policy._NEGATIVES_IN_PROGRESS.clear()
    policy.revoke('unrelated', P)
    assert not policy.is_granted(scope, P)
    assert asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), scope, P))['status'] == 'granted'
    assert policy.is_granted(scope, P)
    with policy.admission(P, (policy.Source.text(scope, 'file', 'synthetic'),), policy.sha256('payload')):
        pass
    assert policy.disclosures()[-1]['sources'][0]['basis'] == 'grant'


def test_followup_h3_stale_accepted_dialog_explains_changed_state(monkeypatch):
    async def accept(*args, **kwargs):
        policy.revoke('source-s', P)
        return Consent('accepted', 'person')

    monkeypatch.setattr(adapter, 'request_consent', accept)
    reply = asyncio.run(tools()['g6_cloud_grant']('source-s', P, SimpleNamespace(session=object())))
    # follow-up (2026-12-02): stale-dialog reply reworded (ruling H-3)
    # repair 1 (2026-12-02): stale reply no longer dated to the open dialog (ruling R2)
    assert reply['error'] == (
        '[G6_E_CLOUD_CONSENT_REQUIRED] The sharing state changed after this question was prepared; '
        'the answer was not applied, nothing was recorded and no data was sent. Ask again.')
    assert not policy.is_granted('source-s', P)


def test_followup_l1_after_means_ledger_order_not_acceptance_time():
    sentence = ('A grant counts as made after a "no" by its ledger position, '
                'not by the moment the person accepted.')
    assert sentence in (policy._decisions.__doc__ or '')
    contract = Path(__file__).resolve().parents[2] / 'docs/superpowers/specs/2026-11-17-model-on-by-default.md'
    assert sentence in contract.read_text(encoding='utf-8')
    cost = ('Cost: the window lasts until the grant is written, including the time the grant waits '
            'for a worker or for the consent lock.')
    assert cost in ' '.join(contract.read_text(encoding='utf-8').split())


@pytest.mark.parametrize('negative', ['revoke', 'veto'])
def test_repair1_earlier_grant_cannot_become_fresh_after_unknown_home_no(monkeypatch, negative):
    text = 'synthetic input written before the no'
    scope = policy.input_source(text)
    appended, release = threading.Event(), threading.Event()
    append = policy._append
    results, errors = [], []

    def pause_after_append(ledger, kind, body):
        append(ledger, kind, body)
        if kind == 'grant':
            appended.set()
            assert release.wait(10), 'grant was not released'

    def grant_in_worker():
        try:
            results.append(policy._grant(scope, P, '', 'person'))
        except BaseException as exc:
            errors.append(exc)

    monkeypatch.setattr(policy, '_append', pause_after_append)
    worker = threading.Thread(target=grant_in_worker)
    worker.start()
    try:
        assert appended.wait(10), 'grant was not appended'
        with monkeypatch.context() as patch:
            def unavailable():
                raise OSError('synthetic unknown home')
            patch.setattr(policy, '_negative_home', unavailable)
            if negative == 'revoke':
                with pytest.raises(llm.LLMError, match=policy.STATE_UNAVAILABLE):
                    policy.revoke('unrelated', P)
            else:
                # The adapter also records a veto if its decline worker never starts.
                assert policy.unsaved_suspension(P, remember='decline') == 'decline'
    finally:
        release.set()
        worker.join(10)
    assert not worker.is_alive()
    assert not errors, errors
    assert results == ['granted']
    assert policy.unsaved_suspension(P)
    ref = policy.Source.text(scope, 'argument', text)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        with policy.admission(P, (ref,), policy.sha256(text), supplied=(scope,)):
            pass
    assert policy.disclosures() == []


def test_repair1_second_pending_no_keeps_k6_exact_supplied_rule(monkeypatch):
    with monkeypatch.context() as patch:
        def unavailable():
            raise OSError('synthetic unknown home')
        patch.setattr(policy, '_negative_home', unavailable)
        with pytest.raises(llm.LLMError, match=policy.STATE_UNAVAILABLE):
            policy.revoke('unrelated', P)
    text = 'synthetic exact supplied input after the failed no'
    scope = policy.input_source(text)
    assert policy._grant(scope, P, '', 'person') == 'granted'
    policy._NEGATIVES_IN_PROGRESS[policy._negative_home(), P] = 1
    ref = policy.Source.text(scope, 'argument', text)
    with policy.admission(P, (ref,), policy.sha256(text), supplied=(scope,)):
        pass
    assert policy.disclosures()[-1]['sources'][0]['basis'] == 'client-supplied'


def test_d3_unattributed_legacy_no_suspends_clients_without_withdrawing_grants(tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir()
    grant(repo, 'openai:api')
    legacy('unrelated', 'gpt-5')
    assert {r['provider'] for r in policy.suspensions()} == {P, Q}
    assert send(repo, 'openai:api') == 'grant'
    for provider in (P, Q):
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            send(repo, provider)


@pytest.mark.parametrize('negative', ['revoke', 'declined'])
def test_n4_no_withdraws_all_prior_grants_only_for_its_provider(tmp_path, monkeypatch, negative):
    one, two = tmp_path / 'one', tmp_path / 'two'
    one.mkdir()
    two.mkdir()
    grant(one)
    grant(two)
    grant(one, Q)
    granted_revisions = {policy.repository_source(repo): policy.preview(policy.repository_source(repo), P)[1]
                         for repo in (one, two)}
    if negative == 'revoke':
        policy.revoke('unrelated', P)
    else:
        async def decline(*args, **kwargs):
            return Consent('declined')
        monkeypatch.setattr(adapter, 'request_consent', decline)
        asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'unrelated', P))
    before = policy.disclosures()
    for repo in (one, two):
        scope = policy.repository_source(repo)
        # LEAD NOTE 2026-12-01 (G-1): a withdrawn row keeps its own revision, so a grant accepted after a "no" is recorded.
        assert policy.preview(scope, P) == (False, granted_revisions[scope])
        assert not policy.is_granted(policy.repository_source(repo), P)
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            send(repo)
    assert policy.disclosures() == before
    assert [row['provider'] for row in policy.grants()] == [Q]
    assert send(one, Q) == 'grant'
    grant(one)
    assert send(one) == 'grant'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send(two)
    spec = importlib.util.spec_from_file_location('g6_repair1_fresh', policy.__file__)
    fresh = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = fresh
    try:
        spec.loader.exec_module(fresh)
        scope = fresh.repository_source(two)
        # LEAD NOTE 2026-12-01 (G-1): a withdrawn row keeps its own revision, so a grant accepted after a "no" is recorded.
        assert fresh.preview(scope, P) == (False, granted_revisions[scope])
    finally:
        sys.modules.pop(spec.name)


def test_n4_withdrawal_uses_ledger_order_not_time(tmp_path, monkeypatch):
    repo = tmp_path / 'repo'
    repo.mkdir()
    with monkeypatch.context() as patch:
        patch.setattr(policy, '_time', lambda: '2099-01-01T00:00:00+00:00')
        grant(repo)
    scope = policy.repository_source(repo)
    granted_revision = policy.preview(scope, P)[1]
    policy.revoke('unrelated', P)
    # LEAD NOTE 2026-12-01 (G-1): a withdrawn row keeps its own revision, so a grant accepted after a "no" is recorded.
    assert policy.preview(scope, P) == (False, granted_revision)
    with monkeypatch.context() as patch:
        patch.setattr(policy, '_time', lambda: '1999-01-01T00:00:00+00:00')
        grant(repo)
    assert send(repo) == 'grant'


def test_n4_open_dialog_can_grant_after_unrelated_no(monkeypatch):
    async def accept(*args, **kwargs):
        policy.revoke('unrelated', P)
        return Consent('accepted', 'person')
    monkeypatch.setattr(adapter, 'request_consent', accept)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'new-source', P))
    assert result['status'] == 'granted'
    assert policy.is_granted('new-source', P)


def test_d2_failed_no_refuses_prior_grants_but_process_can_grant_again(tmp_path, monkeypatch):
    repo = tmp_path / 'repo'
    repo.mkdir()
    grant(repo)
    def fail(*args):
        raise OSError('synthetic write failure')
    with monkeypatch.context() as patch:
        patch.setattr(policy, '_append', fail)
        with pytest.raises(llm.LLMError, match=policy.STATE_UNAVAILABLE):
            policy.revoke('unrelated', P)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send(repo)
    grant(repo)
    assert send(repo) == 'grant'
    # A second failed no withdraws this process's intervening fresh grant too.
    with monkeypatch.context() as patch:
        patch.setattr(policy, '_append', fail)
        with pytest.raises(llm.LLMError):
            policy.revoke('second-unrelated', P)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send(repo)
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'other-home'))
    grant(repo)
    assert send(repo) == 'grant'


def test_d2_grant_from_another_process_is_not_a_fresh_grant(tmp_path, monkeypatch):
    repo = tmp_path / 'repo'
    repo.mkdir()
    def fail(*args):
        raise OSError('synthetic write failure')
    with monkeypatch.context() as patch:
        patch.setattr(policy, '_append', fail)
        with pytest.raises(llm.LLMError):
            policy.revoke('unrelated', P)
    legacy(policy.repository_source(repo), P, 'grant')
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send(repo)


def test_n11_entry_veto_refuses_precheck_while_no_waits(tmp_path, monkeypatch):
    repo = tmp_path / 'repo'
    repo.mkdir()
    held, release, entered = threading.Event(), threading.Event(), threading.Event()
    errors = []
    original_take = policy._take
    def take():
        if threading.current_thread().name == 'negative':
            entered.set()
        return original_take()
    monkeypatch.setattr(policy, '_take', take)
    def sender():
        try:
            with policy.collect_sources() as capture:
                capture.client = (P, object())
                capture.client_repositories.add(policy.repository_source(repo))
                ref = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic')
                with policy.admission(P, (ref,), policy.sha256('payload'), calling_client=True):
                    held.set()
                    assert release.wait(10)
        except BaseException as exc:
            errors.append(exc)
    def negative():
        try:
            policy.revoke('unrelated', P)
        except BaseException as exc:
            errors.append(exc)
    sender_thread = threading.Thread(target=sender)
    no_thread = threading.Thread(target=negative, name='negative')
    sender_thread.start()
    try:
        assert held.wait(10)
        no_thread.start()
        assert entered.wait(10)
        with policy.collect_sources() as capture:
            capture.client = (P, object())
            capture.client_repositories.add(policy.repository_source(repo))
            ref = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic')
            with pytest.raises(llm.LLMError, match=policy.REQUIRED):
                policy.refuse_unshared(P, (ref,), calling_client=True)
        assert policy._NEGATIVES_IN_PROGRESS.get((policy._negative_home(), P), 0) > 0
    finally:
        release.set()
        sender_thread.join(10)
        if no_thread.ident is not None:
            no_thread.join(10)
    assert not errors
    assert not any(policy._NEGATIVES_IN_PROGRESS.values())
    assert policy.suspended(P)


@pytest.mark.skipif(os.name != 'nt', reason='Windows locking retry')
def test_n8_only_required_no_waits_past_deadlock(monkeypatch):
    import msvcrt
    real_lock, attempts = msvcrt.locking, []
    def busy(fd, mode, size):
        if mode == msvcrt.LK_LOCK:
            attempts.append(True)
            if len(attempts) < 3:
                raise OSError(errno.EDEADLOCK, 'synthetic busy lock')
        return real_lock(fd, mode, size)
    monkeypatch.setattr(msvcrt, 'locking', busy)
    assert policy.revoke('unrelated', P)['status'] == 'revoked'
    attempts.clear()
    ref = policy.Source.text('notes', 'file', 'synthetic')
    with pytest.raises(llm.LLMError, match=policy.STATE_UNAVAILABLE):
        with policy.admission(P, (ref,), policy.sha256('payload')):
            pass
    assert len(attempts) == 1


def test_n9_received_decline_is_shielded_from_call_cancellation(monkeypatch):
    async def run():
        with anyio.CancelScope() as call:
            async def decline(*args, **kwargs):
                call.cancel()
                return Consent('declined')
            monkeypatch.setattr(adapter, 'request_consent', decline)
            await adapter.request_grant(SimpleNamespace(session=object()), 'new-source', P)
            await anyio.lowlevel.checkpoint()
    anyio.run(run)
    assert policy.suspended(P)


@pytest.mark.parametrize('status', ['cancelled', 'unavailable', 'invalid'])
def test_d8_non_decisions_record_nothing_and_keep_existing_grants(tmp_path, monkeypatch, status):
    repo = tmp_path / 'repo'
    repo.mkdir()
    grant(repo)
    async def answer(*args, **kwargs):
        return Consent(status)
    monkeypatch.setattr(adapter, 'request_consent', answer)
    asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'new-source', P))
    assert policy.suspensions() == []
    assert send(repo) == 'grant'


def test_n3_unnamed_no_has_one_named_row_and_its_own_words():
    reply = tools()['g6_cloud_revoke']('notes', 'cloud:unknown')
    assert reply['result']['message'] == 'This source will not be returned to a client G6 cannot name.'
    with policy._locked() as ledger:
        assert [(r['kind'], r['body']['source']) for r in ledger.entries()] == [('revoke', 'notes')]
    assert policy.suspensions() == []
    assert not policy.unsaved_suspension('cloud:unknown')
    assert adapter._provider_error('cloud:unknown') is not None


def test_n3_unnamed_no_failure_has_only_exact_veto_and_own_words(monkeypatch):
    def fail(*args):
        raise OSError('synthetic write failure')
    monkeypatch.setattr(policy, '_append', fail)
    reply = tools()['g6_cloud_revoke']('notes', 'cloud:unknown')
    assert reply['error'] == ('[G6_E_CLOUD_CONSENT_STATE] The revocation could not be saved. This process will not '
        'return this source to a client G6 cannot name until it ends. Tell the person.')
    assert policy.unsaved_negative('notes', 'cloud:unknown')
    assert not policy.unsaved_suspension('cloud:unknown')


@pytest.mark.parametrize('negative', ['revoke', 'declined'])
def test_n6_half_saved_no_has_exact_words_and_containment(monkeypatch, negative):
    append = policy._append
    def write(ledger, kind, body):
        if body['source'] == 'notes':
            raise OSError('synthetic named write failure')
        return append(ledger, kind, body)
    monkeypatch.setattr(policy, '_append', write)
    if negative == 'revoke':
        reply = tools()['g6_cloud_revoke']('notes', P)
        kind = 'revocation'
    else:
        async def decline(*args, **kwargs):
            return Consent('declined')
        monkeypatch.setattr(adapter, 'request_consent', decline)
        reply = asyncio.run(tools()['g6_cloud_grant']('notes', P, SimpleNamespace(session=object())))
        kind = 'decline'
    assert reply['error'] == ('[G6_E_CLOUD_CONSENT_STATE] Automatic sharing with openai:codex is now off; '
        'each source now needs its own grant. ' + WITHDRAWN + f' The {kind} of this source by name could not be '
        'saved; this process will refuse that source until it ends. Tell the person.')
    assert reply['rollback_or_containment'] == CONTAINMENT


def test_n4_n6_success_decline_and_refused_name_words(monkeypatch):
    assert tools()['g6_cloud_revoke']('notes', P)['result']['message'] == WORDS + ' ' + WITHDRAWN
    refused = tools()['g6_cloud_revoke']('..', P)
    assert refused['error'] == ('[G6_E_CLOUD_CONSENT_INPUT] The source name was refused. Automatic sharing with '
        'openai:codex is now off; each source now needs its own grant. ' + WITHDRAWN)
    assert refused['rollback_or_containment'] == CONTAINMENT
    async def decline(*args, **kwargs):
        return Consent('declined')
    monkeypatch.setattr(adapter, 'request_consent', decline)
    result = asyncio.run(tools()['g6_cloud_grant']('new-source', P, SimpleNamespace(session=object())))
    assert result['error'] == ('[' + policy.REQUIRED + '] The person declined sharing; no data was sent. '
        'Recorded source identifiers: new-source. ' + WORDS + ' ' + WITHDRAWN)
    assert result['rollback_or_containment'] == CONTAINMENT


@pytest.mark.parametrize('kind', ['revocation', 'decline'])
def test_d4_unsaved_words(kind):
    sent = '; nothing was sent.' if kind == 'decline' else '.'
    assert policy.unsaved_suspension_words(P, kind) == (f'The {kind} could not be saved{sent} This process will '
        'refuse automatic sharing with openai:codex until it ends. It refuses earlier grants for openai:codex '
        'too; a source the person grants again in this process can be shared. Tell the person.')


def test_n2_unknown_home_exact_veto_stops_supplied_bytes(monkeypatch):
    ref = policy.Source.text(policy.input_source('synthetic input'), 'argument', 'synthetic input')
    def fail():
        raise OSError('synthetic unknown home')
    with monkeypatch.context() as patch:
        patch.setattr(policy, 'ledger_path', fail)
        with pytest.raises(llm.LLMError):
            policy.revoke(ref.source_id, P)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        with policy.admission(P, (ref,), policy.sha256('payload'), supplied=(ref.source_id,)):
            pass


def test_n10_repair_uses_only_current_sources():
    from g6.core.guidance_builders import blocked_reply
    policy.revoke('unrelated', P)
    with policy.collect_sources() as capture:
        capture.client = (P, None)
        capture.refused_provider = P
        capture.sources.append(policy.Source.text('current', 'record', 'synthetic'))
        repair.declined(None, 'older-source', P, 'declined')
        block = repair.block('g6_review_patch', blocked_reply('[' + policy.REQUIRED + '] synthetic'))
    assert block['call']['tool'] == 'g6_cloud_grant'
    assert 'sharing this source with this provider in this session' not in block['step']


@pytest.mark.parametrize('providers', [[], [P], [P, Q]])
def test_n7_knowledge_revoke_note_and_absent_control(monkeypatch, providers):
    from g6.mcp import knowledge
    found = {}
    class Server:
        def tool(self):
            return lambda fn: found.setdefault(fn.__name__, fn)
    knowledge.register(Server(), object)
    monkeypatch.setattr(knowledge, 'host_binding', lambda: object())
    monkeypatch.setattr(knowledge, 'access', lambda *a: object())
    monkeypatch.setattr(knowledge.engine, 'revoke', lambda *a: {'sharing_revoked_for': providers})
    result = found['g6_knowledge_revoke']('synthetic-id')
    expected = ' '.join(policy.suspension_words(p) + f' Every earlier grant for {p} was withdrawn too.'
                        for p in providers)
    if providers:
        assert result['degradation_reason'] == expected
    else:
        assert 'Automatic sharing' not in result['degradation_reason']


def test_m1_reserved_id_is_never_granted_or_duplicated_and_first_time_stays(monkeypatch):
    monkeypatch.setattr(policy, '_time', lambda: '2001-01-01T00:00:00+00:00')
    policy.revoke(policy.SUSPENSION_SOURCE, P)
    rows = [json.loads(line) for line in policy.ledger_path().read_text().splitlines()]
    assert len(rows) == 1
    with pytest.raises(ValueError, match='cannot be granted'):
        policy._grant(policy.SUSPENSION_SOURCE, P, policy.preview(policy.SUSPENSION_SOURCE, P)[1], 'person')
    monkeypatch.setattr(policy, '_time', lambda: '2002-01-01T00:00:00+00:00')
    legacy(policy.SUSPENSION_SOURCE, P, 'grant')
    assert policy.grants() == []
    assert policy.suspensions() == [{'provider': P, 'since': '2001-01-01T00:00:00+00:00'}]


def test_m1_failed_no_veto_precedes_unlock_and_keeps_decline_kind(monkeypatch):
    seen, leave = [], policy._leave
    def watched(lock, ending=None):
        seen.append(policy.unsaved_suspension(P))
        return leave(lock, ending)
    def fail(*args):
        raise OSError('synthetic write failure')
    monkeypatch.setattr(policy, '_leave', watched)
    monkeypatch.setattr(policy, '_append', fail)
    with pytest.raises(llm.LLMError):
        policy._decline('notes', P, '')
    assert seen[0] == 'decline'
    assert policy.unsaved_negative('notes', P) == 'decline'


@pytest.mark.skipif(os.name != 'nt', reason='Windows path case')
def test_m1_failed_no_home_case_is_normalised(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'MiXeD'))
    def fail(*args):
        raise OSError('synthetic lock failure')
    with monkeypatch.context() as patch:
        patch.setattr(policy, '_take', fail)
        with pytest.raises(llm.LLMError):
            policy.revoke('notes', P)
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'mixed'))
    assert policy.unsaved_suspension(P) == 'revocation'


def test_m1_adapter_veto_when_decline_worker_never_starts(monkeypatch):
    async def decline(*args, **kwargs):
        return Consent('declined')
    def fail(*args):
        raise RuntimeError('synthetic worker start failure')
    monkeypatch.setattr(adapter, 'request_consent', decline)
    monkeypatch.setattr(policy, '_decline', fail)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'notes', P))
    assert result['code'] == policy.STATE_UNAVAILABLE
    assert policy.unsaved_suspension(P) == 'decline'


def test_m1_decline_name_refused_is_input_error_and_mentions_withdrawal(monkeypatch):
    resolve = policy.source_id
    async def decline(*args, **kwargs):
        def refused(source):
            raise ValueError('synthetic refused name')
        monkeypatch.setattr(policy, 'source_id', refused)
        return Consent('declined')
    monkeypatch.setattr(adapter, 'request_consent', decline)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'notes', P))
    monkeypatch.setattr(policy, 'source_id', resolve)
    assert result == {'status': 'declined', 'code': 'G6_E_CLOUD_CONSENT_INPUT',
                      'message': 'The source name was refused. Automatic sharing with openai:codex is now off; '
                                 'each source now needs its own grant. ' + WITHDRAWN}


def test_m1_invalid_provider_stays_input_error_and_changes_nothing():
    reply = asyncio.run(tools()['g6_cloud_grant']('notes', 'codex', SimpleNamespace(session=object())))
    assert reply['error'].startswith('[G6_E_CLOUD_CONSENT_INPUT] Use a provider id')
    assert 'blocked before any state change' in reply['rollback_or_containment']
    assert not policy.ledger_path().exists()


def test_m1_repair_retains_notice_only_for_consent_code():
    from g6.core.guidance_builders import blocked_reply
    policy.revoke('unrelated', P)
    repair.declined(None, 'notes', P, 'declined')
    source = policy.Source.text('notes', 'record', 'synthetic')
    assert repair.consent_block(None, (source,), P)['step'].startswith(WORDS + ' The person declined')
    with policy.collect_sources() as capture:
        capture.client = (P, None)
        capture.refused_provider = P
        capture.sources.append(source)
        block = repair.block('g6_review_patch', blocked_reply('[G6_E_INPUT_VALIDATION] synthetic'))
    assert block['code'] == 'G6_E_INPUT_VALIDATION'
    assert 'Automatic sharing' not in block['step']


@pytest.mark.parametrize('answer', ['decline', 'cancel'])
def test_n7_knowledge_add_carries_only_recorded_no_note(tmp_path, monkeypatch, answer):
    from fastmcp import Client
    from fastmcp.client.elicitation import ElicitResult
    from mcp.types import Implementation
    from g6.mcp import build_server
    from tests.knowledge.corpus.rig import make, serve
    rig = make(tmp_path, monkeypatch)
    serve(rig, monkeypatch)
    async def person(message, response_type, params, context):
        return {'value': 'Person'} if message.startswith('Index this folder') else ElicitResult(action=answer)
    async def run():
        async with Client(build_server(), client_info=Implementation(name='codex', version='test'),
                          elicitation_handler=person) as client:
            return (await client.call_tool('g6_knowledge_add', {'path': str(rig.folder / 'docs'), 'share': True},
                                           raise_on_error=False)).structured_content
    result = asyncio.run(run())
    assert result['result']['sharing'] == ('declined' if answer == 'decline' else 'cancelled')
    if answer == 'decline':
        assert result['degradation_reason'] == WORDS + ' ' + WITHDRAWN
    else:
        assert 'Automatic sharing' not in result['degradation_reason']
        assert policy.suspensions() == []


def test_n1_legacy_grant_spelling_joins_canonical_decisions(tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir()
    scope = policy.repository_source(repo)
    legacy(scope, 'Codex', 'grant')
    assert policy.preview(scope, P)[0]
    granted_revision = policy.preview(scope, P)[1]
    legacy('unrelated', P)
    # LEAD NOTE 2026-12-01 (G-1): a withdrawn row keeps its own revision, so a grant accepted after a "no" is recorded.
    assert policy.preview(scope, P) == (False, granted_revision)


def test_n4_withdrawal_adds_no_per_grant_rows(tmp_path):
    for name in ('one', 'two'):
        repo = tmp_path / name
        repo.mkdir()
        grant(repo)
    with policy._locked() as ledger:
        before = len(ledger.entries())
    policy.revoke('unrelated', P)
    with policy._locked() as ledger:
        new = ledger.entries()[before:]
    assert [(r['kind'], r['body']['source']) for r in new] == [
        ('revoke', policy.SUSPENSION_SOURCE), ('revoke', 'unrelated')]
    assert policy.grants() == []


@pytest.mark.parametrize('negative', ['pending', 'failed'])
def test_k6_exact_supplied_input_survives_unrelated_no_with_prior_grant(monkeypatch, negative):
    text = 'exact synthetic input'
    ref = policy.Source.text(policy.input_source(text), 'argument', text)
    assert policy._grant(ref.source_id, P, '', 'person') == 'granted'
    if negative == 'pending':
        policy._NEGATIVES_IN_PROGRESS[policy._negative_home(), P] = 1
    else:
        def fail(*args):
            raise OSError('synthetic write failure')
        with monkeypatch.context() as patch:
            patch.setattr(policy, '_append', fail)
            with pytest.raises(llm.LLMError):
                policy.revoke('unrelated', P)
    if negative == 'failed':
        # LEAD NOTE 2026-12-02 (follow-up ruling H-1, owner ruling 12-01 "a no withdraws them all"): after an unsaved
        # no, an earlier-granted input's supplied bytes no longer go out.
        with pytest.raises(llm.LLMError):
            with policy.admission(P, (ref,), policy.sha256(text), supplied=(ref.source_id,)):
                pass
        return
    with policy.admission(P, (ref,), policy.sha256(text), supplied=(ref.source_id,)):
        pass
    assert policy.disclosures()[-1]['sources'][0]['basis'] == 'client-supplied'


def test_n3_reserved_named_veto_is_not_an_unnamed_suspension(monkeypatch):
    def fail(*args):
        raise OSError('synthetic write failure')
    monkeypatch.setattr(policy, '_append', fail)
    with pytest.raises(llm.LLMError):
        policy.revoke(policy.SUSPENSION_SOURCE, 'cloud:unknown')
    assert policy.unsaved_negative(policy.SUSPENSION_SOURCE, 'cloud:unknown') == 'revocation'
    assert policy.unsaved_suspension('cloud:unknown') == ''
    assert not policy.suspended('cloud:unknown')


def test_d2_regrant_dialog_opens_for_old_grant_after_failed_no(tmp_path, monkeypatch):
    repo = tmp_path / 'repo'
    repo.mkdir()
    grant(repo)
    def fail(*args):
        raise OSError('synthetic write failure')
    with monkeypatch.context() as patch:
        patch.setattr(policy, '_append', fail)
        with pytest.raises(llm.LLMError):
            policy.revoke('unrelated', P)
    asked = []
    async def accept(*args, **kwargs):
        asked.append(True)
        return Consent('accepted', 'person')
    monkeypatch.setattr(adapter, 'request_consent', accept)
    scope = policy.repository_source(repo)
    ctx = SimpleNamespace(session=object())
    assert asyncio.run(adapter.request_grant(ctx, scope, P))['status'] == 'granted'
    assert asked == [True]
    assert send(repo) == 'grant'
    assert asyncio.run(adapter.request_grant(ctx, scope, P))['status'] == 'granted'
    assert asked == [True], 'a fresh process-recorded grant must not ask again'
