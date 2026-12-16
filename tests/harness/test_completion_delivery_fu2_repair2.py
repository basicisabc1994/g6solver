"""Repair 2: completion ownership, prompt accumulation and event-entry ordering.

Identities and host dependencies are synthetic; locks and retained records are real.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import threading
from types import SimpleNamespace
import uuid

import pytest

from g6.core import host_models
from g6.harness import completion_defaults as defaults, completion_hook as hook, completion_loop as loop
from g6.harness.workflow import policy
from g6.mcp import review_loop as mcp


class Delivery:
    def __init__(self, monkeypatch):
        self.root = Path(__file__).resolve().parents[2] / '.build' / 'tmp' / ('fu2-r2-' + uuid.uuid4().hex)
        self.root.mkdir(parents=True)
        self.identity = 'patch'
        self.run = self.folder('s')
        self.binding = loop._task_binding(self.root, 'task', 'base')
        for obj, name, replacement in (
            (loop, '_patch_now', lambda *a: self.identity),
            (loop, '_unconfined_again', lambda *a: False),
            (loop, 'settle', lambda: None),
            (loop, 'critic_host', lambda: None),
            (loop, '_final_review', self.forbidden),
            (loop, 'prepare', self.forbidden),
            (host_models, 'find_program', lambda *a, **k: None),
            (defaults, 'blocking_enabled', lambda: True),
            (defaults, 'consent_notice', lambda: ''),
            (policy, 'enabled', lambda: (False, 'fixture')),
            (hook, '_hook_entry', lambda *a, **k: nullcontext()),
            (hook, '_accepted_prompt', lambda *a, **k: nullcontext()),
            (hook, '_here', lambda *a: (self.root, 'base')),
            (hook, '_hint', lambda *a: ''),
            (hook, '_session_summary', lambda *a: ''),
            (hook, 'folder', self.folder),
            (mcp, '_asked', lambda *a: self.binding),
        ):
            monkeypatch.setattr(obj, name, replacement)
        loop.completion_record.write_retained(self.run / 'task.json', json.dumps(self.binding).encode())

    @staticmethod
    def forbidden(*a, **k):
        raise AssertionError('No model review or preparation is authorised')

    def folder(self, key):
        name = 'session' if key in ('s', 'mcp:s') else hashlib.sha256(key.encode()).hexdigest()[:20]
        path = self.root / name
        path.mkdir(exist_ok=True)
        (path / '.hook_order').mkdir(exist_ok=True)
        return path

    def finish(self, report='OLD REPORT'):
        return loop._finish(self.run, {'task_binding': self.binding}, report, patch=self.identity, ending='clean')

    def prompt(self, task='new task'):
        return hook.on_prompt({'session_id': 's', 'cwd': str(self.root), 'prompt': task})

    def deliver(self, surface):
        if surface == 'stop':
            return hook._stop_bound({'session_id': 's', 'cwd': str(self.root)}, self.binding, self.run,
                                    provider='anthropic:claude_code')
        return mcp._step(str(self.root), 'task', 's', 'base')


@pytest.fixture
def delivery(monkeypatch):
    return Delivery(monkeypatch)


def test_finish_after_prompt_snapshot_never_rebinds_finished_task(delivery, monkeypatch):
    """R1: a finish between the unlocked read and joining must become a handoff."""
    h = delivery
    original = loop._finish_record
    reads = 0

    def finish_after_read(run):
        nonlocal reads
        record = original(run)
        if run == h.run:
            reads += 1
            if reads == 2:
                h.finish('RACING FINISH REPORT')
        return record

    monkeypatch.setattr(loop, '_finish_record', finish_after_read)
    replies = [json.dumps(h.prompt('next instruction')) for _ in range(2)]
    assert 'RACING FINISH REPORT' in '\n'.join(replies), 'finished report was stranded by task rebinding'
    assert hook._task(h.run).get('run') == 1
    assert loop._finish_record(h.run)['completion']['binding']['task'] == 'task'


def test_first_note_report_checks_live_patch(delivery, monkeypatch):
    """R2: a first model-free Stop report in Step.note needs the same identity check."""
    h = delivery
    monkeypatch.setattr(loop.repo_tests, 'checked_repo', lambda repo: Path(repo))
    monkeypatch.setattr(loop.repo_tests, 'change', lambda *a: SimpleNamespace(sources=['a.py']))
    monkeypatch.setattr(loop.proposer, 'boundary', lambda *a: '')
    monkeypatch.setattr(loop.model_free_probes, 'enabled', lambda: False)
    monkeypatch.setattr(loop, '_scouts_chosen', lambda: False)
    monkeypatch.setattr(loop, 'scout_host', lambda: None)
    monkeypatch.setattr(loop, '_final_review', lambda *a, **k: 'FIRST NOTE REPORT')
    original = loop.advance

    def moved(*a, **k):
        result = original(*a, **k)
        assert not result.text and 'FIRST NOTE REPORT' in result.note
        h.identity = 'moved'
        return result

    monkeypatch.setattr(loop, 'advance', moved)
    reply = json.dumps(h.deliver('stop'))
    assert 'FIRST NOTE REPORT' in reply
    assert loop.CHANGED in reply, 'Step.note bypassed the delivery identity check'


@pytest.mark.parametrize('surface', ['stop', 'mcp', 'prompt'])
def test_replacement_report_owns_its_patch_and_attempt(delivery, monkeypatch, surface):
    """R3: replacement on a new patch replaces both report text and identity."""
    h = delivery
    h.finish()
    original = hook._again if surface == 'prompt' else loop.advance

    def republish(*a, **k):
        result = original(*a, **k)
        h.identity = 'new patch'
        with loop._held(h.run):
            h.finish('NEW PATCH REPORT')
        return result

    monkeypatch.setattr(hook if surface == 'prompt' else loop,
                        '_again' if surface == 'prompt' else 'advance', republish)
    reply = json.dumps(h.prompt() if surface == 'prompt' else h.deliver(surface))
    assert 'NEW PATCH REPORT' in reply and 'OLD REPORT' not in reply, 'reply retained superseded report text'
    assert loop.CHANGED not in reply
    record = loop._finish_record(h.run)
    assert record.get('delivery_attempted') or loop.completion_record.attempted(h.run, record)


def test_ack_of_old_reply_keeps_route_to_new_completion(delivery):
    """R4: publication after a produced handoff must survive that reply's ACK."""
    h = delivery
    h.finish()
    assert 'OLD REPORT' in json.dumps(h.prompt())
    with loop._held(h.run):
        h.finish('NEVER DELIVERED REPLACEMENT')
    hook.on_tool({'session_id': 's', 'cwd': str(h.root)})
    replies = [json.dumps(h.prompt(task)) for task in ('new task', 'next instruction')]
    assert 'NEVER DELIVERED REPLACEMENT' in '\n'.join(replies), 'old receipt retired replacement route'


def test_distinct_prompt_joins_started_run_and_retry_does_not_duplicate(delivery):
    """R5: starting the review does not discard a later distinct instruction."""
    h = delivery
    loop._save(h.run, {'task_binding': h.binding, 'started': 1.0})
    h.prompt('preserve audit trail')
    assert hook._task(h.run)['task'] == 'task\n\npreserve audit trail'
    h.prompt('preserve audit trail')
    assert hook._task(h.run)['task'] == 'task\n\npreserve audit trail'


def test_same_prompt_retry_before_start_does_not_accumulate(delivery):
    """R5: exact retries before review starts must preserve the saved task."""
    h = delivery
    h.prompt('task')
    assert hook._task(h.run)['task'] == 'task'
    h.prompt('first paragraph\n\nsecond paragraph')
    h.prompt('first paragraph\n\nsecond paragraph')
    assert hook._task(h.run)['task'] == 'task\n\nfirst paragraph\n\nsecond paragraph'


def test_busy_stop_cannot_have_its_task_rebound(delivery):
    """R1: leave a lock owner's binding intact and deliver its finish on retry."""
    h = delivery
    entered, release = threading.Event(), threading.Event()

    def producer():
        with loop._held(h.run):
            entered.set()
            assert release.wait(10)
            h.finish('BUSY STOP REPORT')

    with ThreadPoolExecutor(max_workers=1) as pool:
        finishing = pool.submit(producer)
        try:
            assert entered.wait(10)
            h.prompt('next instruction')
            assert hook._task(h.run)['task'] == 'task'
        finally:
            release.set()
        finishing.result(timeout=10)
    assert 'BUSY STOP REPORT' in json.dumps(h.prompt('next instruction'))


def test_event_entry_before_directory_lookup_cannot_ack_later_reply(delivery, monkeypatch):
    """R6: delaying an event's initial folder lookup must not move its ticket."""
    h = delivery
    h.finish()
    entered, release = threading.Event(), threading.Event()
    original = hook.folder

    def paused_folder(key):
        if threading.current_thread().name.startswith('earlier-event'):
            entered.set()
            assert release.wait(10)
        return original(key)

    monkeypatch.setattr(hook, 'folder', paused_folder)
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix='earlier-event') as pool:
        earlier = pool.submit(hook.on_tool, {'session_id': 's', 'cwd': str(h.root)})
        try:
            assert entered.wait(10)
            assert 'OLD REPORT' in json.dumps(h.prompt())
        finally:
            release.set()
        earlier.result(timeout=10)
    assert 'OLD REPORT' in json.dumps(h.prompt()), 'earlier entry acknowledged a later reply'
