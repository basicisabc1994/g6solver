# SPDX-License-Identifier: Apache-2.0
"""Repair 1 rulings: recover published switches and preserve prepared replies.

Real handlers, journals and OS locks; synthetic repository identity and reviews.
"""

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("REVIEW_REVISION"):
    _review_pytest.skip("review-time test: needs REVIEW_REVISION", allow_module_level=True)

from contextlib import contextmanager, nullcontext
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from g6.core import host_models
from g6.harness import completion_defaults as defaults, completion_hook as hook, completion_loop as loop
from g6.harness.workflow import policy
from g6.workspace._envelope import OUTSIDE_ROOT, WorkspaceRefused


class Delivery:
    def __init__(self, root, monkeypatch, *, initialize=True):
        self.root = root
        monkeypatch.setenv('G6_HOME', str(root / 'home'))
        self.event = dict(session_id='s', cwd=str(root))
        self.run = hook.folder('s')
        self.binding = loop._task_binding(root, 'task', 'base')
        for obj, name, replacement in (
            (loop, '_patch_now', lambda *a: 'patch'),
            (loop, '_unconfined_again', lambda *a: False),
            (loop, 'settle', lambda: None),
            (loop, 'critic_host', lambda: None),
            (loop, 'scout_host', lambda: None),
            (loop, '_scouts_chosen', lambda: False),
            (loop, '_final_review', lambda repo, task, base, **k: 'REVIEWED: ' + task),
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
            (hook, '_here', lambda *a: (root, 'base')),
            (hook, '_hint', lambda *a: ''),
            (hook, '_session_summary', lambda *a: ''),
            (hook, 'PROMPT_WAIT', 0.05),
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

    def finish(self):
        return loop._finish(self.run, {'task_binding': self.binding}, 'OLD REPORT', patch='patch', ending='clean')

    def prompt(self, task='durable instruction'):
        return hook.on_prompt({**self.event, 'prompt': task})


@pytest.fixture
def delivery(tmp_path, monkeypatch):
    return Delivery(tmp_path, monkeypatch)


def test_A_stop_keeps_report_when_later_prompt_lock_is_busy(delivery, monkeypatch):
    """A report already acknowledged by advance must reach the caller."""
    h = delivery
    real = hook._stop_bound
    held = []

    def after_report(*args, **kwargs):
        result = real(*args, **kwargs)
        assert 'REVIEWED: task' in str(result)
        lock = hook._one_prompt(h.run)
        lock.__enter__()
        held.append(lock)
        return result

    with monkeypatch.context() as patches:
        patches.setattr(hook, '_stop_bound', after_report)
        try:
            reply = hook.on_stop(h.event)
        finally:
            for lock in held:
                lock.__exit__(None, None, None)
    assert loop._finish_record(h.run)['delivered']
    assert 'REVIEWED: task' in str(reply)
    assert loop.ALREADY_RUNNING not in str(reply)
    assert 'REVIEWED: task' in str(hook.on_stop(h.event))


def test_A_prompt_keeps_context_when_receipt_lock_is_busy(delivery, monkeypatch):
    """A switched task's prepared context survives deferred receipt writing."""
    h = delivery
    h.finish()
    held = []

    @contextmanager
    def after_dispatch(*args, **kwargs):
        yield None
        lock = hook._one_prompt(h.run)
        lock.__enter__()
        held.append(lock)

    with monkeypatch.context() as patches:
        patches.setattr(hook, '_hook_entry', after_dispatch)
        try:
            reply = h.prompt()
        finally:
            for lock in held:
                lock.__exit__(None, None, None)
    assert hook._task(h.run)['task'] == 'task\n\ndurable instruction'
    handoffs = hook._prompt_handoffs(h.run)
    assert handoffs and 'produced_sequence' not in handoffs[0]
    assert 'OLD REPORT' in str(reply)
    assert loop.ALREADY_RUNNING not in str(reply)
    # A later call still owes the receipt and can safely repeat the report.
    assert 'OLD REPORT' in str(h.prompt())
    assert 'produced_sequence' in hook._prompt_handoffs(h.run)[0]


@pytest.mark.parametrize('surface', ['stop', 'stop_then_other_prompt', 'other_prompt'])
def test_C_published_switch_recovers_without_matching_input(delivery, surface):
    """A fresh process must honor a handoff published before task projection."""
    h = delivery
    h.finish()
    setup = f'''
import importlib.util
import os
from pathlib import Path
import pytest
spec = importlib.util.spec_from_file_location('repair1_checks', {str(Path(__file__).resolve())!r})
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)
patches = pytest.MonkeyPatch()
h = checks.Delivery(Path({str(h.root)!r}), patches, initialize=False)
hook, loop = checks.hook, checks.loop
'''
    crash = setup + '''
real = os.replace
def die(source, target):
    real(source, target)
    if Path(target) == h.run / 'prompt_handoff.json':
        os._exit(73)
patches.setattr(os, 'replace', die)
h.prompt()
raise AssertionError('handoff publication boundary was not reached')
'''
    killed = subprocess.run([sys.executable, '-B', '-c', crash], capture_output=True, text=True, timeout=20)
    assert killed.returncode == 73, killed.stderr
    recover = setup + f'''
assert hook._prompt_handoffs(h.run)
assert not hook._pending_joins(h.run)
assert hook._task(h.run)['task'] == 'task'
if {surface!r} == 'other_prompt':
    h.prompt('another instruction')
else:
    hook.on_stop(h.event)
    assert hook._task(h.run)['task'] == 'task\\n\\ndurable instruction'
    assert hook._task(h.run)['run'] == 1
    hook.on_stop(h.event)
    if {surface!r} == 'stop_then_other_prompt':
        h.prompt('another instruction')
assert 'durable instruction' in hook._task(h.run)['task']
'''
    recovered = subprocess.run([sys.executable, '-B', '-c', recover], capture_output=True, text=True, timeout=20)
    assert recovered.returncode == 0, recovered.stderr


# LEAD NOTE 2026-12-09 (lim-stop fu4, ruling 3): descriptor-backed success sink; the receipt needs proven OS delivery
def test_D_later_stop_retires_stop_produced_handoff(delivery, monkeypatch):
    """Missing produced_for is a Stop receipt, never a prompt retry."""
    h = delivery
    h.finish()

    def lost_context(*args, **kwargs):
        raise RuntimeError('lost prompt context')

    with monkeypatch.context() as patches:
        patches.setattr(hook, '_context', lost_context)
        with pytest.raises(RuntimeError, match='lost prompt context'):
            h.prompt()
    # LEAD NOTE 2026-12-08 (lim-stop fu3 repair 2, ruling 1): a direct on_stop()
    # only prepares a reply, so it publishes no receipt and a later Stop repeats
    # the report (a repeat, never a loss). The receipt is published by the
    # process writer after its stdout write and flush, so the first Stop is now
    # driven through hook.main(['stop']); the missing-produced_for guard stays.
    import io
    direct = hook.on_stop(h.event)
    assert str(direct).count('OLD REPORT') == 1
    assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]
    wire = h.root / 'stop-wire'
    with wire.open('w+', encoding='utf-8') as output:
        with monkeypatch.context() as patches:
            patches.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(h.event).encode())))
            patches.setattr(sys, 'stdout', output)
            assert hook.main(['stop']) == 0
    first = wire.read_text(encoding='utf-8')
    assert str(first).count('OLD REPORT') == 1
    handoffs = hook._prompt_handoffs(h.run)
    assert handoffs and 'produced_sequence' in handoffs[0]
    assert 'produced_for' not in handoffs[0]
    second = hook.on_stop(h.event)
    assert 'OLD REPORT' not in str(second)
    assert not hook._prompt_handoffs(h.run)


@pytest.mark.parametrize('surface', ['prompt', 'stop'])
def test_A_initial_contention_still_returns_no_work(delivery, surface):
    h = delivery
    with hook._one_prompt(h.run):
        reply = h.prompt() if surface == 'prompt' else hook.on_stop(h.event)
    assert reply == {'systemMessage': loop.ALREADY_RUNNING}
    assert hook._task(h.run) == h.binding
    assert loop._finish_record(h.run) is None
    assert not hook._prompt_handoffs(h.run)


@pytest.mark.parametrize('surface', ['prompt', 'stop'])
def test_A_late_nonbusy_refusal_still_propagates(delivery, monkeypatch, surface):
    h = delivery
    h.finish()

    @contextmanager
    def refused(*args, **kwargs):
        raise WorkspaceRefused(OUTSIDE_ROOT, 'late nonbusy refusal')
        yield

    if surface == 'prompt':
        @contextmanager
        def after_dispatch(*args, **kwargs):
            yield None
            monkeypatch.setattr(hook, '_one_prompt', refused)
        monkeypatch.setattr(hook, '_hook_entry', after_dispatch)
    else:
        real = hook._stop_bound

        def after_report(*args, **kwargs):
            result = real(*args, **kwargs)
            monkeypatch.setattr(hook, '_one_prompt', refused)
            return result
        monkeypatch.setattr(hook, '_stop_bound', after_report)
    with pytest.raises(WorkspaceRefused) as error:
        h.prompt() if surface == 'prompt' else hook.on_stop(h.event)
    assert error.value.code == OUTSIDE_ROOT
