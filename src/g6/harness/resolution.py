# SPDX-License-Identifier: Apache-2.0
"""Deterministic interventions derived from an assessment; no execution or authority."""
from __future__ import annotations

import copy
import hashlib
from pathlib import Path

from g6.core.component_process import ContainmentFailure, ExecutionInterrupted
from g6.harness import verification_search as vs

LETS_THROUGH = (ExecutionInterrupted, ContainmentFailure)


def build(assessment: dict, *, repo: str, task: str, _execution_findings=None) -> list[dict]:
    requirements = assessment.get('requirements', [])
    stated = [{key: r[key] for key in ('id', 'text') if key in r} |
              {'checks': [c['id'] for c in r.get('checks', []) if c.get('provenance', 'stated') == 'stated']}
              for r in requirements]
    out = []
    # The review's own scope, so each call runs against what the review ran against: the base commit it resolved (a
    # moving name such as HEAD read once, as a commit) and the import roots it ran with.
    scope = assessment.get('scope') or {}
    within = {**({'base': scope['base_commit']} if isinstance(scope.get('base_commit'), str)
                 and scope['base_commit'] else {}),
              **({'import_roots': list(scope['import_roots'])} if isinstance(scope.get('import_roots'), list)
                 and scope['import_roots'] else {})}

    def entry(requirement, behaviour, call, *, person=None, model=False, check=''):
        call['arguments'].update(within)
        try:
            proposed = vs.proposed_checks(call['arguments'].get('proposed_checks', []),
                                          {r['id'] for r in call['arguments']['requirements']})
            vs.placements(Path(repo), proposed)
        except LETS_THROUGH:
            raise
        except (ValueError, OSError):
            assessment.setdefault('completion', {}).setdefault('follow_up_notes', []).append({
                'reason': 'G6_E_FOLLOW_UP_PLACEMENT',
                'message': 'Follow-up withheld: proposed check placement refused.'})
            return
        needs = {'isolation': True, 'sensitive_allow': 'patch_review.review',
                 'consent': ['client_request', 'client_repository'], 'model': model}
        out.append({'requirement': requirement, **({'check': check} if check else {}),
                    'untested': ' '.join(behaviour.split()), 'cheapest_check': call,
                    # Static needs are not observed grants or proof of available isolation.
                    'agent_can_run_now': not any(needs.values()), 'needs': needs,
                    'needs_person': person or ('allow patch_review.review; consent and isolation must be admitted'
                                              + ('; configure a model to propose a check' if model else ''))})

    for req in requirements:
        if req.get('status') != 'not_established':
            continue
        current = next(r for r in stated if r['id'] == req['id'])
        args = {'repo': repo, 'task': task, 'requirements': [current]}
        # With no test binding, G6 can ask its configured proposer for one; no call is made here.
        model = not bool(current['checks'])
        if model:
            args['search'] = {'propose': True}
        entry(req['id'], req['text'], {'tool': 'g6_review_patch', 'arguments': args}, model=model)
    completion = assessment.get('completion', {})
    findings = (_execution_findings if _execution_findings is not None else
                completion.get('defects_reproduced', {}).get('proposed_checks', []))
    for failure in findings:
        if failure.get('result') not in ('counterexample', 'unconfirmed_failure'):
            continue
        # The patch run's reading by the one rule (``verification_search.evidence_class``): a collection or probe
        # error reproduced no expectation, whatever the live search classified.
        if failure.get('evidence_class') not in ('defect', 'pass'):
            continue
        reproduction = failure.get('reproduction', {})
        ident = failure.get('requirement', '')
        requirement = next((r for r in stated if r['id'] == ident),
                           {'id': ident or 'retained', 'text': 'The previously reproduced expectation holds', 'checks': []})
        args = {'repo': repo, 'task': task, 'requirements': [requirement]}
        instance = failure.get('template_instance')
        if isinstance(instance, dict):
            # A compiled template's finding replays its instance, so the review compiles and judges it as the template
            # does (a differential instance's difference refutes; a formal one replays its traces), never as free text.
            args['template_instances'] = [{**instance, 'id': 'settle-reproduction',
                                           'requirement_id': requirement['id']}]
        elif reproduction.get('text'):
            # The reproduction ran the selected test only; the replay selects the same one.
            test = str(reproduction.get('node', '')).partition('::')[2]
            source = str(reproduction['text'])
            file = str(reproduction.get('file') or str(reproduction.get('node', '')).partition('::')[0])
            # A reproduction names its placed file. Remove only G6's exact source-hash folder,
            # keeping the original proposal's relative directory and filename for a fresh placement.
            parts = file.split('/')
            placed_folder = vs.FOLDER + hashlib.sha256(source.encode('utf-8')).hexdigest()[:12]
            if len(parts) > 1 and parts[-2] == placed_folder:
                file = '/'.join([*parts[:-2], parts[-1]])
            args['proposed_checks'] = [{'id': 'settle-reproduction', 'requirement_id': requirement['id'],
                'intent': 'preserve' if failure['result'] == 'counterexample' else 'change',
                'file': file, 'source': source,
                **({'test': test} if test else {})}]
        entry(ident, f"The expectation reproduced by {failure.get('check', 'the proposed check')} is unconfirmed.",
              {'tool': 'g6_review_patch', 'arguments': args}, check=failure.get('check', ''),
              person=f"confirm whether the reproduced expectation for {ident or 'the retained check'} is intended "
                     'through g6_confirm_behaviour')
    return copy.deepcopy(out)
