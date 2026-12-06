"""Deterministic finish delivery regressions; runnable with unittest as well as pytest.

These tests create ordinary directories inside .build and never use host programs.
"""
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
import uuid
from contextlib import nullcontext
from types import SimpleNamespace

from g6.harness import completion_loop as loop, completion_defaults as defaults, completion_hook as hook
from g6.mcp import review_loop as mcp
from g6.workforce import repo_tests


class Death(BaseException):
    pass


class FinishDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.run = Path(__file__).resolve().parents[2] / '.build' / 'tmp' / ('delivery-' + uuid.uuid4().hex)
        self.run.mkdir(parents=True)
        self.binding = loop._task_binding(self.run, 'task', 'base')
        self.state = {'task_binding': self.binding}
        self.identity = 'patch'
        for target, replacement in (
            ('_patch_now', lambda *a: self.identity),
            ('_unconfined_again', lambda *a: False),
            ('settle', lambda: None),
            ('critic_host', lambda: None),
        ):
            guard = patch.object(loop, target, replacement)
            guard.start()
            self.addCleanup(guard.stop)
        guard = patch.object(defaults, 'blocking_enabled', lambda: True)
        guard.start()
        self.addCleanup(guard.stop)

    def advance(self, task='task'):
        return loop._advance(self.run, task, 'base', self.run, None, None, '', True, '')

    def finish(self, **kwargs):
        return loop._finish(self.run, self.state, 'PAID REPORT', patch='patch', **kwargs)

    def test_acknowledged_stop_repeats_the_report(self):
        self.finish()
        self.advance()
        again = self.advance()
        self.assertEqual(again.note, loop.ALREADY_ENDED)
        self.assertIn('PAID REPORT', again.text)
        self.assertIn('repeat', (again.text + again.note).lower())

    def test_crash_after_ack_replace_repeats_report(self):
        self.finish()
        replace = os.replace
        def die(src, dst):
            replace(src, dst)
            if Path(dst) == self.run / 'finish.json':
                raise Death
        with patch.object(os, 'replace', die), self.assertRaises(Death):
            self.advance()
        self.assertIn('PAID REPORT', self.advance().text)

    def test_acknowledged_record_recovers_missing_projection(self):
        self.finish()
        self.advance()
        (self.run / 'state.json').unlink()
        self.assertIn('PAID REPORT', self.advance().text)

    def test_ended_projection_without_digest_still_repeats_record(self):
        self.finish()
        self.advance()
        loop._save(self.run, {'done': True})
        self.assertIn('PAID REPORT', self.advance().text)

    def test_mcp_repeat_keeps_report_bytes_and_marks_repeat(self):
        self.finish(ending='clean')
        with patch.object(hook, 'folder', lambda *a: self.run), \
                patch.object(mcp, '_asked', lambda *a: self.binding), \
                patch.object(loop, '_held', lambda *a: nullcontext()):
            first = mcp._step(str(self.run), 'task', 's', 'base')
            again = mcp._step(str(self.run), 'task', 's', 'base')
        self.assertEqual(first['report'], again['report'])
        self.assertIn('repeat', again['note'].lower())

    def test_repeated_open_result_does_not_rewrite_the_report(self):
        self.state.update(check_repairs=loop.MAX_REPAIRS, final_assessment={
            'completion': {'defects_reproduced': {'stated_and_repository_checks': [
                {'code': 'check_failed', 'check': 'test_value',
                 'reproduction': {'command': 'pytest test_value.py'}}]}}})
        self.finish()
        self.advance()
        first_report = loop._finish_record(self.run)['completion']['report']
        for _ in range(3):
            got = self.advance()
            self.assertIn(first_report, got.text)
            self.assertEqual(loop._finish_record(self.run)['completion']['report'], first_report)

    def test_ack_permission_error_does_not_discard_reply(self):
        self.finish()
        replace = os.replace
        def deny(src, dst):
            if Path(dst) == self.run / 'finish.json':
                raise PermissionError(5, 'reader holds finish.json')
            return replace(src, dst)
        with patch.object(os, 'replace', deny):
            self.assertIn('PAID REPORT', self.advance().text)
            self.assertIn('PAID REPORT', self.advance().text)

    def test_foreign_record_never_supplies_mcp_fields(self):
        self.state.update(reviews=[{'verdict': 'SECRET', 'results': {'SECRET': 'passed'}, 'patch': 'SECRET'}],
                          final_assessment={'not_checked': ['SECRET']}, requests_sent=999, stop='SECRET')
        self.finish(code='G6_E_SECRET')
        self.advance()
        with patch.object(hook, 'folder', lambda *a: self.run), \
                patch.object(mcp, '_asked', lambda *a: {**self.binding, 'task': 'other'}), \
                patch.object(loop, '_held', lambda *a: nullcontext()):
            result = mcp._step(str(self.run), 'other', 's', 'base')
        self.assertNotIn('SECRET', json.dumps(result))
        self.assertNotIn('PAID REPORT', json.dumps(result))
        self.assertNotIn('999', json.dumps(result))

    def test_undelivered_foreign_record_never_supplies_mcp_fields(self):
        self.state.update(reviews=[{'verdict': 'SECRET', 'results': {'SECRET': 'passed'}, 'patch': 'SECRET'}],
                          final_assessment={'not_checked': ['SECRET']})
        self.finish(code='G6_E_SECRET')
        with patch.object(hook, 'folder', lambda *a: self.run), \
                patch.object(mcp, '_asked', lambda *a: {**self.binding, 'task': 'other'}), \
                patch.object(loop, '_held', lambda *a: nullcontext()):
            result = mcp._step(str(self.run), 'other', 's', 'base')
        self.assertNotIn('SECRET', json.dumps(result))
        self.assertNotIn('PAID REPORT', json.dumps(result))

    def test_binding_is_checked_on_record_read_after_loading_state(self):
        self.finish()
        current = loop._finish_record(self.run)
        donor = self.run / 'donor'
        donor.mkdir()
        loop._finish(donor, {'task_binding': {**self.binding, 'task': 'other'}}, 'SECRET', patch='patch')
        foreign = loop._finish_record(donor)
        readings = iter([current, foreign])
        with patch.object(loop, '_finish_record', lambda *a: next(readings)):
            got = loop._advance_inner(self.run, 'task', 'base', self.run, None, None, '', True, '')
        self.assertNotIn('SECRET', got.text + got.note + got.code)
        self.assertEqual(got.note, loop.CHANGED)

    def test_edit_inside_replace_is_disclosed_and_keeps_retry(self):
        self.state.update(done=True, code='old-code', ending='untested', reviewed_unconfined='patch')
        loop._save(self.run, self.state)
        candidate = dict(self.state)
        candidate.pop(loop.UNCONFINED_READ)
        replace = os.replace
        def edit(src, dst):
            if Path(dst) == self.run / 'finish.json':
                self.identity = 'edited'
            return replace(src, dst)
        with patch.object(os, 'replace', edit):
            got = loop._finish(self.run, candidate, 'PAID REPORT', patch='patch')
        self.assertEqual(got.note, loop.CHANGED)
        self.assertEqual(got.ending, 'untested')
        self.assertEqual(loop._load(self.run)[loop.UNCONFINED_READ], 'patch')
        self.assertIn('PAID REPORT', self.advance().text)

    def test_changed_recovery_is_untested_on_mcp(self):
        self.finish(ending='clean')
        self.identity = 'edited'
        with patch.object(hook, 'folder', lambda *a: self.run), \
                patch.object(mcp, '_asked', lambda *a: self.binding), \
                patch.object(loop, '_held', lambda *a: nullcontext()):
            result = mcp._step(str(self.run), 'task', 's', 'base')
        self.assertEqual(result['ending'], 'untested')
        self.assertIn('PAID REPORT', result['report'])

    def prompt(self, task='task'):
        asked = dict(self.binding)
        loop.completion_record.write_retained(self.run / 'task.json', json.dumps(asked).encode())
        next_run = self.run / 'next'
        next_run.mkdir()
        with patch.object(hook, 'folder', lambda key: self.run if key == 's' else next_run), \
                patch.object(hook, '_hook_entry', lambda *a, **k: nullcontext()), \
                patch.object(hook, '_accepted_prompt', lambda *a, **k: nullcontext()), \
                patch.object(hook, '_here', lambda *a: (self.run, 'base')), \
                patch.object(hook, '_one_prompt', lambda *a: nullcontext()):
            result = hook.on_prompt({'session_id': 's', 'cwd': str(self.run), 'prompt': task})
            return result, hook.current('s', hook._task(self.run))

    def test_prompt_does_not_strand_pending_report(self):
        self.finish()
        result, current = self.prompt()
        self.assertEqual(current, self.run)
        self.assertIn('PAID REPORT', json.dumps(result))
        self.assertIn('PAID REPORT', self.advance().text)

    def test_prompt_keeps_acknowledged_record_until_report_is_returned(self):
        self.finish()
        self.advance()
        result, current = self.prompt()
        self.assertEqual(current, self.run)
        self.assertIn('PAID REPORT', json.dumps(result))

    def test_different_binding_prompt_delivers_previous_report_and_reviews_new_task_once(self):
        self.state['reviewed'] = 'patch'
        self.finish()
        result, current = self.prompt('next request')
        context = result['hookSpecificOutput']['additionalContext']
        self.assertIn("Previous task's report:", context)
        self.assertIn('PAID REPORT', context)
        self.assertEqual(current, self.run / 'next')
        asked = hook._task(self.run)
        self.assertEqual(asked, {**self.binding, 'task': 'task\n\nnext request', 'run': 1})
        self.assertIsNone(loop._finish_record(current))

        reviews = []
        def review(root, task, base, **kwargs):
            reviews.append((root, task, base))
            return 'NEW TASK REPORT'

        with patch.dict(os.environ, {'G6_WORKFLOW_RECORD': 'off'}), \
                patch.object(repo_tests, 'checked_repo', lambda repo: Path(repo)), \
                patch.object(repo_tests, 'change', lambda *a: SimpleNamespace(sources=('mod.py',))), \
                patch.object(loop.proposer, 'boundary', lambda *a: ''), \
                patch.object(loop, '_scouts_chosen', lambda: False), \
                patch.object(loop, 'scout_host', lambda: None), \
                patch.object(loop, '_final_review', review):
            event = {'session_id': 's', 'cwd': str(self.run)}
            first = hook._stop_bound(event, asked, current, provider='anthropic:claude_code')
            again = hook._stop_bound(event, asked, current, provider='anthropic:claude_code')
        self.assertIn('NEW TASK REPORT', first['systemMessage'])
        self.assertIn('NEW TASK REPORT', again['systemMessage'])
        self.assertNotIn('PAID REPORT', json.dumps([first, again]))
        self.assertEqual(reviews, [(self.run, 'task\n\nnext request', 'base')])
        self.assertEqual(loop._finish_record(current)['completion']['binding'],
                         {**self.binding, 'task': 'task\n\nnext request'})


if __name__ == '__main__':
    unittest.main()
