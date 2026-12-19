
import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("REVIEW_REVISION"):
    _review_pytest.skip("review-time test: needs REVIEW_REVISION", allow_module_level=True)

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import uuid

import pytest

from support import Delivery, hook, loop
from g6.workspace._envelope import WorkspaceRefused, OUTSIDE_ROOT

HERE = Path(__file__).resolve().parent


@pytest.fixture
def delivery(monkeypatch):
    root = HERE / 'cases' / (os.environ['REVIEW_REVISION'][:8] + '-' + uuid.uuid4().hex)
    root.mkdir(parents=True)
    return Delivery(root, monkeypatch)


def test_snapshot_is_named_revision():
    assert str(HERE / 'snapshots' / os.environ['REVIEW_REVISION']) in hook.__file__


def test_A_stop_late_prompt_contention_does_not_claim_no_work(delivery, monkeypatch):
    h = delivery
    real = hook._stop_bound
    held = []

    def after_report(*a, **k):
        result = real(*a, **k)
        assert 'REVIEWED: task' in str(result)
        lock = hook._one_prompt(h.run)
        lock.__enter__()
        held.append(lock)
        return result

    monkeypatch.setattr(hook, '_stop_bound', after_report)
    try:
        reply = hook.on_stop(h.event)
    finally:
        for lock in held:
            lock.__exit__(None, None, None)
    assert loop._finish_record(h.run) is not None
    monkeypatch.setattr(hook, '_stop_bound', real)
    assert 'REVIEWED: task' in str(hook.on_stop(h.event))
    assert loop.ALREADY_RUNNING not in str(reply), 'Stop wrote and acknowledged a report but replied that it did nothing'


def test_A_terminal_stop_step_contention_delivers_without_new_hook(delivery, monkeypatch):
    h = delivery
    real = loop.advance
    held = []

    def after_advance(*a, **k):
        step = real(*a, **k)
        lock = loop._held(h.run)
        lock.__enter__()
        held.append(lock)
        return step

    monkeypatch.setattr(loop, 'advance', after_advance)
    try:
        reply = hook.on_stop(h.event)
    finally:
        for lock in held:
            lock.__exit__(None, None, None)
    # This was the terminal Stop; release of the other writer causes no hook.
    assert 'REVIEWED: task' in str(reply), 'terminal Stop released the turn without its completed report or a scheduled retry'


def test_A_prompt_late_contention_after_task_switch_does_not_claim_no_work(delivery, monkeypatch):
    h = delivery
    h.finish()
    held = []

    @contextmanager
    def entry(*args, **kwargs):
        yield None
        # Dispatch has released its prompt lock; another writer acquires it
        # before on_prompt records the rendered handoff's produced receipt.
        lock = hook._one_prompt(h.run)
        lock.__enter__()
        held.append(lock)

    with monkeypatch.context() as p:
        p.setattr(hook, '_hook_entry', entry)
        try:
            reply = h.prompt('durable instruction')
        finally:
            for lock in held:
                lock.__exit__(None, None, None)
    assert hook._task(h.run)['task'] == 'task\n\ndurable instruction'
    assert hook._prompt_handoffs(h.run)
    assert 'OLD REPORT' in str(h.prompt('durable instruction'))
    assert loop.ALREADY_RUNNING not in str(reply), 'prompt switched the task but replied that it did nothing'


def test_D_two_stops_interleaved_with_switch_deliver_once_per_reply(delivery, monkeypatch):
    h = delivery
    h.finish()
    real = loop.delivery_reply
    nested = []
    switched = False

    def interleaved(session, binding, step, **kwargs):
        nonlocal switched
        if not switched:
            switched = True
            h.prompt('next instruction')
            nested.append(hook.on_stop(h.event))
        return real(session, binding, step, **kwargs)

    monkeypatch.setattr(loop, 'delivery_reply', interleaved)
    reply = hook.on_stop(h.event)
    assert str(reply).count('OLD REPORT') == 1, reply


@pytest.mark.parametrize('surface', ['prompt', 'stop'])
def test_nonbusy_refusals_propagate(delivery, monkeypatch, surface):
    @contextmanager
    def refused(*a, **k):
        raise WorkspaceRefused(OUTSIDE_ROOT, 'synthetic nonbusy refusal')
        yield
    monkeypatch.setattr(loop, '_held', refused)
    with pytest.raises(WorkspaceRefused) as exc:
        delivery.prompt() if surface == 'prompt' else hook.on_stop(delivery.event)
    assert exc.value.code == OUTSIDE_ROOT


@pytest.mark.parametrize('queued', [False, True])
@pytest.mark.parametrize('target', ['prompt_join_task.json', 'prompt_input.json', 'prompt_input.sha256', 'task.json', 'task.sha256', 'prompt_pending.json'])
def test_C_crash_after_each_join_replace(delivery, queued, target):
    h = delivery
    if not queued and target == 'prompt_pending.json':
        pytest.skip('immediate join has no queue cleanup')
    if queued:
        with loop._held(h.run):
            h.prompt('durable instruction')
    setup = f'''
from pathlib import Path
import os
import pytest
from support import Delivery, hook, loop
p = pytest.MonkeyPatch()
h = Delivery(Path({str(h.root)!r}), p, initialize=False)
'''
    crash = setup + f'''
real = os.replace
def die(source, target):
    real(source, target)
    if Path(target) == h.run / {target!r}:
        os._exit(73)
p.setattr(os, 'replace', die)
{'hook.on_stop(h.event)' if queued else "h.prompt('durable instruction')"}
raise AssertionError('crash boundary not reached')
'''
    killed = subprocess.run([sys.executable, '-B', '-c', crash], capture_output=True, text=True, timeout=20)
    assert killed.returncode == 73, killed.stderr
    recover = setup + '''
reply = hook.on_stop(h.event)
assert hook._task(h.run)['task'] == 'task\\n\\ndurable instruction'
assert 'durable instruction' in str(reply)
assert h.tasks == ['task\\n\\ndurable instruction']
assert hook._same_prompt(h.run, hook._task(h.run), 'durable instruction')
'''
    recovered = subprocess.run([sys.executable, '-B', '-c', recover], capture_output=True, text=True, timeout=20)
    assert recovered.returncode == 0, recovered.stderr


@pytest.mark.parametrize('target', ['prompt_handoff.json', 'prompt_join_task.json', 'task.json', 'task.sha256'])
@pytest.mark.parametrize('surface', ['stop', 'prompt', 'stop_then_other_prompt'])
def test_C_crash_during_immediate_finished_task_switch(delivery, target, surface):
    h = delivery
    if surface == 'stop_then_other_prompt' and target != 'prompt_handoff.json':
        pytest.skip('follow-up loss check needs only the handoff publication boundary')
    h.finish()
    setup = f'''
from pathlib import Path
import os
import pytest
from support import Delivery, hook, loop
p = pytest.MonkeyPatch()
h = Delivery(Path({str(h.root)!r}), p, initialize=False)
'''
    crash = setup + f'''
real = os.replace
def die(source, target):
    real(source, target)
    if Path(target).name == {target!r}:
        os._exit(73)
p.setattr(os, 'replace', die)
h.prompt('durable instruction')
raise AssertionError('crash boundary not reached')
'''
    killed = subprocess.run([sys.executable, '-B', '-c', crash], capture_output=True, text=True, timeout=20)
    assert killed.returncode == 73, killed.stderr
    recover = setup + f'''
if {target!r} == 'prompt_handoff.json':
    assert hook._prompt_handoffs(h.run), 'crash must leave a durable incoming handoff'
reply = {'hook.on_stop(h.event)' if surface != 'prompt' else "h.prompt('durable instruction')"}
if {surface!r}.startswith('stop'):
    hook.on_stop(h.event)
if {surface!r} == 'stop_then_other_prompt':
    h.prompt('another instruction')
    assert 'durable instruction' in hook._task(h.run)['task'], dict(task=hook._task(h.run), remaining_handoffs=hook._prompt_handoffs(h.run))
else:
    assert hook._task(h.run)['task'] == 'task\\n\\ndurable instruction', dict(task=hook._task(h.run), remaining_handoffs=hook._prompt_handoffs(h.run))
    assert hook._task(h.run)['run'] == 1
'''
    recovered = subprocess.run([sys.executable, '-B', '-c', recover], capture_output=True, text=True, timeout=20)
    assert recovered.returncode == 0, recovered.stderr


def test_B_current_heading(delivery):
    h = delivery
    h.finish()
    h.prompt()
    h.finish('CURRENT REPORT', asked=hook._task(h.run))
    text = h.prompt()['hookSpecificOutput']['additionalContext']
    assert text.count('OLD REPORT') == text.count('CURRENT REPORT') == 1
    between = text.split('OLD REPORT')[1].split('CURRENT REPORT')[0]
    assert "Current task's report:" in between


def test_D_two_concurrent_stops_do_not_duplicate_a_report_within_reply(delivery, monkeypatch):
    h = delivery
    h.finish()
    barrier = threading.Barrier(2)
    real_advance = loop.advance
    real_delivery = loop.delivery_reply
    delivery_lock = threading.Lock()

    def advance(*args, **kwargs):
        step = real_advance(*args, **kwargs)
        barrier.wait(timeout=10)
        return step

    def deliver(*args, **kwargs):
        # Both Stop calls remain live; let each exercise delivery successfully.
        with delivery_lock:
            return real_delivery(*args, **kwargs)

    monkeypatch.setattr(loop, 'advance', advance)
    monkeypatch.setattr(loop, 'delivery_reply', deliver)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(hook.on_stop, h.event) for _ in range(2)]
        replies = [future.result(timeout=15) for future in futures]
    assert all(str(reply).count('OLD REPORT') <= 1 for reply in replies), replies
    assert sum(str(reply).count('OLD REPORT') for reply in replies) >= 1
    fresh = [reply for reply in replies if 'OLD REPORT' in str(reply) and 'Repeated completion report:' not in str(reply)]
    assert len(fresh) <= 1, replies


def test_D_later_stop_acknowledges_previous_stop_handoff(delivery, monkeypatch):
    h = delivery
    h.finish()

    def lost_reply(*args, **kwargs):
        raise RuntimeError('prompt process lost before returning context')

    with monkeypatch.context() as p:
        p.setattr(hook, '_context', lost_reply)
        with pytest.raises(RuntimeError, match='prompt process lost'):
            h.prompt('next instruction')
    # LEAD NOTE 2026-12-08 (lim-stop fu3 repair 2, ruling 1): a direct on_stop()
    # only prepares a reply, so it publishes no receipt and a later Stop repeats
    # the report (a repeat, never a loss). The receipt is published by the
    # process writer after its stdout write and flush, so the first Stop is now
    # driven through hook.main(['stop']); the missing-produced_for guard stays.
    import io
    direct = hook.on_stop(h.event)
    assert str(direct).count('OLD REPORT') == 1
    assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]
    output = io.StringIO()
    with monkeypatch.context() as p:
        p.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(h.event).encode())))
        p.setattr(sys, 'stdout', output)
        assert hook.main(['stop']) == 0
    first = output.getvalue()
    assert str(first).count('OLD REPORT') == 1
    handoffs = hook._prompt_handoffs(h.run)
    assert handoffs and 'produced_sequence' in handoffs[0]
    assert 'produced_for' not in handoffs[0]
    second = hook.on_stop(h.event)
    assert 'OLD REPORT' not in str(second), 'later Stop repeats an acknowledged previous-task report'
    assert not hook._prompt_handoffs(h.run)
