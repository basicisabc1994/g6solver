"""Additional credit-history acceptance checks through the registered MCP surface."""
import json
from pathlib import Path

import pytest

from g6.core.ledger import ChainLedger
from g6.metaharness.api import confirmations_path
from g6.metaharness.surface import Surface
from g6.invariants import check_envelope
from tests._review_wimprover2.test_credit import approved
from tests._review_wimprover2.test_malformed import request
from tests.metaharness import _rig as rig


def add_drift(mh):
    from g6.metaharness import monitor
    for index in range(monitor.pairs_to_detect(1.0, mh.workflow.policy.demote_alpha) + 1):
        mh.ledger.append('run', f'fub2-audit-{index}', {
            'workflow_digest': mh.workflow.digest(),
            'profile_digest': mh.store.versions()[1]['profile_digest'],
            'purpose': 'audit', 'completion_state': 'qualified-draft',
            'head_version': 1, 'difference': 1.0})


def fresh(approved):
    surface, wf, careful, brief, _, _ = approved
    return Surface({'arith': {'workflow': wf, 'workspace': surface.harness('arith').workspace,
                              'strategies': [careful, brief], 'clock': rig.Clock()}})


@pytest.mark.parametrize('damage', ['missing', 'partial-tail', 'empty', 'bad-utf8',
                                  'checkpoint-missing', 'checkpoint-invalid', 'checkpoint-io-error'])
def test_uncertain_history_neither_grants_credit_nor_demotes(approved, monkeypatch, damage):
    from g6.metaharness import level2
    mh = approved[0].harness('arith')
    assert level2.credit(mh)['careful']['approved'] == 1
    confirmation = confirmations_path(mh.workspace)
    path = confirmation.parent.parent / 'credit' / (confirmation.stem + '.jsonl')
    checkpoint = path.with_suffix('.head.json')
    assert path.exists()
    if damage == 'missing':
        path.unlink()
    elif damage == 'partial-tail':
        with path.open('ab') as output:
            output.write(b'{"seq":')
    elif damage == 'empty':
        path.write_bytes(b'')
    elif damage == 'bad-utf8':
        path.write_bytes(b'\xff')
    elif damage == 'checkpoint-missing':
        checkpoint.unlink()
    elif damage == 'checkpoint-invalid':
        checkpoint.write_text('null', encoding='utf-8')
    else:
        read = Path.read_text

        def unreadable(self, *args, **kwargs):
            if self == checkpoint:
                raise OSError('synthetic unavailable credit checkpoint')
            return read(self, *args, **kwargs)

        monkeypatch.setattr(Path, 'read_text', unreadable)
    add_drift(mh)
    before = mh.store.versions()
    refused = mh.monitor()
    assert check_envelope(refused) == []
    assert refused['code'] == 'G6_E_META_WORKFLOW_INVALID'
    assert mh.store.versions() == before
    reply = request(fresh(approved), 'metaharness_propose', {'workflow': 'arith'})
    assert check_envelope(reply) == []
    assert sum(row['approved'] for row in reply['strategy_choice']['credit'].values()) == 0
    if damage == 'missing':
        assert not path.exists()


def test_repeated_project_replay_cannot_restore_demotion_credit(approved):
    mh = approved[0].harness('arith')
    saved = (mh.workspace / 'store.jsonl').read_bytes()
    add_drift(mh)
    assert mh.monitor()['code'] == 'G6_E_META_DRIFT_DEMOTED'
    for _ in range(3):
        (mh.workspace / 'store.jsonl').write_bytes(saved)
        reply = request(fresh(approved), 'metaharness_propose', {'workflow': 'arith'})
        assert check_envelope(reply) == []
        assert reply['strategy_choice']['credit']['careful']['approved'] == 0


def test_summary_attribution_edit_cannot_transfer_approval(approved):
    mh = approved[0].harness('arith')
    path = mh.workspace / 'ledger.jsonl'
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    path.unlink()
    chain = ChainLedger(path)
    for row in rows:
        if row['kind'] == 'proposal' and row['body'].get('strategy') == 'careful':
            row['body']['strategy'] = 'brief'
        chain.append(row['kind'], row['id'], row['body'])
    reply = request(fresh(approved), 'metaharness_propose', {'workflow': 'arith'})
    assert check_envelope(reply) == []
    assert sum(row['approved'] for row in reply['strategy_choice']['credit'].values()) == 0
