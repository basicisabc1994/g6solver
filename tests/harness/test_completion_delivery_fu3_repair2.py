# SPDX-License-Identifier: Apache-2.0
"""Stop receipts follow flushed output; durable work survives step contention.

Real handlers, retained writes, process death and OS locks; synthetic reviews.
"""
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

from g6.harness import completion_hook as hook, completion_loop as loop


# Reuse the established offline fixture without importing reviewer code.
_spec = importlib.util.spec_from_file_location(
    'repair1_delivery', Path(__file__).with_name('test_completion_delivery_fu3_repair1.py'))
_support = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_support)
Delivery = _support.Delivery


@pytest.fixture
def delivery(tmp_path, monkeypatch):
    return Delivery(tmp_path, monkeypatch)


def abandon_prompt(h, monkeypatch):
    def lost(*args, **kwargs):
        raise RuntimeError('undelivered prompt')

    with monkeypatch.context() as patches:
        patches.setattr(hook, '_context', lost)
        with pytest.raises(RuntimeError, match='undelivered prompt'):
            h.prompt()


def child_setup(h):
    return f'''
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import pytest
spec = importlib.util.spec_from_file_location('delivery_checks', {str(Path(__file__).resolve())!r})
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)
patches = pytest.MonkeyPatch()
h = checks.Delivery(Path({str(h.root)!r}), patches, initialize=False)
hook, loop = checks.hook, checks.loop
'''


def run_stop(h, monkeypatch, stdout):
    monkeypatch.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(h.event).encode())))
    monkeypatch.setattr(sys, 'stdout', stdout)
    return hook.main(['stop'])


@pytest.mark.parametrize('boundary', ['write', 'flush', 'receipt'])
def test_stop_process_death_at_output_boundary_keeps_report(delivery, monkeypatch, boundary):
    """Killing after an OS write, before flush, cannot acknowledge a report.

    At receipt publication the output must already be flushed and readable.
    Publishing the receipt during on_stop makes the receipt case lose output.
    """
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    marker = h.root / 'boundary'
    code = child_setup(h) + f'''
marker = Path({str(marker)!r})
real_stdout = sys.stdout
control = sys.stdin
def pause():
    marker.write_text('ready', encoding='ascii')
    control.buffer.read(1)
class Output:
    def write(self, text):
        if {boundary!r} == 'write':
            os.write(real_stdout.fileno(), text.encode())
            pause()
        return real_stdout.write(text)
    def flush(self):
        if {boundary!r} == 'flush':
            pause()
        real_stdout.flush()
sys.stdout = Output()
real_replace = os.replace
def replace(source, target):
    real_replace(source, target)
    if Path(target) == h.run / 'prompt_handoff.json':
        if 'produced_sequence' in hook._prompt_handoffs(h.run)[0]:
            if {boundary!r} == 'receipt':
                pause()
patches.setattr(os, 'replace', replace)
patches.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(h.event).encode())))
raise SystemExit(hook.main(['stop']))
'''
    process = subprocess.Popen([sys.executable, '-B', '-c', code], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 20
        while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert marker.exists(), 'child did not reach the requested write boundary'
        process.kill()
        stdout, stderr = process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=10)
    assert not stderr, stderr.decode(errors='replace')
    routes = hook._prompt_handoffs(h.run)
    assert routes
    if boundary == 'receipt':
        assert 'OLD REPORT' in stdout.decode(), 'receipt published before stdout was written and flushed'
        assert 'produced_sequence' in routes[0]
        assert 'OLD REPORT' not in str(hook.on_stop(h.event))
    else:
        assert 'produced_sequence' not in routes[0], 'unflushed reply must leave its handoff live'
        assert 'OLD REPORT' in str(hook.on_stop(h.event))


@pytest.mark.parametrize('boundary', ['write', 'flush'])
def test_failed_stop_output_keeps_handoff_live(delivery, monkeypatch, boundary):
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)

    class BrokenOutput(io.StringIO):
        def write(self, text):
            if boundary == 'write':
                raise BrokenPipeError('output write failed')
            return super().write(text)

        def flush(self):
            raise BrokenPipeError('output flush failed')

    with monkeypatch.context() as patches:
        with pytest.raises(BrokenPipeError):
            run_stop(h, patches, BrokenOutput())
    assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]
    assert 'OLD REPORT' in str(hook.on_stop(h.event))


def test_direct_stop_return_cannot_retire_an_unwritten_reply(delivery, monkeypatch):
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    assert 'OLD REPORT' in str(hook.on_stop(h.event))
    assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]
    assert 'OLD REPORT' in str(hook.on_stop(h.event))


def test_recovered_switch_then_busy_step_reports_deferred_work(delivery):
    h = delivery
    h.finish()
    code = child_setup(h) + '''
real = os.replace
def die(source, target):
    real(source, target)
    if Path(target) == h.run / 'prompt_handoff.json':
        os._exit(73)
patches.setattr(os, 'replace', die)
h.prompt()
'''
    killed = subprocess.run([sys.executable, '-B', '-c', code], capture_output=True, text=True, timeout=20)
    assert killed.returncode == 73, killed.stderr
    assert hook._task(h.run) == h.binding
    fresh = hook._prompt_handoffs(h.run)[-1]['next']
    with loop._held(hook.current('s', fresh)):
        reply = hook.on_stop(h.event)
    assert hook._task(h.run) == fresh
    assert 'OLD REPORT' in str(reply)
    assert loop.ALREADY_RUNNING not in str(reply)
    assert 'deferred' in str(reply).lower() and 'later' in str(reply).lower()


def test_acknowledged_report_then_busy_step_reports_deferred_work(delivery):
    h = delivery
    h.finish()
    assert 'OLD REPORT' in str(h.prompt())
    fresh = hook._task(h.run)
    with loop._held(hook.current('s', fresh)):
        reply = hook.on_stop(h.event)
    assert not hook._prompt_handoffs(h.run)
    assert loop.ALREADY_RUNNING not in str(reply)
    assert 'deferred' in str(reply).lower()


def test_recovery_with_busy_prior_and_current_steps_still_reports_work(delivery, monkeypatch):
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    fresh = hook._task(h.run)
    # Replay an interrupted projection with the same checked handoff.
    loop.completion_record.write_retained(h.run / 'task.json', json.dumps(h.binding).encode())
    with loop._held(h.run), loop._held(hook.current('s', fresh)):
        reply = hook.on_stop(h.event)
    assert hook._task(h.run) == fresh
    assert loop.ALREADY_RUNNING not in str(reply)
    assert 'deferred' in str(reply).lower()


def test_busy_step_without_durable_work_keeps_no_work_reply(delivery):
    h = delivery
    with loop._held(h.run):
        reply = hook.on_stop(h.event)
    assert reply == {'systemMessage': loop.ALREADY_RUNNING}


def test_published_handoff_then_busy_step_reports_deferred_work(delivery):
    h = delivery
    h.finish()
    sequence = hook._hook_sequence(h.event)
    hook._queue_join(h.run, h.binding, 'queued instruction', sequence)
    with loop._held(hook.current('s', {**h.binding, 'run': 1})):
        reply = hook.on_stop(h.event)
    assert hook._task(h.run)['task'] == 'task\n\nqueued instruction'
    assert hook._prompt_handoffs(h.run)
    assert 'OLD REPORT' in str(reply)
    assert loop.ALREADY_RUNNING not in str(reply)
    assert 'deferred' in str(reply).lower()


def test_completed_step_then_busy_delivery_does_not_claim_no_work(delivery, monkeypatch):
    h = delivery
    real = loop.advance
    held = []

    def completed(*args, **kwargs):
        step = real(*args, **kwargs)
        lock = loop._held(h.run)
        lock.__enter__()
        held.append(lock)
        return step

    monkeypatch.setattr(loop, 'advance', completed)
    try:
        reply = hook.on_stop(h.event)
    finally:
        for lock in held:
            lock.__exit__(None, None, None)
    assert loop._finish_record(h.run) is not None
    assert loop.ALREADY_RUNNING not in str(reply)
    assert 'deferred' in str(reply).lower()


def test_flushed_stop_receipt_missing_produced_for_retires(delivery, monkeypatch):
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    output = io.StringIO()
    with monkeypatch.context() as patches:
        assert run_stop(h, patches, output) == 0
    assert 'OLD REPORT' in output.getvalue()
    route = hook._prompt_handoffs(h.run)[0]
    assert 'produced_sequence' in route and 'produced_for' not in route
    assert 'OLD REPORT' not in str(hook.on_stop(h.event))
    assert not hook._prompt_handoffs(h.run)


def test_receipt_contention_after_flush_keeps_output_and_live_route(delivery, monkeypatch):
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    held = []

    class Output(io.StringIO):
        def flush(self):
            lock = hook._one_prompt(h.run)
            lock.__enter__()
            held.append(lock)
            super().flush()

    output = Output()
    try:
        with monkeypatch.context() as patches:
            assert run_stop(h, patches, output) == 0
    finally:
        for lock in held:
            lock.__exit__(None, None, None)
    assert 'OLD REPORT' in output.getvalue()
    assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]
    assert 'OLD REPORT' in str(hook.on_stop(h.event))


def test_prompt_receipt_written_during_flush_is_not_overwritten(delivery, monkeypatch):
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)

    class Output(io.StringIO):
        def flush(self):
            assert 'OLD REPORT' in str(h.prompt())
            super().flush()

    with monkeypatch.context() as patches:
        assert run_stop(h, patches, Output()) == 0
    route = hook._prompt_handoffs(h.run)[0]
    assert route['produced_for'] == 'durable instruction'
    assert 'OLD REPORT' in str(h.prompt())


def test_codex_stop_flush_publishes_receipt(delivery, monkeypatch):
    from g6.harness import codex_hooks

    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    # Keep the fixture's session while exercising the real adapter and writer.
    monkeypatch.setattr(codex_hooks, 'normalize', lambda *a: h.event)
    monkeypatch.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(b'{}')))
    output = io.StringIO()
    with monkeypatch.context() as patches:
        patches.setattr(sys, 'stdout', output)
        assert codex_hooks.main(['stop']) == 0
    assert 'OLD REPORT' in output.getvalue()
    assert 'produced_sequence' in hook._prompt_handoffs(h.run)[0]
    assert 'OLD REPORT' not in str(hook.on_stop(h.event))
