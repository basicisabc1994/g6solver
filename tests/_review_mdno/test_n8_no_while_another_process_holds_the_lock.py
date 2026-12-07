"""N-8 (Windows): a "no" that arrives while another G6 process has a send out for more than ten seconds is not recorded.

``core/cloud_consent.py`` says: "An OS lock serialises reading, disclosure and sending with revocation; an admitted
in-flight send finishes before revocation returns." Inside one process a revoke waits for the send, however long. Across
processes the wait is ``msvcrt.locking(..., LK_LOCK, ...)``, which gives up after ten tries one second apart; POSIX
``flock`` waits. An admitted send holds that lock for as long as the model takes, so on Windows any "no" made in one G6
process (one MCP server per client is the ordinary layout) while another has a model call out for over ten seconds
fails: nothing is written, this process keeps a veto until it ends, and the process that was sending, and every later
one, stays exempt. The specification states the cost of an unsaved veto, not that ten seconds of ordinary contention
causes one, nor that the behaviour differs by platform. Offline: the child only holds the lock file of this test's
temporary home (it imports nothing of G6, sends nothing); it ends by itself and is waited for.
"""
import os
import subprocess
import sys
import time

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

OWN = 'openai:codex'
pytestmark = pytest.mark.skipif(os.name != 'nt', reason='flock waits; the ten-second limit is msvcrt.locking')

HOLDER = r'''
import msvcrt, os, sys, time
descriptor = os.open(sys.argv[1], os.O_CREAT | os.O_RDWR, 0o600)
msvcrt.locking(descriptor, msvcrt.LK_LOCK, 1)          # what an admitted send holds while its model call is out
print('held', flush=True)
time.sleep(float(sys.argv[2]))
os.lseek(descriptor, 0, os.SEEK_SET)
msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
os.close(descriptor)
'''


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)       # the revoke policy only: no backend is built in this file
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.chdir(tmp_path)


def holding(seconds):
    folder = policy._folder()
    holder = subprocess.Popen([sys.executable, '-c', HOLDER, str(folder / 'mutex'), str(seconds)],
                              stdout=subprocess.PIPE, text=True)
    assert holder.stdout.readline().strip() == 'held'
    return holder


def test_control_a_no_waits_for_a_send_of_another_process_that_ends_within_ten_seconds():
    holder = holding(3)
    try:
        started = time.monotonic()
        assert policy.revoke('unrelated-name', OWN)['status'] == 'revoked'
        assert time.monotonic() - started >= 2
    finally:
        holder.wait(30)
    assert [row['provider'] for row in policy.suspensions()] == [OWN]


def test_a_no_waits_for_a_send_of_another_process_that_takes_longer_than_ten_seconds():
    holder = holding(14)
    try:
        started = time.monotonic()
        try:
            reply = policy.revoke('unrelated-name', OWN)
        except llm.LLMError as exc:
            reply = {'status': 'failed after %.0f s: %s' % (time.monotonic() - started, exc)}
    finally:
        holder.wait(30)
    print('reply:', reply)
    assert reply['status'] == 'revoked'                     # observed: could not be saved, after about ten seconds
    assert [row['provider'] for row in policy.suspensions()] == [OWN]
