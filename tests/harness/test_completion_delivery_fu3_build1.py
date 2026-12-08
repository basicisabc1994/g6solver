"""Lead rulings A-D: deferred locks, labelled reports and crash-safe joins.

Retained writes and OS locks are real; reviews and repository identity are
synthetic, so these traces never prepare or call a host model.
"""
from contextlib import nullcontext
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from g6.harness import completion_defaults as defaults, completion_hook as hook, completion_loop as loop
from g6.harness.workflow import policy


class Delivery:
    def __init__(self, root, monkeypatch, *, initialize=True):
        self.root = root
        monkeypatch.setenv('G6_HOME', str(root / 'home'))
        self.event = dict(session_id='s', cwd=str(root))
        self.run = hook.folder('s')
        self.binding = loop._task_binding(root, 'task', 'base')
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
        if initialize:
            self.run.mkdir(parents=True)
            (self.run / '.hook_order').mkdir()
            for number in range(1, 8):
                hook.current('s', {**self.binding, 'run': number}).mkdir()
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
        return hook.on_prompt({**self.event, 'prompt': task})


@pytest.fixture
def delivery(tmp_path, monkeypatch):
    return Delivery(tmp_path, monkeypatch)


@pytest.mark.parametrize('surface', ['stop', 'prompt'])
def test_A_locked_previous_report_remains_owed(delivery, monkeypatch, surface):
    """Taking a prior step lock must defer delivery without failing a hook."""
    h = delivery
    h.finish()
    def interrupted(*a, **k):
        raise RuntimeError('prompt reply interrupted')

    with monkeypatch.context() as stopped:
        stopped.setattr(hook, '_context', interrupted)
        with pytest.raises(RuntimeError, match='prompt reply interrupted'):
            h.prompt()
    with loop._held(h.run):
        reply = hook.on_stop(h.event) if surface == 'stop' else h.prompt()
    assert isinstance(reply, dict)
    assert 'OLD REPORT' not in json.dumps(reply)
    assert hook._prompt_handoffs(h.run)
    later = hook.on_stop(h.event) if surface == 'stop' else h.prompt()
    assert json.dumps(later).count('OLD REPORT') == 1


def test_B_resumed_current_report_has_own_heading(delivery):
    """The current report must not inherit the previous report's heading."""
    h = delivery
    h.finish()
    h.prompt()
    h.finish('CURRENT REPORT', asked=hook._task(h.run))
    text = h.prompt()['hookSpecificOutput']['additionalContext']
    assert text.count('OLD REPORT') == text.count('CURRENT REPORT') == 1
    assert text.index('OLD REPORT') < text.index('CURRENT REPORT')
    between = text.split('OLD REPORT', 1)[1].split('CURRENT REPORT', 1)[0]
    labels = [line.strip() for line in between.splitlines() if line.strip().endswith(':')]
    assert labels and labels[-1] != "Previous task's report:", text


@pytest.mark.parametrize('queued,target', [
    (True, 'prompt_input.json'),
    (False, 'prompt_input.json'),
    (False, 'task.json'),
])
def test_C_process_death_during_join_recovers_on_stop(delivery, queued, target):
    """No in-memory context survives either the torn write or its recovery."""
    h = delivery
    if queued:
        with loop._held(h.run):
            h.prompt('durable instruction')
    setup = f'''
import importlib.util
import os
from pathlib import Path
import pytest
spec = importlib.util.spec_from_file_location('fu3_checks', {str(Path(__file__).resolve())!r})
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)
patches = pytest.MonkeyPatch()
h = checks.Delivery(Path({str(h.root)!r}), patches, initialize=False)
hook, loop = checks.hook, checks.loop
'''
    crash = setup + f'''
replace = os.replace
def die(source, destination):
    replace(source, destination)
    if Path(destination) == h.run / {target!r}:
        os._exit(73)
patches.setattr(os, 'replace', die)
{'hook.on_stop(h.event)' if queued else "h.prompt('durable instruction')"}
raise AssertionError('crash boundary was not reached')
'''
    killed = subprocess.run([sys.executable, '-B', '-c', crash],
                            capture_output=True, text=True, timeout=20)
    assert killed.returncode == 73, killed.stderr
    recover = setup + '''
reply = hook.on_stop(h.event)
assert hook._task(h.run)['task'] == 'task\\n\\ndurable instruction'
assert 'durable instruction' in str(reply)
assert h.tasks == ['task\\n\\ndurable instruction']
assert hook._same_prompt(h.run, hook._task(h.run), 'durable instruction')
assert hook.on_stop(h.event)
'''
    recovered = subprocess.run([sys.executable, '-B', '-c', recover],
                               capture_output=True, text=True, timeout=20)
    assert recovered.returncode == 0, recovered.stderr


def test_D_stop_deduplicates_report_after_prompt_switch(delivery, monkeypatch):
    """A switch can copy Stop's report into a handoff before Stop returns."""
    h = delivery
    real_delivery = loop.delivery_reply
    switched = False

    def interleaved(session, binding, step, **kwargs):
        nonlocal switched
        if not switched and session == h.run:
            switched = True
            h.prompt('next instruction')
        return real_delivery(session, binding, step, **kwargs)

    monkeypatch.setattr(loop, 'delivery_reply', interleaved)
    reply = hook.on_stop(h.event)['systemMessage']
    assert reply.count('REVIEWED: task') == 1, reply
