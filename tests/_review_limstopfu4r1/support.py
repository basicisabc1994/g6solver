"""Synthetic reviews and identity; real production handlers, writes, locks."""
from contextlib import nullcontext
import json
from pathlib import Path
from types import SimpleNamespace

from g6.core import host_models
from g6.harness import completion_defaults as defaults, completion_hook as hook, completion_loop as loop
from g6.harness.workflow import policy


class Delivery:
    def __init__(self, root, monkeypatch, initialize=True, session_id='s'):
        self.root = root
        monkeypatch.setenv('G6_HOME', str(root / 'home'))
        self.event = dict(session_id=session_id, cwd=str(root))
        self.run = hook.folder(session_id)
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
                hook.current(session_id, {**self.binding, 'run': number}).mkdir()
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
        return loop._finish(hook.current(self.event['session_id'], asked), {'task_binding': binding}, report,
                            patch='patch', ending='clean')

    def prompt(self, task='new task'):
        return hook.on_prompt({**self.event, 'prompt': task})
