"""Amendment 1: durable, clock-free hook order and clock-era handoff migration."""
from contextlib import nullcontext
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

import pytest

from g6.harness import completion_defaults as defaults, completion_hook as hook, completion_loop as loop
from g6.harness.workflow import policy


@pytest.fixture
def session(monkeypatch):
    root = Path(__file__).resolve().parents[2] / '.build' / 'home' / ('am1-' + uuid.uuid4().hex)
    root.mkdir(parents=True)
    monkeypatch.setenv('G6_HOME', str(root))
    return {'session_id': 'am1', 'cwd': str(root)}


@pytest.fixture
def delivery(session, monkeypatch):
    """Real retained reports and handlers, with every host/review path disabled."""
    root = Path(session['cwd'])

    def forbidden(*a, **k):
        raise AssertionError('No model review or preparation is authorised')

    for obj, name, replacement in (
        (loop, '_patch_now', lambda *a: 'patch'),
        (loop, '_unconfined_again', lambda *a: False),
        (loop, 'settle', lambda: None),
        (loop, 'critic_host', lambda: None),
        (loop, '_final_review', forbidden),
        (loop, 'prepare', forbidden),
        (defaults, 'blocking_enabled', lambda: True),
        (defaults, 'consent_notice', lambda: ''),
        (policy, 'enabled', lambda: (False, 'fixture')),
        (hook, '_hook_entry', lambda *a, **k: nullcontext()),
        (hook, '_accepted_prompt', lambda *a, **k: nullcontext()),
        (hook, '_here', lambda *a: (root, 'base')),
        (hook, '_hint', lambda *a: ''),
        (hook, '_session_summary', lambda *a: ''),
    ):
        monkeypatch.setattr(obj, name, replacement)
    run = hook.folder(session['session_id'])
    run.mkdir(parents=True)
    binding = loop._task_binding(root, 'task', 'base')
    loop.completion_record.write_retained(run / 'task.json', json.dumps(binding).encode())
    loop._finish(run, {'task_binding': binding}, 'OLD REPORT', patch='patch', ending='clean')
    return session


def prompt(event):
    return json.dumps(hook.on_prompt({**event, 'prompt': 'new task'}))


def fresh_process(event, *, crash=False):
    code = (
        'import os, time; from g6.harness import completion_hook as hook; '
        'time.monotonic_ns = lambda: 1; '
        f"print(hook._hook_sequence({event!r}), flush=True); "
        + ('os._exit(0)' if crash else '')
    )
    result = subprocess.run([sys.executable, '-X', 'utf8', '-c', code], env=os.environ.copy(),
                            capture_output=True, text=True, timeout=20, check=True)
    return int(result.stdout.strip())


def test_back_to_back_events_never_tie(session, monkeypatch):
    monkeypatch.setattr(time, 'monotonic_ns', lambda: 7)
    first = hook._hook_sequence(session)
    second = hook._hook_sequence(session)
    assert second > first, 'back-to-back events tied'


def test_fresh_process_continues_session_order(session, monkeypatch):
    monkeypatch.setattr(time, 'monotonic_ns', lambda: 9000)
    first = hook._hook_sequence(session)
    assert fresh_process(session) > first, 'fresh process moved session order backwards'


def test_reboot_does_not_strand_delivered_handoff(delivery, monkeypatch):
    monkeypatch.setattr(time, 'monotonic_ns', lambda: 9000)
    assert 'OLD REPORT' in prompt(delivery)
    monkeypatch.setattr(time, 'monotonic_ns', lambda: 1)
    hook.on_tool(delivery)
    assert 'OLD REPORT' not in prompt(delivery), 'reboot stranded the delivered handoff'


def test_repair1_tickets_continue_above_existing_numbers(session, monkeypatch):
    tickets = hook.folder(session['session_id']) / '.hook_order'
    tickets.mkdir(parents=True)
    for number in range(1, 6):
        (tickets / str(number)).touch()
    monkeypatch.setattr(time, 'monotonic_ns', lambda: 1)
    assert hook._hook_sequence(session) > 5, 'repair 1 ticket numbers were reused'


def test_clock_sized_handoff_needs_fresh_delivery_evidence(delivery, monkeypatch):
    monkeypatch.setattr(time, 'monotonic_ns', lambda: 9000)
    assert 'OLD REPORT' in prompt(delivery)
    run = hook.folder(delivery['session_id'])
    handoffs = hook._prompt_handoffs(run)
    handoffs[0]['produced_sequence'] = 10**12 + 1
    hook._write_prompt_handoffs(run, handoffs)
    monkeypatch.setattr(time, 'monotonic_ns', lambda: 10**12 + 2)
    hook.on_tool(delivery)
    assert hook._prompt_handoffs(run), 'clock-sized evidence acknowledged a legacy handoff'
    assert 'OLD REPORT' in prompt(delivery)
    assert hook._prompt_handoffs(run)[0]['produced_sequence'] <= 10**12
    hook.on_tool(delivery)
    assert 'OLD REPORT' not in prompt(delivery)


def test_crashed_process_keeps_its_allocated_number(session, monkeypatch):
    crashed = fresh_process(session, crash=True)
    monkeypatch.setattr(time, 'monotonic_ns', lambda: 1)
    assert hook._hook_sequence(session) > crashed, 'crashed process lost its allocated number'


def test_clock_era_tickets_do_not_seed_clock_sized_counters(session, monkeypatch):
    tickets = hook.folder(session['session_id']) / '.hook_order'
    tickets.mkdir(parents=True)
    (tickets / str(10**12 + 1)).touch()
    monkeypatch.setattr(time, 'monotonic_ns', lambda: 10**12 + 2)
    assert 0 < hook._hook_sequence(session) <= 10**12, 'clock-era tickets poisoned counter order'
