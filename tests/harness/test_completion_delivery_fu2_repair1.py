"""Follow-up repair 1: hook causality, replacement attempts and live disclosures."""
from contextlib import contextmanager, nullcontext
import hashlib
import json
from pathlib import Path
import threading
from unittest.mock import patch
import uuid

import pytest

from g6.core import host_models
from g6.harness import completion_defaults as defaults, completion_hook as hook, completion_loop as loop
from g6.mcp import review_loop as mcp


class Delivery:
    def __init__(self, monkeypatch):
        self.root = Path(__file__).resolve().parents[2] / '.build' / 'tmp' / ('fu2-r1-' + uuid.uuid4().hex)
        self.root.mkdir(parents=True)
        self.identity = 'patch'
        self.run = self.folder('s')
        self.binding = loop._task_binding(self.root, 'task', 'base')
        for obj, name, replacement in (
            (loop, '_patch_now', lambda *a: self.identity),
            (loop, '_unconfined_again', lambda *a: False),
            (loop, 'settle', lambda: None),
            (loop, 'critic_host', lambda: None),
            (loop, '_held', lambda *a: nullcontext()),
            (loop, '_final_review', self.forbidden),
            (loop, 'prepare', self.forbidden),
            (host_models, 'find_program', lambda *a, **k: None),
            (defaults, 'blocking_enabled', lambda: True),
            (defaults, 'consent_notice', lambda: ''),
            (hook, '_hook_entry', lambda *a, **k: nullcontext()),
            (hook, '_accepted_prompt', lambda *a, **k: nullcontext()),
            (hook, '_one_prompt', lambda *a: nullcontext()),
            (hook, '_here', lambda *a: (self.root, 'base')),
            (hook, '_hint', lambda *a: ''),
            (hook, '_session_summary', lambda *a: ''),
            (hook, 'folder', self.folder),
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
        return path

    def finish(self, report='OLD REPORT'):
        return loop._finish(self.run, {'task_binding': self.binding}, report, patch='patch', ending='clean')

    def prompt(self, task='new task'):
        return hook.on_prompt({'session_id': 's', 'cwd': str(self.root), 'prompt': task})

    def text(self, task='new task'):
        return self.prompt(task).get('hookSpecificOutput', {}).get('additionalContext', '')

    def tool(self):
        return hook.on_tool({'session_id': 's', 'cwd': str(self.root)})


@pytest.fixture
def delivery(monkeypatch):
    return Delivery(monkeypatch)


def test_event_waiting_before_reply_does_not_retire_future_handoff(delivery):
    """Acquiring the prompt lock later cannot turn an earlier event into an ACK."""
    h = delivery
    h.finish()
    mutex = threading.RLock()
    waiting, release = threading.Event(), threading.Event()
    errors, workers = [], []
    original_context = hook._context

    @contextmanager
    def prompt_mutex(session):
        if threading.current_thread().name == 'earlier-tool':
            waiting.set()
            if not release.wait(5):
                raise AssertionError('scheduler timed out')
        with mutex:
            yield

    def tool():
        try:
            h.tool()
        except BaseException as exc:
            errors.append(exc)
        finally:
            waiting.set()

    def context(*a, **k):
        if not workers:
            worker = threading.Thread(target=tool, name='earlier-tool')
            workers.append(worker)
            worker.start()
            assert waiting.wait(5)
        return original_context(*a, **k)

    with patch.object(hook, '_one_prompt', prompt_mutex), patch.object(hook, '_context', context):
        try:
            assert 'OLD REPORT' in h.text()
        finally:
            release.set()
            for worker in workers:
                worker.join(5)
                assert not worker.is_alive()
    assert not errors
    assert 'OLD REPORT' in h.text(), 'earlier event retired a future reply'
    h.tool()
    assert 'OLD REPORT' not in h.text()


@pytest.mark.parametrize('surface', ['stop', 'mcp'])
def test_republished_record_still_checks_identity(delivery, surface):
    h = delivery
    h.finish()
    advance = loop.advance

    def republish(*a, **k):
        step = advance(*a, **k)
        h.finish('NEWER REPORT')
        h.identity = 'moved'
        return step

    with patch.object(loop, 'advance', republish):
        if surface == 'stop':
            result = hook._stop_bound({'session_id': 's', 'cwd': str(h.root)}, h.binding, h.run,
                                      provider='anthropic:claude_code')
        else:
            with patch.object(mcp, '_asked', lambda *a: h.binding):
                result = mcp._step(str(h.root), 'task', 's', 'base')
    # LEAD NOTE 2026-12-08 (follow-up repair 2, ruling 3): a report is checked only against its own record's patch, and
    # a replaced completion delivers the newer report; the identity disclosure still applies to what is delivered.
    assert 'NEWER REPORT' in json.dumps(result)
    assert 'OLD REPORT' not in json.dumps(result)
    assert loop.CHANGED in json.dumps(result), 'republication bypassed identity disclosure'
    if surface == 'mcp':
        assert result['ending'] == 'untested'


@pytest.mark.parametrize(('before', 'after', 'changed'), [('patch', 'moved', True), ('moved', 'patch', False)])
def test_prompt_disclosure_is_rendered_after_switch(delivery, before, after, changed):
    h = delivery
    h.finish()
    h.identity = before
    again = hook._again

    def switch(*a, **k):
        # The attempt must survive even if task switching interrupts delivery.
        record = loop._finish_record(h.run)
        assert record.get('delivery_attempted') or loop.completion_record.attempted(h.run, record)
        result = again(*a, **k)
        h.identity = after
        return result

    with patch.object(hook, '_again', switch):
        text = h.text()
    assert 'OLD REPORT' in text
    assert (loop.CHANGED in text) is changed, 'disclosure cached before switch'
    assert 'Repeated completion report' not in text


def test_replacement_attempt_is_durable_and_retry_is_repeated(delivery):
    h = delivery
    h.finish()
    old = loop._finish_record(h.run)
    old['delivered'] = True
    loop.completion_record.publish(h.run, old)
    entered = False

    @contextmanager
    def competing_publish(run):
        nonlocal entered
        if not entered:
            entered = True
            h.finish('NEWER REPORT')
        yield

    with patch.object(loop, '_held', competing_publish):
        first = h.text('task')
    assert 'NEWER REPORT' in first and 'OLD REPORT' not in first
    assert 'Repeated completion report' not in first
    record = loop._finish_record(h.run)
    assert record.get('delivery_attempted') or loop.completion_record.attempted(h.run, record), 'replacement attempt lost'
    assert 'Repeated completion report' in h.text('task')


def test_replacement_uses_its_own_prior_delivery_evidence(delivery):
    h = delivery
    h.finish()
    entered = False

    @contextmanager
    def delivered_replacement(run):
        nonlocal entered
        if not entered:
            entered = True
            h.finish('NEWER REPORT')
            record = loop._finish_record(run)
            record['delivered'] = True
            loop.completion_record.publish(run, record)
        yield

    # Opposite direction to the unattempted replacement: only its own receipt counts.
    with patch.object(loop, '_held', delivered_replacement):
        text = h.text('task')
    assert 'NEWER REPORT' in text and 'OLD REPORT' not in text
    assert 'Repeated completion report' in text
    assert loop._finish_record(h.run).get('delivery_attempted'), 'replacement attempt not recorded'


def test_different_prompt_after_interrupted_handoff_joins_saved_task(delivery):
    h = delivery
    h.finish()
    with patch.object(hook, '_context', side_effect=RuntimeError('interrupted reply')):
        with pytest.raises(RuntimeError, match='interrupted reply'):
            h.prompt()
    assert 'OLD REPORT' in h.text('urgent instruction')
    asked = hook._task(h.run)
    assert asked['task'] == 'task\n\nnew task\n\nurgent instruction'
    reviewed = []

    def review(repo, task, base, run, **kwargs):
        reviewed.append(task)
        return loop.Step(loop.STOP, 'REVIEW REPORT', ending='untested')

    with patch.object(loop, 'advance', review):
        hook.on_stop({'session_id': 's', 'cwd': str(h.root)})
    assert reviewed == ['task\n\nnew task\n\nurgent instruction']
