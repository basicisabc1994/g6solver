"""Adversarial follow-up; run only via run_review.py REV for revision isolation."""
import json
from dataclasses import replace

import pytest

from g6.core.ledger import canonical
from g6.invariants import check_envelope
from g6.metaharness.surface import Surface
from tests.metaharness import _rig as rig
from tests._review_wimprover2.test_malformed import request
from tests._review_wimprover2.test_credit import approved

CAP = 1_048_576
MARKER = 'WITHHELD_FUB1_'


def envelope(reply):
    assert {'completion_state', 'warning_card', 'evidence', 'request_id', 'run_id'} <= reply.keys()
    assert check_envelope(reply) == []
    assert reply['code'] == reply['warning_card']['code']


def bounded_refusal(reply):
    envelope(reply)
    size = len(canonical(reply).encode('utf-8'))
    echoed = MARKER in canonical(reply)
    assert not echoed, f'over-cap input echoed in reply ({size} canonical bytes)'
    assert size < CAP, f'reply contains {size} canonical bytes'
    assert reply['completion_state'] == 'blocked-escalated'


def surface_for(tmp_path):
    wf, _ = rig.build(7)
    surface = Surface({'arith': {'workflow': wf, 'workspace': tmp_path / 'ws'}},
                      workflow_root=tmp_path / 'workflows')
    assert surface.harness('arith').confirm('Ada')['code'] == 'G6_E_META_CONFIRMED'
    return surface


@pytest.mark.parametrize('payload', ['unknown-field', 'routing', 'proposer', 'hints'])
def test_oversized_proposal_input_withheld_mcp(tmp_path, payload):
    surface = surface_for(tmp_path)
    huge = MARKER * 90_000
    profile = {'prompt': 'CAREFUL'}
    args = {'workflow': 'arith'}
    if payload == 'unknown-field':
        profile[huge] = True
    elif payload == 'routing':
        profile['routing'] = {'answer': huge}
    elif payload == 'hints':
        profile['hints'] = [huge]
    else:
        args['proposer'] = huge
    args['profile_json'] = json.dumps(profile)
    assert len(canonical(args).encode()) > CAP
    bounded_refusal(request(surface, 'metaharness_propose', args))


@pytest.mark.parametrize('route', ['mcp', 'cli'])
def test_oversized_lookup_name_withheld(tmp_path, monkeypatch, capsys, route):
    surface = surface_for(tmp_path)
    name = MARKER * 90_000
    if route == 'mcp':
        reply = request(surface, 'metaharness_inspect', {'workflow': name})
    else:
        import g6.cli
        monkeypatch.setattr('g6.metaharness.surface.Surface', lambda: surface)
        g6.cli._main(['workflow', 'inspect', name])
        reply = json.loads(capsys.readouterr().out)
    bounded_refusal(reply)


def add_drift(mh):
    from g6.metaharness import monitor
    for index in range(monitor.pairs_to_detect(1.0, mh.workflow.policy.demote_alpha) + 1):
        mh.ledger.append('run', f'fub1-audit-{index}', {
            'workflow_digest': mh.workflow.digest(),
            'profile_digest': mh.store.versions()[1]['profile_digest'],
            'purpose': 'audit', 'completion_state': 'qualified-draft',
            'head_version': 1, 'difference': 1.0})


def test_missing_credit_history_monitor_returns_envelope(approved):
    from g6.metaharness.api import confirmations_path
    surface = approved[0]
    mh = surface.harness('arith')
    confirmation = confirmations_path(mh.workspace)
    path = confirmation.parent.parent / 'credit' / (confirmation.stem + '.jsonl')
    path.unlink(missing_ok=True)
    add_drift(mh)
    reply = mh.monitor()
    envelope(reply)
    assert reply['code'] in ('G6_E_META_DRIFT_DEMOTED', 'G6_E_META_WORKFLOW_INVALID')


def test_non_object_credit_entry_forfeits_credit_with_envelope(approved):
    from g6.metaharness.api import confirmations_path
    surface, wf, careful, brief, _, _ = approved
    mh = surface.harness('arith')
    confirmation = confirmations_path(mh.workspace)
    path = confirmation.parent.parent / 'credit' / (confirmation.stem + '.jsonl')
    path.parent.mkdir(parents=True, exist_ok=True)
    # Valid JSON with invalid ledger shape: this must be uncertain history.
    path.write_text('null\n', encoding='utf-8')
    fresh = Surface({'arith': {'workflow': wf, 'workspace': mh.workspace,
                              'strategies': [careful, brief], 'clock': rig.Clock()}})
    reply = request(fresh, 'metaharness_propose', {'workflow': 'arith'})
    envelope(reply)
    assert reply['strategy_choice']['credit']['careful']['approved'] == 0


@pytest.mark.parametrize('route', ['mcp', 'cli'])
def test_oversized_saved_workflow_withheld_before_validation(tmp_path, monkeypatch, capsys, route):
    root = tmp_path / 'workflows'
    folder = root / 'saved'
    folder.mkdir(parents=True)
    specification = {'name': 'saved', 'task': 'Compute {input}',
                     'cases': [{'input': 'one', 'expected': '1'}, {'input': 'two', 'expected': '2'}],
                     'baseline_code': {'main.py': 'def solve(task): return task'},
                     MARKER * 90_000: True}
    assert len(canonical(specification).encode()) > CAP
    (folder / 'workflow.json').write_text(json.dumps(specification), encoding='utf-8')
    surface = Surface(workflow_root=root)
    if route == 'mcp':
        reply = request(surface, 'metaharness_inspect', {'workflow': 'saved'})
    else:
        import g6.cli
        monkeypatch.setattr('g6.metaharness.surface.Surface', lambda: surface)
        g6.cli._main(['workflow', 'inspect', 'saved'])
        reply = json.loads(capsys.readouterr().out)
    bounded_refusal(reply)


class ErrorStrategy:
    name = 'error-text'

    def propose(self, view, runner):
        # Small declared strategy; a runtime failure is not declaration data.
        raise ValueError(MARKER * 90_000)


def test_oversized_strategy_exception_withheld(tmp_path):
    surface = surface_for(tmp_path)
    surface._config['arith']['strategy'] = ErrorStrategy()
    bounded_refusal(request(surface, 'metaharness_propose', {'workflow': 'arith'}))


@pytest.mark.parametrize('route', ['mcp', 'cli'])
def test_oversized_retained_evidence_withheld(tmp_path, monkeypatch, capsys, route):
    from g6.core.ledger import ChainLedger
    surface = surface_for(tmp_path)
    mh = surface.harness('arith')
    # A project-local evidence record can be a valid hash chain and still exceed the data cap.
    ChainLedger(mh.workspace / 'ledger.jsonl').append('evaluation', 'oversized-evidence',
                                                   {'evidence': MARKER * 90_000})
    if route == 'mcp':
        reply = request(surface, 'metaharness_inspect', {'workflow': 'arith'})
    else:
        import g6.cli
        monkeypatch.setattr('g6.metaharness.surface.Surface', lambda: surface)
        g6.cli._main(['workflow', 'inspect', 'arith'])
        reply = json.loads(capsys.readouterr().out)
    bounded_refusal(reply)


# LEAD NOTE 2026-12-09 (wimp-fu-b fu review 1, L1): a rejected low-level demotion revoking credit fails in the
# safe direction (credit removed, never granted falsely); ruled a 0.5.0 limit (release limits).
@pytest.mark.xfail(strict=True, reason="0.5.0 LIMIT L1: rejected low-level demotion revokes approval credit (release limits)")
def test_rejected_demotion_does_not_revoke_approval_credit(approved):
    from g6.core.ledger import LedgerError
    from g6.metaharness import level2
    mh = approved[0].harness('arith')
    assert level2.credit(mh)['careful']['approved'] == 1
    versions_before = mh.store.versions()
    with pytest.raises(LedgerError):
        # target_version=0 requires version 0's profile; supplying the active profile is invalid.
        mh.store.append_version('demote', mh.store.head()[1], at='2026-12-09',
                                accepted_by='monitor', target_version=0)
    assert mh.store.versions() == versions_before
    assert level2.credit(mh)['careful']['approved'] == 1, 'failed demotion permanently revoked an approved proposal'
