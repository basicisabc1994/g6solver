"""F-5: while a "no" for P waits for the consent lock, this process refuses grant and calling-client bases for P (N-11;
the specification: "While it waits, this process refuses both grant and calling-client bases for that provider"). The
grant tool's look-up does not read that count: ``request_grant`` asks ``preview``, whose ``_decision`` ignores a "no"
in progress. ``preview`` and the waiting "no" both wait for the lock, and the lock keeps no order among waiters. When
``preview`` wins, the tool answers ``granted`` for a source whose grant was made BEFORE the "no", without a dialog; the
"no" then lands and withdraws that very grant, and the source is refused, although the grant tool's last answer, made
after the person's "no", was that it is granted.

Each trial: a send of another source is out (holding the lock); the person's revoke starts and is counted; then
``g6_cloud_grant`` is asked, from another thread, for a source granted earlier; the send ends. Each trial is decided by
timing, as review 1's X-1 was, so a run in which ``preview`` never wins would pass. Offline: admission only, a
temporary home per trial; the dialog is scripted and records whether it was asked.
"""
import asyncio
import threading
import time
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm
from g6.mcp import cloud_consent as adapter
from g6.mcp.consent import Consent

OWN = 'openai:codex'
TRIALS = 30


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {})
    monkeypatch.setattr(policy, '_FRESH_GRANTS', {})
    monkeypatch.chdir(tmp_path)


def send(source):
    ref = policy.Source.text(source, 'file', 'synthetic file bytes')
    with policy.admission(OWN, (ref,), policy.sha256('payload')):
        pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def trial(monkeypatch, home, *, no_first):
    monkeypatch.setenv('G6_HOME', str(home))
    assert policy._grant('earlier-source', OWN, '', 'synthetic attribution') == 'granted'
    assert policy._grant('held-source', OWN, '', 'synthetic attribution') == 'granted'
    asked = []

    async def accept(*args, **kwargs):
        asked.append(True)
        return Consent('accepted', 'synthetic attribution')

    monkeypatch.setattr(adapter, 'request_consent', accept)
    held, release, errors, revoked, answer = threading.Event(), threading.Event(), [], {}, {}

    def sender():
        try:
            ref = policy.Source.text('held-source', 'file', 'synthetic')
            with _hold(ref):
                held.set()
                assert release.wait(10)
        except BaseException as exc:
            errors.append(exc)

    def negative():
        try:
            revoked.update(policy.revoke('unrelated', OWN))
        except BaseException as exc:
            errors.append(exc)

    def ask():
        try:
            answer.update(asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'earlier-source', OWN)))
        except BaseException as exc:
            errors.append(exc)

    out = threading.Thread(target=sender)
    out.start()
    assert held.wait(10)
    threads = []
    if no_first:
        threads.append(threading.Thread(target=negative))
        threads[-1].start()
        deadline = time.monotonic() + 10
        while not any(policy._NEGATIVES_IN_PROGRESS.values()) and time.monotonic() < deadline:
            time.sleep(0.005)
        assert any(policy._NEGATIVES_IN_PROGRESS.values())     # the "no" is made and counted, waiting for the lock
    threads.append(threading.Thread(target=ask))
    threads[-1].start()
    time.sleep(0.05)                                           # the grant tool's look-up now waits for the lock too
    release.set()
    out.join(10)
    for thread in threads:
        thread.join(10)
    assert not errors, errors
    if no_first:
        assert revoked['status'] == 'revoked'
    try:
        still = send('earlier-source')
    except llm.LLMError:
        still = 'refused'
    return answer, asked, still


def _hold(ref):
    return policy.admission(OWN, (ref,), policy.sha256('payload'))


def test_control_with_no_no_the_grant_tool_answers_granted_and_the_grant_stays(monkeypatch, tmp_path):
    answer, asked, still = trial(monkeypatch, tmp_path / 'home', no_first=False)
    assert answer['status'] == 'granted' and asked == [] and still == 'grant'


def test_a_granted_answer_given_after_the_no_was_made_is_still_true_once_the_no_lands(monkeypatch, tmp_path):
    held_up = []
    for number in range(TRIALS):
        answer, asked, still = trial(monkeypatch, tmp_path / f'home-{number}', no_first=True)
        if answer.get('status') == 'granted' and not asked and still != 'grant':
            held_up.append(number)
    print(f'trials in which the tool answered "granted" without a dialog and the source was then refused: '
          f'{len(held_up)} of {TRIALS}')
    assert held_up == []
