# SPDX-License-Identifier: Apache-2.0
"""Additive attribution comparison beside the unchanged frozen-reply tests."""
import ast
import copy
import subprocess
from types import SimpleNamespace
from uuid import UUID

from g6.harness import patch_report, patch_review


def attributed(reply):
    """Remove only the new schema leaves, first checking every one says observed_by_g6.

    Ported from the source branch's test_reply_inventory.py; the existing base test is not edited.
    """
    reply = copy.deepcopy(reply)
    assessment = reply['assessment']
    completion = assessment.get('completion') or {}
    required = [assessment, *reply['evidence'], *assessment['scope']['checks_run'],
                *(completion.get('demonstrated') or []),
                *((completion.get('defects_reproduced') or {}).get('stated_and_repository_checks') or [])]
    optional = [*(completion.get('activities') or []),
                *((completion.get('defects_reproduced') or {}).get('proposed_checks') or []),
                *(one['check'] for one in (assessment.get('confirmed_expectations') or {}).get('expectations') or [])]
    for leaf in required:
        assert leaf.pop('evidence_status') == 'observed_by_g6'
    for leaf in optional:
        assert leaf.pop('evidence_status', 'observed_by_g6') == 'observed_by_g6'
    return reply


def test_observed_reply_keeps_all_base_fields_after_checked_additive_attribution(monkeypatch):
    # restated (lead ruling, 0.5.1): control.py:380-388 adds optional claim advice; disable it for frozen attribution parity.
    monkeypatch.setenv('G6_OVERCLAIM', 'off')
    renderer = {'__name__': 'clarity_base_renderer'}
    text = subprocess.check_output(['git', 'show', '2d9a37f6:src/g6/harness/patch_report.py']).decode('utf-8')
    exec(compile(text, '<base renderer>', 'exec'), renderer)
    source = subprocess.check_output(['git', 'show', '2d9a37f6:src/g6/harness/patch_review.py']).decode('utf-8')
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == '_reply')
    namespace = dict(vars(patch_review))
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<base reply>', 'exec'), namespace)
    monkeypatch.setattr(patch_review, 'time', SimpleNamespace(monotonic=lambda: 10))
    namespace['time'] = patch_review.time
    monkeypatch.setattr(patch_review, 'uuid', SimpleNamespace(uuid4=lambda: UUID(int=1)))
    namespace['uuid'] = patch_review.uuid
    run = patch_review._record(1, 'stated checks and extra tests', ['test_sum.py::test_sum'],
                               {'verdict': 'passed', 'passed': 1})
    # LEAD NOTE 2026-12-06: 716a4b2f the reply builds additive follow-up calls from change.repo
    # (completion.follow_up, empty here); the base reply predates them, so the fake change names a repo and the
    # comparison sets the empty list aside, as attributed() does for the other additive leaves.
    args = (SimpleNamespace(base_commit='base', files=[], repo='repo'), [], [], [], [run], [], [], {}, {}, [],
            'artifact', 'sum', {}, 9)
    actual = patch_review._reply(*copy.deepcopy(args))
    assert actual['assessment']['completion'].pop('follow_up') == []
    with monkeypatch.context() as old:
        old.setattr(patch_report, 'safe_render', renderer['safe_render'])
        expected = namespace['_reply'](*copy.deepcopy(args))
    assert attributed(actual) == expected
