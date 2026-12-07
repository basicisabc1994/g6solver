"""Review 4 rulings: durable prompt routes and identity checks on every delivery."""
from contextlib import contextmanager, nullcontext
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import uuid

from g6.core import host_models
from g6.harness import completion_defaults as defaults, completion_hook as hook, completion_loop as loop
from g6.mcp import review_loop as mcp


class PromptDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[2] / '.build' / 'tmp' / ('repair4-' + uuid.uuid4().hex)
        self.root.mkdir(parents=True)
        self.run = self.folder('s')
        self.binding = loop._task_binding(self.root, 'task', 'base')
        self.identity = 'patch'
        for obj, name, replacement in (
            (loop, '_patch_now', lambda *a: self.identity),
            (loop, '_unconfined_again', lambda *a: False),
            (loop, 'settle', lambda: None),
            (loop, 'critic_host', lambda: None),
            (loop, '_held', lambda *a: nullcontext()),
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
            guard = patch.object(obj, name, replacement)
            guard.start()
            self.addCleanup(guard.stop)
        loop.completion_record.write_retained(self.run / 'task.json', json.dumps(self.binding).encode())

    def folder(self, name):
        where = self.root / ('session' if name in ('s', 'mcp:s') else hashlib.sha256(name.encode()).hexdigest()[:20])
        where.mkdir(exist_ok=True)
        return where

    def finish(self, run=None, binding=None, report='OLD REPORT'):
        binding = binding or self.binding
        binding = loop._task_binding(binding['repo'], binding['task'], binding['base'])
        return loop._finish(run or self.run, {'task_binding': binding}, report, patch='patch', ending='clean')

    def prompt(self, task='new task'):
        return hook.on_prompt({'session_id': 's', 'cwd': str(self.root), 'prompt': task})

    def deliver(self, surface):
        if surface == 'prompt':
            return json.dumps(self.prompt('task'))
        if surface == 'stop':
            return hook._stop_bound({'session_id': 's', 'cwd': str(self.root)}, self.binding, self.run,
                                    provider='anthropic:claude_code')['systemMessage']
        with patch.object(mcp, '_asked', lambda *a: self.binding):
            return json.dumps(mcp._step(str(self.root), 'task', 's', 'base'))

    def pending(self):
        self.finish()
        with patch.object(hook, '_context', side_effect=RuntimeError('context interrupted')):
            with self.assertRaisesRegex(RuntimeError, 'context interrupted'):
                self.prompt()
        asked = hook._task(self.run)
        return hook.current('s', asked), asked

    def test_crash_after_context_exit_retains_handoff(self):
        self.finish()
        @contextmanager
        def die_after_context(*a, **k):
            yield
            raise RuntimeError('reply never produced')
        with patch.object(hook, '_accepted_prompt', die_after_context):
            with self.assertRaisesRegex(RuntimeError, 'reply never produced'):
                self.prompt()
        self.assertIn('OLD REPORT', json.dumps(self.prompt()))

    def test_same_prompt_retries_until_later_tool_event(self):
        self.finish()
        self.assertIn('OLD REPORT', json.dumps(self.prompt()))
        retry = json.dumps(self.prompt())
        self.assertIn('OLD REPORT', retry)
        self.assertIn('Repeated completion report', retry)
        hook.on_tool({'session_id': 'different', 'cwd': str(self.root)})
        self.assertIn('OLD REPORT', json.dumps(self.prompt()))
        hook.on_tool({'session_id': 's', 'cwd': str(self.root)})
        self.assertNotIn('OLD REPORT', json.dumps(self.prompt()))

    def test_interrupted_switches_keep_order_and_task_labels(self):
        run, asked = self.pending()
        self.finish(run, asked, 'MIDDLE REPORT')
        with patch.object(hook, '_context', side_effect=RuntimeError('context interrupted')):
            with self.assertRaises(RuntimeError):
                self.prompt('third task')
        text = self.prompt('third task')['hookSpecificOutput']['additionalContext']
        self.assertIn('OLD REPORT', text)
        self.assertLess(text.index('OLD REPORT'), text.index('MIDDLE REPORT'))
        self.assertIn('task', text[:text.index('OLD REPORT')])
        self.assertIn(asked['task'], text[text.index('OLD REPORT'):text.index('MIDDLE REPORT')])

    def test_prompt_publication_holds_step_lock(self):
        self.finish()
        held = []
        @contextmanager
        def lock(run):
            held.append(run)
            try:
                yield
            finally:
                held.pop()
        publish = loop.completion_record.publish
        def checked_publish(run, payload, **kwargs):
            self.assertIn(run, held, 'prompt attempt published outside step lock')
            return publish(run, payload, **kwargs)
        with patch.object(loop, '_held', lock), patch.object(loop.completion_record, 'publish', checked_publish):
            self.prompt('task')

    def test_newer_finish_between_read_and_lock_is_delivered_without_write(self):
        self.finish()
        newer = []
        @contextmanager
        def lock(run):
            self.finish(report='NEWER REPORT')
            newer.append((run / 'finish.json').read_bytes())
            yield
        with patch.object(loop, '_held', lock):
            text = json.dumps(self.prompt('task'))
        self.assertIn('NEWER REPORT', text)
        # LEAD NOTE 2026-12-07 (follow-up repair 1, ruling 4): the replacement is handled as if read first. Its
        # completion payload and digest are kept, and this delivery's attempt is recorded against it under the
        # step lock; no older completion bytes replace the newer ones.
        saved = json.loads((self.run / 'finish.json').read_bytes())['payload']
        published = json.loads(newer[0])['payload']
        self.assertTrue(saved.pop('delivery_attempted', False))
        published.pop('delivery_attempted', None)
        self.assertEqual(saved, published)

    def test_prompt_saved_report_checks_current_patch(self):
        self.finish()
        self.identity = 'moved'
        self.assertIn(loop.CHANGED, self.deliver('prompt'))

    def test_first_pending_reply_rechecks_after_advance(self):
        for surface in ('stop', 'mcp'):
            with self.subTest(surface=surface):
                self.identity = 'patch'
                self.finish()
                advance = loop.advance
                def moved(*a, **k):
                    step = advance(*a, **k)
                    self.identity = 'moved'
                    return step
                with patch.object(loop, 'advance', moved):
                    self.assertIn(loop.CHANGED, self.deliver(surface))

    def test_changed_reply_rechecks_late_restoration(self):
        for surface in ('stop', 'mcp'):
            with self.subTest(surface=surface):
                self.identity = 'patch'
                self.finish()
                self.identity = 'moved'
                advance = loop.advance
                def restored(*a, **k):
                    step = advance(*a, **k)
                    self.assertEqual(step.note, loop.CHANGED)
                    self.identity = 'patch'
                    return step
                with patch.object(loop, 'advance', restored):
                    self.assertNotIn(loop.CHANGED, self.deliver(surface))
