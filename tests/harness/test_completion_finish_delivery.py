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
from g6.core import host_models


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
        for target, name, replacement in (
            (host_models, 'find_program', lambda *a, **k: None),
            (defaults, 'consent_notice', lambda: ''),
        ):
            guard = patch.object(target, name, replacement)
            guard.start()
            self.addCleanup(guard.stop)

    def advance(self, task='task'):
        return loop._advance(self.run, task, 'base', self.run, None, None, '', True, '')

    def finish(self, **kwargs):
        return loop._finish(self.run, self.state, 'PAID REPORT', patch='patch', **kwargs)

    def stop(self):
        return hook._stop_bound({'session_id': 's', 'cwd': str(self.run)}, self.binding, self.run,
                                provider='anthropic:claude_code')

    def test_edited_acknowledged_stop_discloses_earlier_patch(self):
        self.finish(ending='clean')
        self.advance()
        self.identity = 'edited'
        got = self.advance()
        self.assertEqual(got.ending, 'untested')
        self.assertEqual(got.note, loop.CHANGED)
        self.assertIn(loop.CHANGED, self.stop()['systemMessage'])
        self.assertIn('PAID REPORT', got.text)

    def test_last_boundary_retry_guard_keeps_report_disclosure_and_retry(self):
        self.state.update(done=True, reviewed_unconfined='patch', code=loop.NO_CLEAN_REVIEW, ending='untested')
        self.finish(code=loop.NO_CLEAN_REVIEW, ending='untested')
        self.advance()
        def harness():
            self.identity = 'edited'
            return SimpleNamespace()
        with patch.object(loop, '_unconfined_again', lambda *a: True), \
                patch.object(loop, 'scout_host', lambda: SimpleNamespace()), \
                patch.object(repo_tests, 'checked_repo', lambda repo: Path(repo)), \
                patch.object(repo_tests, 'change', lambda *a: SimpleNamespace(sources=('mod.py',))), \
                patch.object(loop.proposer, 'boundary', lambda *a: ''), \
                patch.object(loop, 'harness', harness):
            got = self.advance()
        self.assertIn('PAID REPORT', got.text)
        self.assertEqual(got.note, loop.CHANGED)
        self.assertEqual(got.ending, 'untested')
        self.assertEqual(loop._load(self.run)[loop.UNCONFINED_READ], 'patch')

    def test_failed_ack_marks_every_later_stop_and_mcp_delivery_as_repeat(self):
        self.finish(ending='clean')
        replace = os.replace
        def deny(src, dst):
            if Path(dst) == self.run / 'finish.json':
                raise PermissionError(5, 'reader holds finish.json')
            return replace(src, dst)
        with patch.object(os, 'replace', deny):
            first, second = self.stop(), self.stop()
            with patch.object(hook, 'folder', lambda *a: self.run), \
                    patch.object(mcp, '_asked', lambda *a: self.binding), \
                    patch.object(loop, '_held', lambda *a: nullcontext()):
                repeated_mcp = mcp._step(str(self.run), 'task', 's', 'base')
        self.assertIn('PAID REPORT', first['systemMessage'])
        self.assertIn('Repeated completion report', second['systemMessage'])
        self.assertIn('Repeated completion report', json.dumps(repeated_mcp))
        self.assertEqual(repeated_mcp['note'], 'Repeated completion report. ' + loop.ALREADY_ENDED)
        self.assertFalse(loop._finish_record(self.run)['delivered'])

    def test_failed_attempt_then_successful_ack_still_marks_retry(self):
        self.finish()
        replace = os.replace
        def deny(src, dst):
            if Path(dst) == self.run / 'finish.json':
                raise PermissionError(5, 'reader holds finish.json')
            return replace(src, dst)
        with patch.object(os, 'replace', deny):
            self.stop()
        self.assertIn('Repeated completion report', self.stop()['systemMessage'])

    def test_first_generated_report_records_attempt_before_acknowledgement(self):
        def interrupted_ack(session, step):
            self.assertTrue(loop._finish_record(session).get('delivery_attempted'))
            raise Death
        with patch.object(repo_tests, 'checked_repo', lambda repo: Path(repo)), \
                patch.object(repo_tests, 'change', lambda *a: SimpleNamespace(sources=('mod.py',))), \
                patch.object(loop.proposer, 'boundary', lambda *a: ''), \
                patch.object(loop, 'scout_host', lambda: None), \
                patch.object(loop, '_scouts_chosen', lambda: False), \
                patch.object(loop, '_final_review', lambda *a, **k: 'PAID REPORT'), \
                patch.object(loop, '_ack_finish', interrupted_ack), self.assertRaises(Death):
            self.advance()
        self.assertIn('Repeated completion report', self.stop()['systemMessage'])

    def test_mcp_late_identity_check_retains_repeat_marker(self):
        self.finish(ending='clean')
        self.advance()
        ended = loop._ended_reply
        def edit_after_ended(*args):
            reply = ended(*args)
            self.identity = 'edited'
            return reply
        with patch.object(loop, '_ended_reply', edit_after_ended), \
                patch.object(hook, 'folder', lambda *a: self.run), \
                patch.object(mcp, '_asked', lambda *a: self.binding), \
                patch.object(loop, '_held', lambda *a: nullcontext()):
            got = mcp._step(str(self.run), 'task', 's', 'base')
        self.assertEqual(got['ending'], 'untested')
        self.assertIn(loop.CHANGED, got['report'])
        self.assertIn('Repeated completion report', json.dumps(got))

    def test_prompt_crash_during_binding_switch_keeps_previous_report_and_one_new_run(self):
        for boundary in ('before-task', 'after-task', 'after-checksum', 'context'):
            with self.subTest(boundary=boundary):
                run = self.run / boundary
                run.mkdir()
                binding = loop._task_binding(run, 'task', 'base')
                loop._finish(run, {'task_binding': binding}, 'PAID REPORT', patch='patch')
                loop.completion_record.write_retained(run / 'task.json', json.dumps(binding).encode())
                next_run = run / 'next'
                next_run.mkdir()
                replace, context = os.replace, hook._context
                def crash(src, dst):
                    if boundary == 'before-task' and Path(dst) == run / 'task.json':
                        raise Death
                    replace(src, dst)
                    if (boundary == 'after-task' and Path(dst) == run / 'task.json' or
                            boundary == 'after-checksum' and Path(dst) == run / 'task.sha256'):
                        raise Death
                def die_in_context(*args, **kwargs):
                    raise Death
                with patch.object(hook, 'folder', lambda key: run if key == 's' else next_run), \
                        patch.object(hook, '_hook_entry', lambda *a, **k: nullcontext()), \
                        patch.object(hook, '_accepted_prompt', lambda *a, **k: nullcontext()), \
                        patch.object(hook, '_one_prompt', lambda *a: nullcontext()), \
                        patch.object(hook, '_here', lambda *a: (run, 'base')), \
                        patch.object(hook, '_hint', lambda *a: ''), \
                        patch.object(hook, '_session_summary', lambda *a: ''):
                    event = {'session_id': 's', 'cwd': str(run), 'prompt': 'new task'}
                    with patch.object(os, 'replace', crash), \
                            patch.object(hook, '_context', die_in_context if boundary == 'context' else context), \
                            self.assertRaises(Death):
                        hook.on_prompt(event)
                    retry = hook.on_prompt(event)
                    self.assertIn("Previous task's report:", json.dumps(retry))
                    self.assertIn('Repeated completion report', json.dumps(retry))
                    self.assertIn('PAID REPORT', json.dumps(retry))
                    self.assertEqual(hook._task(run)['run'], 1)
                    self.assertEqual(hook.current('s', hook._task(run)), next_run)
                    loop._save(next_run, {'started': 123, 'check_repairs': 1})
                    new_state = loop._load(next_run)
                    # LEAD NOTE 2026-12-07 (lim-stop follow-up ruling 1, superseding repair 3's note): the same
                    # prompt repeats the handoff until a later hook event of this session acknowledges it.
                    repeated = json.dumps(hook.on_prompt(event))
                    self.assertIn('PAID REPORT', repeated)
                    self.assertIn('Repeated completion report', repeated)
                    self.assertEqual(loop._load(next_run), new_state)
                    self.assertEqual(hook._task(run)['run'], 1)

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
        loop._save(self.run, {'done': True, 'code': loop.NO_CLEAN_REVIEW, 'ending': 'untested'})
        self.assertIn('PAID REPORT', self.advance().text)

    def test_mcp_repeat_keeps_report_bytes_and_marks_repeat(self):
        self.finish(ending='clean')
        with patch.object(hook, 'folder', lambda *a: self.run), \
                patch.object(mcp, '_asked', lambda *a: self.binding), \
                patch.object(loop, '_held', lambda *a: nullcontext()):
            first = mcp._step(str(self.run), 'task', 's', 'base')
            again = mcp._step(str(self.run), 'task', 's', 'base')
        self.assertEqual(first['report'], again['report'])
        self.assertNotIn('note', first)
        self.assertEqual(again['note'], loop.ALREADY_ENDED)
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
        self.state.update(reviews=[{'verdict': 'SECRET', 'file': 'SECRET', 'results': {'SECRET': 'passed'}, 'patch': 'SECRET'}],
                          final_assessment={'not_checked': ['SECRET']}, requests_sent=999, stop='SECRET')
        self.finish(code=loop.NO_CLEAN_REVIEW)
        self.advance()
        with patch.object(hook, 'folder', lambda *a: self.run), \
                patch.object(mcp, '_asked', lambda *a: {**self.binding, 'task': 'other'}), \
                patch.object(loop, '_held', lambda *a: nullcontext()):
            result = mcp._step(str(self.run), 'other', 's', 'base')
        self.assertNotIn('SECRET', json.dumps(result))
        self.assertNotIn('PAID REPORT', json.dumps(result))
        self.assertNotIn('999', json.dumps(result))

    def test_undelivered_foreign_record_never_supplies_mcp_fields(self):
        self.state.update(reviews=[{'verdict': 'SECRET', 'file': 'SECRET', 'results': {'SECRET': 'passed'}, 'patch': 'SECRET'}],
                          final_assessment={'not_checked': ['SECRET']})
        self.finish(code=loop.NO_CLEAN_REVIEW)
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
        self.state.update(done=True, code=loop.NO_CLEAN_REVIEW, ending='untested', reviewed_unconfined='patch')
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
