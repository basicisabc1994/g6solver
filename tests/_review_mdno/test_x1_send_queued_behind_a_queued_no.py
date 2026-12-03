"""X-1 (N-11 in the report; decided by timing in each trial): a send that STARTS after the person's "no" was made can be
admitted while that "no" waits for the lock.

``_record_negative`` records nothing, in the ledger or in memory, until it holds the consent lock, and the lock keeps
no order among the threads waiting for it (``_take``: a ``Condition.notify_all``; whichever waiter re-takes ``_TAKEN``
first makes the next ``_Lock``). A "no" made while a send is out waits, as documented ("an admitted in-flight send
finishes before revocation returns"). A send from another thread that starts AFTER that "no" waits beside it; when the
first send ends, either may go first. When the later send wins it is admitted on ``calling_client`` and goes out after
the person said "no". A process veto set on entry to ``_record_negative`` (before waiting for the lock) would refuse it.

Each trial is decided by timing: in the review's runs the later send won in 2 of 12 trials of a probe and in 3 and 4
of 30 here (the two runs whose counts were read), and this 30-trial test failed in 8 runs of 8. A thread that sends
back to back with no other waiter did NOT
overtake the "no" in 4 runs of 10 sends. A run in which no trial loses would pass. Offline: admission only; temporary
homes.
"""
import threading
import time

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

OWN = 'openai:codex'
TRIALS = 30


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)       # admission only: no backend is built in this file
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.chdir(tmp_path)


def send(repo, hold=None, admitted=None, out=None):
    try:
        with policy.collect_sources() as capture:
            capture.client = (OWN, object())
            capture.client_roots = (repo.parent,)
            policy.client_repository(repo)
            source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic file bytes')
            with policy.admission(OWN, (source,), policy.sha256('payload'), calling_client=True):
                if admitted is not None:
                    admitted.set()
                if hold is not None:
                    hold.wait(30)
        result = 'admitted'
    except llm.LLMError as exc:
        result = 'refused ' + str(exc).split(':')[0]
    if out is not None:
        out.append(result)
    return result


def trial(tmp_path, monkeypatch, index, *, a_send_is_out):
    monkeypatch.setenv('G6_HOME', str(tmp_path / f'home-{index}-{a_send_is_out}'))
    repo = tmp_path / f'workspace-{index}-{a_send_is_out}' / 'repository'
    repo.mkdir(parents=True)
    hold, admitted, later = threading.Event(), threading.Event(), []
    threads = []
    if a_send_is_out:
        threads.append(threading.Thread(target=send, args=(repo, hold, admitted)))
        threads[0].start()
        assert admitted.wait(30)
    threads.append(threading.Thread(target=policy.revoke, args=('unrelated-name', OWN)))
    threads[-1].start()
    time.sleep(0.2)                              # the "no" is in the policy: done, or waiting for the send that is out
    threads.append(threading.Thread(target=send, args=(repo, None, None, later)))
    threads[-1].start()                          # a send that starts after the "no" was made
    time.sleep(0.2)
    hold.set()
    for thread in threads:
        thread.join(60)
    return later[0]


def test_control_with_no_send_out_the_later_send_is_always_refused(tmp_path, monkeypatch):
    outcomes = [trial(tmp_path, monkeypatch, index, a_send_is_out=False) for index in range(5)]
    assert outcomes == ['refused ' + policy.REQUIRED] * 5


def test_a_send_that_starts_after_the_no_was_made_is_never_admitted(tmp_path, monkeypatch):
    outcomes = [trial(tmp_path, monkeypatch, index, a_send_is_out=True) for index in range(TRIALS)]
    print(f'later sends admitted after the "no" was made: {outcomes.count("admitted")} of {TRIALS}')
    assert outcomes.count('admitted') == 0
