"""Checks this review expected to pass (they do): concurrency, another process, real damaged state, history shapes,
and other spellings of an exactly granted repository. Offline: admission only, nothing is sent; a temporary home;
``G6_DISABLE_LLM`` is set in the child processes this file starts (they build no backend either).
"""
import json
import os
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

OWN = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)       # admission only: no backend is built in this process
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / 'workspace' / 'Repository-Long-Name'
    folder.mkdir(parents=True)
    return folder


def rooted_send(repo, provider=OWN, hold=None, admitted=None):
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (repo.parent,)
        policy.client_repository(repo)
        source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic file bytes')
        with policy.admission(provider, (source,), policy.sha256('payload'), calling_client=True):
            if admitted is not None:
                admitted.set()
            if hold is not None:
                hold.wait(30)
    return policy.disclosures()[-1]['sources'][0]['basis']


def tools():
    from g6.mcp import cloud_consent as adapter
    found = {}

    class Server:
        def tool(self):
            return lambda fn: found.setdefault(fn.__name__, fn)

    adapter.register(Server(), object)
    return found


CHILD = r'''
import os, sys
os.environ['G6_DISABLE_LLM'] = '1'
from pathlib import Path
from g6.core import cloud_consent as policy, llm
llm.key_file.read = lambda: {}
action, repo = sys.argv[1], Path(sys.argv[2])
if action == 'revoke':
    print(policy.revoke('unrelated-name', 'openai:codex')['status'])
else:
    try:
        with policy.collect_sources() as capture:
            capture.client = ('openai:codex', object())
            capture.client_roots = (repo.parent,)
            policy.client_repository(repo)
            source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic file bytes')
            with policy.admission('openai:codex', (source,), policy.sha256('payload'), calling_client=True):
                pass
        print('admitted:' + policy.disclosures()[-1]['sources'][0]['basis'])
    except llm.LLMError as exc:
        print('refused:' + str(exc).split(':', 1)[0])
'''


def child(action, repo):
    done = subprocess.run([sys.executable, '-c', CHILD, action, str(repo)], capture_output=True, text=True, timeout=120,
                          env=dict(os.environ))
    assert done.returncode == 0, done.stderr[-800:]
    return done.stdout.strip().splitlines()[-1]


def test_another_process_that_never_saw_the_no_is_suspended_by_it(repo):
    assert child('send', repo) == 'admitted:calling_client'          # control: the child is exempt before the "no"
    policy.revoke('unrelated-name', OWN)
    assert child('send', repo) == 'refused:' + policy.REQUIRED


def test_a_no_made_in_another_process_suspends_this_one(repo):
    assert rooted_send(repo) == 'calling_client'
    assert child('revoke', repo) == 'revoked'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(repo)


def test_eight_revokes_at_once_all_land_and_the_chain_still_reads(repo):
    errors, replies = [], []

    def one(index):
        try:
            replies.append(policy.revoke(f'name-{index}', OWN if index % 2 else 'anthropic:claude_code'))
        except BaseException as exc:                 # noqa: BLE001 - collected for the assertion
            errors.append(exc)

    threads = [threading.Thread(target=one, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert not errors and len(replies) == 8
    rows = [json.loads(line) for line in policy.ledger_path().read_text(encoding='utf-8').splitlines()]
    assert len(rows) == 16                           # a suspension row and a named row for each
    assert {row['provider'] for row in policy.suspensions()} == {OWN, 'anthropic:claude_code'}
    for provider in (OWN, 'anthropic:claude_code'):
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            rooted_send(repo, provider)


def test_a_revoke_waits_for_the_send_that_is_out_and_the_next_send_is_refused(repo):
    hold, admitted, done = threading.Event(), threading.Event(), threading.Event()
    sender = threading.Thread(target=rooted_send, args=(repo,), kwargs={'hold': hold, 'admitted': admitted})
    sender.start()
    assert admitted.wait(30)
    revoker = threading.Thread(target=lambda: (policy.revoke('unrelated-name', OWN), done.set()))
    revoker.start()
    time.sleep(0.6)
    assert not done.is_set()                         # the "no" waits for the send that was admitted before it
    hold.set()
    sender.join(30)
    revoker.join(30)
    assert done.is_set()
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(repo)


@pytest.mark.parametrize('damage', ['truncated-last-line', 'garbage-head', 'head-missing', 'read-only-ledger'])
def test_a_no_that_meets_damaged_state_is_told_and_still_vetoes_once_the_state_reads_again(repo, damage):
    policy._grant('older-decision', 'openai:api', '', 'synthetic attribution')        # a ledger with one row
    assert rooted_send(repo) == 'calling_client'
    events, head = policy.ledger_path(), policy.ledger_path().with_name('head')
    good_events, good_head = events.read_bytes(), head.read_bytes()
    try:
        if damage == 'truncated-last-line':
            events.write_bytes(good_events + b'{"seq": 2, "kind": "revo')
        elif damage == 'garbage-head':
            head.write_bytes(b'not-a-hash')
        elif damage == 'head-missing':
            head.unlink()
        else:
            os.chmod(events, stat.S_IREAD)           # this test's own temporary file; restored below
        reply = tools()['g6_cloud_revoke']('unrelated-name', OWN)
        # LEAD NOTE 2026-12-01 (D-4): the process also refuses earlier grants, and the words say so.
        assert reply['error'] == ('[G6_E_CLOUD_CONSENT_STATE] The revocation could not be saved. '
                                  'This process will refuse automatic sharing with openai:codex until it ends. '
                                  'It refuses earlier grants for openai:codex too; a source the person grants again '
                                  'in this process can be shared. Tell the person.')
        with pytest.raises(llm.LLMError):            # unreadable or unwritable state refuses, or the veto does
            rooted_send(repo)
    finally:
        os.chmod(events, stat.S_IREAD | stat.S_IWRITE)
        events.write_bytes(good_events)
        head.write_bytes(good_head)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(repo)                            # the state reads again: the process veto still holds
    assert policy.suspensions() == []                # and nothing claims it was recorded


def test_history_shapes_none_is_skipped(repo, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(policy, '_time', lambda: '1999-01-01T00:00:00+00:00')      # a clock set backwards
        policy.revoke('unrelated-name', OWN)
    scope = policy.repository_source(repo.parent / 'another')
    with policy._locked() as ledger:                 # rows a hand or another version could have written
        policy._append(ledger, 'grant', {'source': policy.SUSPENSION_SOURCE, 'provider': OWN, 'time': policy._time(),
                                         'attribution_sha256': policy.sha256('x')})
        for index in range(150):                     # a long history of later grants, some repeated
            policy._append(ledger, 'grant', {'source': scope if index % 2 else 'unrelated-name', 'provider': OWN,
                                             'time': policy._time(), 'attribution_sha256': policy.sha256('x')})
    assert policy.suspended(OWN)
    assert policy.suspensions() == [{'provider': OWN, 'since': '1999-01-01T00:00:00+00:00'}]
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(repo)
    assert policy._grant('G6_CALLING_CLIENT_SUSPENDED', OWN, '', 'synthetic attribution') == 'granted'   # another id
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(repo)


def short_name(path):
    import ctypes
    buffer = ctypes.create_unicode_buffer(1024)
    size = ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 1024)
    return buffer.value if size else str(path)


def spellings(repo):
    text = str(repo)
    yield 'trailing-separator', text + os.sep
    yield 'dot-dot', str(repo / 'inner' / '..')
    yield 'dot', str(repo / '.')
    yield 'forward-slashes', repo.as_posix()
    if os.name == 'nt':
        yield 'upper-case', text.upper()
        yield 'lower-case', text.lower()
        yield 'drive-letter-case', text[0].swapcase() + text[1:]
        yield 'short-name', short_name(repo)
        yield 'verbatim-prefix', '\\\\?\\' + text
        yield 'administrative-share', '\\\\localhost\\' + text[0] + '$' + text[2:]
        yield 'junction', str(repo.parent / 'link-to-repository')


def test_other_spellings_of_a_granted_repository_revoke_it_or_are_refused_in_words(repo, tmp_path):
    scope = policy.repository_source(repo)
    link = repo.parent / 'link-to-repository'
    if os.name == 'nt':
        import _winapi
        _winapi.CreateJunction(str(repo), str(link))
    outcomes = {}
    try:
        for label, spelling in spellings(repo):
            assert policy._grant(scope, OWN, policy.preview(scope, OWN)[1], 'synthetic attribution') == 'granted'
            assert rooted_send(repo) == 'grant'
            try:
                reply = policy.revoke(spelling, OWN)
            except policy.NegativeNameRefused:
                outcomes[label] = 'name refused in words'
                continue
            assert reply['status'] == 'revoked'
            try:
                outcomes[label] = 'still sent on ' + rooted_send(repo)
            except llm.LLMError:
                outcomes[label] = 'revoked the grant'
    finally:
        if os.name == 'nt':
            os.rmdir(link)                           # the junction itself, never its target
    print(json.dumps(outcomes, indent=1))
    assert not [label for label, outcome in outcomes.items() if outcome.startswith('still sent')], outcomes
