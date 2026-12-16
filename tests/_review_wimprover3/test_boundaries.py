"""Extra MCP cap checks and approval-credit integrity checks; no host model calls."""
from dataclasses import replace
import json
import pytest
from g6.invariants import check_envelope
from g6.metaharness import level2
from g6.metaharness.surface import Surface
from tests.metaharness import _rig as rig
from tests._review_wimprover2.test_malformed import request, OPS
from tests._review_wimprover2.test_credit import approved, rewrite_store


@pytest.mark.parametrize('tool,extra', OPS, ids=[op[0] for op in OPS])
def test_float_data_over_one_mib_is_withheld_through_mcp(tmp_path, tool, extra):
    wf, _ = rig.build(7)
    value = [1.2345678901234567e+100] * 50_000
    assert len(json.dumps(value).encode('utf-8')) > 1_048_576
    first = replace(wf.suite.held_out[0], expected=value)
    wf = replace(wf, suite=replace(wf.suite, held_out=(first, *wf.suite.held_out[1:])))
    surface = Surface({'arith': {'workflow': wf, 'workspace': tmp_path / 'ws'}})
    reply = request(surface, tool, {'workflow': 'arith', **extra})
    assert {'completion_state', 'warning_card', 'evidence', 'request_id', 'run_id'} <= reply.keys()
    assert check_envelope(reply) == []
    assert reply['completion_state'] == 'blocked-escalated', reply
    assert reply['warning_card']['code'] == 'G6_E_META_WORKFLOW_INVALID', reply


def test_strategy_attribution_cannot_be_rewritten_after_approval(approved):
    from g6.core.ledger import ChainLedger
    surface, wf, careful, brief, _, _ = approved
    mh = surface.harness('arith')
    assert level2.credit(mh)['careful']['approved'] == 1
    path = mh.workspace / 'ledger.jsonl'
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    path.unlink()
    chain = ChainLedger(path)
    edited = []
    for row in rows:
        body = row['body']
        if row['kind'] == 'proposal' and body.get('strategy') == 'careful':
            body['strategy'] = 'brief'
            edited.append(True)
        chain.append(row['kind'], row['id'], body)
    assert edited
    fresh = Surface({'arith': {'workflow': wf, 'workspace': mh.workspace, 'strategies': [careful, brief]}})
    reply = fresh.propose('arith', session='review3')
    assert check_envelope(reply) == []
    credit = reply['strategy_choice']['credit']
    assert credit['brief']['approved'] == 0, 'rewritten proposal summary transfers an immutable activation credit'


@pytest.mark.parametrize('field', ['accepted_by', 'at', 'proposer', 'ledger_head'])
def test_edit_any_approved_activation_field_earns_no_credit(approved, field):
    surface, wf, careful, brief, _, _ = approved
    mh = surface.harness('arith')
    rewrite_store(mh, lambda body: body.update({field: 'changed after approval'}))
    fresh = Surface({'arith': {'workflow': wf, 'workspace': mh.workspace, 'strategies': [careful, brief]}})
    assert level2.credit(fresh.harness('arith'))['careful']['approved'] == 0


def test_replayed_identical_activation_without_host_anchor_gets_no_credit(approved):
    from g6.core.ledger import ChainLedger
    surface, wf, careful, brief, _, _ = approved
    mh = surface.harness('arith')
    path = mh.workspace / 'store.jsonl'
    active = dict(mh.store.versions()[1])
    # Demotion removes the original activation's credit. A later project-local
    # replay of its fields must not resurrect that credit without a new approval.
    initial = mh.store.profile(mh.store.versions()[0]['profile_digest'])
    mh.store.append_version('demote', initial, at='2026-12-09', target_version=0)
    chain = ChainLedger(path)
    active['version'] = 3
    chain.append('version', '3', active)
    fresh = Surface({'arith': {'workflow': wf, 'workspace': mh.workspace, 'strategies': [careful, brief]}})
    loaded = fresh.harness('arith')
    assert len(loaded.store.versions()) == 4
    assert loaded.store.verify() == ()
    assert level2.credit(loaded)['careful']['approved'] == 0
