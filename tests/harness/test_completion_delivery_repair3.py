"""Repair 3: current reports, durable delivery attempts, and live patch disclosures."""
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from g6.core import host_models
from g6.harness import completion_defaults as defaults, completion_hook as hook, completion_loop as loop
from g6.mcp import review_loop as mcp
from g6.workforce import repo_tests


class DeliveryRepair3Tests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[2] / '.build' / 'tmp' / ('repair3-' + uuid.uuid4().hex)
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

    def advance(self, run=None, binding=None):
        b = binding or self.binding
        return loop._advance(b['repo'], b['task'], b['base'], run or self.run, None, None, '', True, '')

    def stop(self):
        return hook._stop_bound({'session_id': 's', 'cwd': str(self.root)}, self.binding, self.run,
                                provider='anthropic:claude_code')

    def over_mcp(self):
        with patch.object(mcp, '_asked', lambda *a: self.binding):
            return mcp._step(str(self.root), 'task', 's', 'base')

    def prompt(self, task='new task'):
        return hook.on_prompt({'session_id': 's', 'cwd': str(self.root), 'prompt': task})

    def pending_handoff(self):
        self.finish()
        self.advance()
        def crash(*a, **k):
            raise RuntimeError('interrupted before returning prompt context')
        with patch.object(hook, '_context', crash), self.assertRaises(RuntimeError):
            self.prompt()
        fresh = hook._task(self.run)
        return hook.current('s', fresh), fresh

    def test_current_finished_report_precedes_pending_earlier_handoff(self):
        run, binding = self.pending_handoff()
        self.finish(run, binding, 'CURRENT REPORT')
        self.advance(run, binding)
        text = self.prompt()['hookSpecificOutput']['additionalContext']
        self.assertIn('CURRENT REPORT', text)
        # LEAD NOTE 2026-12-08 (follow-up repair 3, ruling 3): reports are delivered oldest first; an older pending
        # handoff precedes the current run's report, delivered or pending. Both reports keep their own identities.
        self.assertLess(text.index('OLD REPORT'), text.index('CURRENT REPORT'))
        self.assertIn("Previous task's report:", text)

    def test_current_pending_report_precedes_pending_earlier_handoff(self):
        run, binding = self.pending_handoff()
        self.finish(run, binding, 'CURRENT PENDING REPORT')
        text = self.prompt()['hookSpecificOutput']['additionalContext']
        self.assertIn('CURRENT PENDING REPORT', text)
        # LEAD NOTE 2026-12-08 (follow-up repair 3, ruling 3): reports are delivered oldest first; an older pending
        # handoff precedes the current run's report, delivered or pending. Both reports keep their own identities.
        self.assertLess(text.index('OLD REPORT'), text.index('CURRENT PENDING REPORT'))

    def test_delivered_handoff_is_consumed_before_next_prompt(self):
        self.finish()
        self.advance()
        self.assertIn('OLD REPORT', json.dumps(self.prompt()))
        fresh = hook._task(self.run)
        run = hook.current('s', fresh)
        loop._save(run, {'started': 123, 'check_repairs': 2})
        before = loop._load(run)
        # LEAD NOTE 2026-12-07 (follow-up ruling 1): a same-prompt retry repeats the produced handoff; only a later
        # same-session hook event acknowledges it, so a crash before the reply never loses the report.
        retry = json.dumps(self.prompt())
        self.assertIn('OLD REPORT', retry)
        self.assertIn('Repeated completion report', retry)
        hook.on_tool({'session_id': 's', 'cwd': str(self.root)})
        self.assertNotIn('OLD REPORT', json.dumps(self.prompt()))
        self.assertEqual(loop._load(run), before)

    def test_failed_first_attempt_marker_does_not_label_first_delivery_repeated(self):
        replace = os.replace
        denied_attempts = []
        def deny_attempt(source, destination):
            if Path(destination) == self.run / 'finish.json':
                body = json.loads(Path(source).read_bytes())['payload']
                if body.get('delivery_attempted') and not body['delivered']:
                    denied_attempts.append(destination)
                    raise PermissionError(5, 'synthetic attempt marker failure')
            return replace(source, destination)
        acknowledge = loop._ack_finish
        def ack_with_sidecar(session, step):
            self.assertTrue((session / 'finish_attempt.json').is_file())
            acknowledge(session, step)
        with patch.object(repo_tests, 'checked_repo', lambda repo: Path(repo)), \
                patch.object(repo_tests, 'change', lambda *a: SimpleNamespace(sources=('mod.py',))), \
                patch.object(loop.proposer, 'boundary', lambda *a: ''), \
                patch.object(loop, 'scout_host', lambda: None), \
                patch.object(loop, '_scouts_chosen', lambda: False), \
                patch.object(loop, '_final_review', lambda *a, **k: 'FIRST REPORT'), \
                patch.object(loop, '_ack_finish', ack_with_sidecar), \
                patch.object(os, 'replace', deny_attempt):
            text = self.stop()['systemMessage']
        self.assertIn('FIRST REPORT', text)
        self.assertNotIn('Repeated completion report', text)
        self.assertEqual(len(denied_attempts), 1)
        self.assertFalse((self.run / 'finish_attempt.json').exists())

    def test_recovery_without_any_durable_attempt_is_unmarked_on_both_surfaces(self):
        self.finish()
        replace_bytes = loop.completion_record.replace_bytes
        def deny_sidecar(path, body, **kwargs):
            if path == self.run / 'finish_attempt.json':
                raise PermissionError('synthetic sidecar failure')
            return replace_bytes(path, body, **kwargs)
        with patch.object(loop.completion_record, 'publish', side_effect=PermissionError('synthetic marker failure')), \
                patch.object(loop.completion_record, 'replace_bytes', deny_sidecar):
            for result in (self.stop(), self.over_mcp()):
                self.assertIn('OLD REPORT', json.dumps(result))
                self.assertNotIn('Repeated completion report', json.dumps(result))

    def deny_finish_replace(self, source, destination):
        if Path(destination) == self.run / 'finish.json':
            raise PermissionError(5, 'synthetic finish replacement failure')
        return self.replace(source, destination)

    def leave_attempt_sidecar(self):
        self.finish()
        self.replace = os.replace
        with patch.object(os, 'replace', self.deny_finish_replace):
            first = self.stop()['systemMessage']
        self.assertIn('OLD REPORT', first)
        self.assertNotIn('Repeated completion report', first)
        return self.run / 'finish_attempt.json'

    def test_sidecar_records_first_attempt_without_marking_first_delivery(self):
        sidecar = self.leave_attempt_sidecar()
        self.assertTrue(sidecar.is_file())
        self.assertFalse(loop._finish_record(self.run).get('delivery_attempted', False))
        envelope = json.loads(sidecar.read_bytes())
        self.assertEqual(envelope['payload']['digest'], loop._finish_record(self.run)['digest'])
        self.assertEqual(envelope['payload']['binding'], self.binding)
        self.assertEqual(envelope['sha256'], loop.cloud.sha256(
            loop.completion_record.canonical(envelope['payload'])))

    def test_later_stop_and_mcp_delivery_repeat_from_sidecar(self):
        sidecar = self.leave_attempt_sidecar()
        self.assertTrue(sidecar.is_file())
        with patch.object(os, 'replace', self.deny_finish_replace):
            for result in (self.stop(), self.over_mcp()):
                self.assertIn('OLD REPORT', json.dumps(result))
                self.assertIn('Repeated completion report', json.dumps(result))
        self.assertFalse(loop._finish_record(self.run)['delivered'])

    def test_sidecar_removed_after_successful_acknowledgement(self):
        sidecar = self.leave_attempt_sidecar()
        self.assertTrue(sidecar.is_file())
        self.assertIn('Repeated completion report', self.stop()['systemMessage'])
        self.assertTrue(loop._finish_record(self.run)['delivered'])
        self.assertFalse(sidecar.exists())

    def test_sidecar_removed_when_new_record_replaces_old_record(self):
        sidecar = self.leave_attempt_sidecar()
        self.assertTrue(sidecar.is_file())
        self.finish(report='NEW REPORT')
        self.assertFalse(sidecar.exists())
        text = self.stop()['systemMessage']
        self.assertIn('NEW REPORT', text)
        self.assertNotIn('Repeated completion report', text)

    def test_mismatched_or_torn_sidecar_does_not_mark_delivery_repeated(self):
        for damage in ('digest', 'binding', 'checksum', 'torn', 'attempt-type'):
            with self.subTest(damage=damage):
                # Each case starts with a genuine, unacknowledged attempt sidecar.
                self.run = self.folder('damaged-' + damage)
                sidecar = self.leave_attempt_sidecar()
                self.assertTrue(sidecar.is_file())
                if damage == 'torn':
                    sidecar.write_bytes(b'{"payload":')
                else:
                    envelope = json.loads(sidecar.read_bytes())
                    if damage == 'digest':
                        envelope['payload']['digest'] = 'other-record'
                    elif damage == 'binding':
                        envelope['payload']['binding'] = {**self.binding, 'task': 'other-task'}
                    elif damage == 'attempt-type':
                        envelope['payload']['delivery_attempted'] = 1
                    else:
                        envelope['sha256'] = 'bad-checksum'
                    if damage != 'checksum':
                        envelope['sha256'] = loop.cloud.sha256(
                            loop.completion_record.canonical(envelope['payload']))
                    sidecar.write_bytes(json.dumps(envelope).encode('utf-8'))
                text = self.stop()['systemMessage']
                self.assertIn('OLD REPORT', text)
                self.assertNotIn('Repeated completion report', text)
                self.assertFalse(sidecar.exists())

    def test_stop_and_mcp_disclose_edit_after_ended_reply_identically(self):
        self.finish()
        self.advance()
        ended = loop._ended_reply
        def edit_after_reply(*args):
            reply = ended(*args)
            self.identity = 'edited'
            return reply
        with patch.object(loop, '_ended_reply', edit_after_reply):
            stopped = self.stop()
            self.identity = 'patch'
            over_mcp = self.over_mcp()
        self.assertIn(loop.CHANGED, stopped['systemMessage'])
        self.assertEqual(stopped['systemMessage'], over_mcp['report'])
        self.assertEqual(over_mcp['ending'], 'untested')

    def test_restored_identity_clears_saved_changed_reply_on_stop(self):
        self.identity = 'edited'
        self.finish()
        self.identity = 'patch'
        text = self.stop()['systemMessage']
        self.assertIn('OLD REPORT', text)
        self.assertNotIn('earlier patch', text)

    def test_restored_identity_clears_saved_changed_reply_on_mcp(self):
        self.identity = 'edited'
        self.finish()
        self.identity = 'patch'
        result = self.over_mcp()
        self.assertIn('OLD REPORT', result['report'])
        self.assertNotIn('earlier patch', result['report'])
