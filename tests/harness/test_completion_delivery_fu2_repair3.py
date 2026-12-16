"""Repair 3: Stop snapshots, durable busy joins and oldest-first delivery.

Synthetic patch/review bodies; real handlers, retained files and OS step locks.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from types import SimpleNamespace
import uuid

import pytest

from g6.core import host_models
from g6.harness import completion_defaults as defaults, completion_hook as hook, completion_loop as loop
from g6.harness.workflow import policy


class Delivery:
    def __init__(self, monkeypatch):
        self.root = Path(__file__).resolve().parents[2] / '.build' / 'tmp' / ('fu2-r3-' + uuid.uuid4().hex)
        self.root.mkdir(parents=True)
        monkeypatch.setenv('G6_HOME', str(self.root / 'home'))
        self.event = dict(session_id='s', cwd=str(self.root))
        self.run = hook.folder('s')
        self.run.mkdir(parents=True)
        (self.run / '.hook_order').mkdir()
        self.binding = loop._task_binding(self.root, 'task', 'base')
        for number in range(1, 8):
            hook.current('s', {**self.binding, 'run': number}).mkdir()
        self.tasks = []
        for obj, name, replacement in (
            (loop, '_patch_now', lambda *a: 'patch'),
            (loop, '_unconfined_again', lambda *a: False),
            (loop, 'settle', lambda: None),
            (loop, 'critic_host', lambda: None),
            (loop, 'scout_host', lambda: None),
            (loop, '_scouts_chosen', lambda: False),
            (loop, '_final_review', self.review),
            (loop, 'prepare', self.forbidden),
            (loop.repo_tests, 'checked_repo', lambda repo: Path(repo)),
            (loop.repo_tests, 'change', lambda *a: SimpleNamespace(sources=['a.py'])),
            (loop.proposer, 'boundary', lambda *a: ''),
            (loop.model_free_probes, 'enabled', lambda: False),
            (host_models, 'find_program', lambda *a, **k: None),
            (defaults, 'blocking_enabled', lambda: True),
            (defaults, 'consent_notice', lambda: ''),
            (policy, 'enabled', lambda: (False, 'fixture')),
            (hook, '_hook_entry', lambda *a, **k: nullcontext()),
            (hook, '_accepted_prompt', lambda *a, **k: nullcontext()),
            (hook, '_here', lambda *a: (self.root, 'base')),
            (hook, '_hint', lambda *a: ''),
            (hook, '_session_summary', lambda *a: ''),
        ):
            monkeypatch.setattr(obj, name, replacement)
        loop.completion_record.write_retained(self.run / 'task.json', json.dumps(self.binding).encode())

    @staticmethod
    def forbidden(*a, **k):
        raise AssertionError('No host preparation authorised')

    def review(self, repo, task, base, **kwargs):
        self.tasks.append(task)
        return 'REVIEWED: ' + task

    def finish(self, report='OLD REPORT', asked=None):
        asked = self.binding if asked is None else asked
        binding = loop._task_binding(asked['repo'], asked['task'], asked['base'])
        return loop._finish(hook.current('s', asked), {'task_binding': binding}, report,
                            patch='patch', ending='clean')

    def prompt(self, task='new task'):
        return json.dumps(hook.on_prompt({**self.event, 'prompt': task}))


@pytest.fixture
def delivery(monkeypatch):
    return Delivery(monkeypatch)


def test_stop_snapshot_cannot_publish_the_task_before_a_join(delivery, monkeypatch):
    h = delivery
    original = hook._stop_bound

    def interleaved(event, asked, run, **kwargs):
        h.prompt('preserve audit trail')
        return original(event, asked, run, **kwargs)

    monkeypatch.setattr(hook, '_stop_bound', interleaved)
    hook.on_stop(h.event)
    current = hook._task(h.run)
    record = loop._finish_record(h.run)
    assert record is None or record['completion']['binding']['task'] == current['task']
    monkeypatch.setattr(hook, '_stop_bound', original)
    reply = json.dumps(hook.on_stop(h.event))
    assert h.tasks == ['task\n\npreserve audit trail']
    assert 'preserve audit trail' in reply
    h.prompt('next instruction')
    assert 'next instruction' in hook._task(h.run)['task']


@pytest.mark.parametrize('surface', ['prompt', 'stop'])
def test_a_previous_mismatched_finish_does_not_strand_the_join(delivery, surface):
    h = delivery
    h.finish()
    # The exact state the old Stop/prompt race left behind.
    joined = {**h.binding, 'task': 'task\n\npreserve audit trail'}
    loop.completion_record.write_retained(h.run / 'task.json', json.dumps(joined).encode())
    if surface == 'prompt':
        h.prompt('next instruction')
        assert 'next instruction' in hook._task(h.run)['task']
    reply = json.dumps(hook.on_stop(h.event))
    assert h.tasks and 'preserve audit trail' in h.tasks[-1]
    assert 'preserve audit trail' in reply


@pytest.mark.parametrize('finish_owner', [False, True])
def test_busy_prompts_survive_release_in_order_without_resubmission(delivery, monkeypatch, finish_owner):
    h = delivery
    entered, release = threading.Event(), threading.Event()

    def paused_review(repo, task, base, **kwargs):
        assert task == 'task'
        entered.set()
        assert release.wait(10)
        return 'BUSY OWNER REPORT'

    def producer():
        if finish_owner:
            with monkeypatch.context() as owner_patch:
                owner_patch.setattr(loop, '_final_review', paused_review)
                return loop.advance(h.root, 'task', 'base', h.run)
        with loop._held(h.run):
            entered.set()
            assert release.wait(10)

    with ThreadPoolExecutor(max_workers=1) as pool:
        owner = pool.submit(producer)
        try:
            assert entered.wait(10)
            reply = h.prompt('first queued instruction')
            h.prompt('first queued instruction')  # retry must not duplicate
            h.prompt('second queued instruction')
            assert hook._task(h.run)['task'] == 'task'
        finally:
            release.set()
        owner.result(timeout=10)
    # A Stop alone must drain disk state before deciding what to review.
    stopped = json.dumps(hook.on_stop(h.event))
    assert h.tasks == ['task\n\nfirst queued instruction\n\nsecond queued instruction']
    assert 'second queued instruction' in stopped
    if finish_owner:
        assert stopped.index('BUSY OWNER REPORT') < stopped.index('REVIEWED:')
    assert 'will be included' in reply and 'repeat this prompt' not in reply
    h.prompt('third instruction')
    task = hook._task(h.run)['task']
    assert task.count('first queued instruction') == 1
    assert task.index('first queued instruction') < task.index('second queued instruction') < task.index('third instruction')


def test_current_report_follows_every_older_handoff(delivery):
    h = delivery
    h.finish()
    assert 'OLD REPORT' in h.prompt()
    h.finish('CURRENT REPORT', asked=hook._task(h.run))
    reply = h.prompt()
    assert reply.count('OLD REPORT') == reply.count('CURRENT REPORT') == 1
    assert reply.index('OLD REPORT') < reply.index('CURRENT REPORT')


@pytest.mark.parametrize('point', ['handoff', 'task', 'receipt', 'cleanup'])
def test_restart_replays_a_queued_join_exactly_once(delivery, monkeypatch, point):
    h = delivery
    # Another process can own the same OS lock; only disk state passes from the
    # accepting handler to the later handler/recovery below.
    with loop._held(h.run):
        h.prompt('durable instruction')
    h.finish()
    original = loop.completion_record.replace_bytes
    retained = loop.completion_record.write_retained
    replace = hook.os.replace

    def interrupted(path, body, **kwargs):
        if point == 'cleanup' and path.name == 'prompt_pending.json':
            raise RuntimeError('process interrupted before queue cleanup')
        original(path, body, **kwargs)
        if point == 'handoff' and path.name == 'prompt_handoff.json':
            raise RuntimeError('process interrupted after handoff')

    def written(path, body):
        retained(path, body)
        if point == 'receipt' and path.name == 'task.json':
            raise RuntimeError('process interrupted after task receipt')

    def replacing(source, target):
        replace(source, target)
        if point == 'task' and Path(target).name == 'task.json':
            raise RuntimeError('process interrupted before task receipt')

    with monkeypatch.context() as stopped:
        stopped.setattr(loop.completion_record, 'replace_bytes', interrupted)
        stopped.setattr(loop.completion_record, 'write_retained', written)
        stopped.setattr(hook.os, 'replace', replacing)
        with pytest.raises(RuntimeError, match='process interrupted'):
            hook.on_stop(h.event)
    # A fresh process has no accepting handler's memory or contexts. Recover
    # the disk journal without running a review; the next real Stop reviews it.
    code = f'''
from pathlib import Path
from unittest.mock import patch
from g6.harness import completion_hook as hook, completion_loop as loop
event = {h.event!r}
session = hook.folder('s')
with patch.object(loop, 'settle', lambda: None), patch.object(
        hook, '_here', lambda *a: (Path({str(h.root)!r}), 'base')):
    with hook._one_prompt(session):
        assert hook._prepare_joins(event, session)
'''
    recovered = subprocess.run([sys.executable, '-B', '-c', code], env=os.environ.copy(),
                               capture_output=True, text=True, timeout=20)
    assert recovered.returncode == 0, recovered.stderr
    reply = json.dumps(hook.on_stop(h.event))
    asked = hook._task(h.run)
    assert asked['task'] == 'task\n\ndurable instruction'
    assert asked['run'] == 1
    assert h.tasks == ['task\n\ndurable instruction']
    assert 'durable instruction' in reply
    assert len(hook._prompt_handoffs(h.run)) <= 1
