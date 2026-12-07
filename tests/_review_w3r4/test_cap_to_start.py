"""Controlled scheduling gap between the enclosing allowance cap and investigator entry.

Runs the actual investigate deadline computation; no repository copy, send or execution.
"""
from contextlib import contextmanager
from types import SimpleNamespace

from g6.core import keys
from g6.harness import completion_defaults as defaults, completion_loop as loop, investigator as inv


def exercise(tmp_path, monkeypatch, delay):
    now, reads, requests = [4490.0], [], []
    change = SimpleNamespace(repo=tmp_path)
    monkeypatch.setattr(keys, 'read', lambda: {})
    monkeypatch.setattr(loop, '_clock', lambda: now[0])
    monkeypatch.setattr(inv.time, 'monotonic', lambda: now[0])
    monkeypatch.setattr(loop.repo_tests, 'snapshot', lambda *args: {'calc.py': 'same'})
    monkeypatch.setattr(defaults, 'investigator_factory', lambda *args: factory)

    def client():
        reads.append(now[0])
        # First _client read selects the provider, second follows the wall_s cap.
        if len(reads) == 2:
            now[0] += delay
        return 'anthropic:claude_code'

    monkeypatch.setattr(defaults, '_client', client)
    monkeypatch.setattr(inv, '_prepare', lambda *args: ('add returns the sum', 'diff'))
    monkeypatch.setattr(inv, '_context', lambda *args: ({}, [], {}))

    @contextmanager
    def workspace(*args):
        yield tmp_path

    monkeypatch.setattr(inv, '_workspace', workspace)
    monkeypatch.setattr(inv, '_inventory', lambda *args: {})

    def session(request):
        requests.append((now[0], request.seconds))
        now[0] += request.seconds

    factory = inv.SessionFactory({'codex': lambda: inv.ScriptedSession([session])})
    token = loop._STOP_INVESTIGATION.set({'loop_ends': 4500.0})
    try:
        with defaults.client_scope('anthropic:claude_code', str(tmp_path), 'add returns the sum'):
            slot = loop._ensure_investigation(change, 'add returns the sum', caller=object())
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    return now[0], requests, slot['report']


def test_cap_to_start_gap_cannot_extend_enclosing_allowance(tmp_path, monkeypatch):
    finished, requests, report = exercise(tmp_path, monkeypatch, 5.0)
    assert finished <= 4500, ('relative capped wall budget restarted after cap-to-entry delay', requests, finished)
    assert not requests, 'only five seconds remained, below the ten-second entry minimum'


def test_control_immediate_entry_stays_inside_enclosing_allowance(tmp_path, monkeypatch):
    finished, requests, report = exercise(tmp_path, monkeypatch, 0.0)
    assert requests == [(4490.0, 10.0)] and finished == 4500.0
    assert report.stop_reason == 'wall-clock limit'
