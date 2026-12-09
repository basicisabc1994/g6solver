"""Credit must follow approved activation evidence, not just caller identity or mutable ledger claims."""
from dataclasses import replace
import json
from pathlib import Path
import shutil
import os
import pytest
from g6.metaharness import level2
from g6.metaharness.surface import Surface
from tests.metaharness import _rig as rig

class Fixed:
    def __init__(self, name, prompt):
        self.name, self.prompt = name, prompt
    def propose(self, view, runner):
        return [{'routing': {'answer': 'local'}, 'prompt': self.prompt}]

@pytest.fixture
def approved(tmp_path):
    wf, _ = rig.build(7)
    careful = Fixed('careful', 'CAREFUL: add the two numbers digit by digit.')
    brief = Fixed('brief', 'Be brief.')
    surface = Surface({'arith': {'workflow': wf, 'workspace': tmp_path / 'a', 'clock': rig.Clock(),
                                'strategies': [careful, brief]}})
    mh = surface.harness('arith')
    assert mh.confirm('Ada')['head_version'] == 0
    proposal = surface.propose('arith', session='review')['proposal_digests'][0]
    report = surface.evaluate('arith', proposal)
    decision = surface.decide('arith', report['report_digest'], proposal)
    assert surface.approve('arith', decision['decision_digest'], session='review', answer='Ada')['head_version'] == 1
    unapproved = mh.propose(brief)['proposals'][0].digest()
    return surface, wf, careful, brief, decision['decision_digest'], unapproved

def rewrite_store(mh, transform):
    """Synthetic project-local edit; preserve the chain hashes so domain/provenance checks must decide."""
    from g6.core.ledger import ChainLedger
    path = mh.workspace / 'store.jsonl'
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    path.unlink()
    chain = ChainLedger(path)
    for row in rows:
        body = row['body']
        if row['kind'] == 'version' and body['kind'] == 'activate':
            transform(body)
        chain.append(row['kind'], row['id'], body)

@pytest.mark.parametrize('field', ['project_id', 'workflow_digest'])
def test_activation_missing_scope_gets_no_approved_credit(approved, field):
    surface, wf, careful, brief, _, _ = approved
    mh = surface.harness('arith')
    rewrite_store(mh, lambda body: body.pop(field, None))
    fresh = Surface({'arith': {'workflow': wf, 'workspace': mh.workspace, 'strategies': [careful, brief]}})
    assert level2.credit(fresh.harness('arith'))['careful']['approved'] == 0

def test_unapproved_appended_activation_gets_no_credit(approved):
    surface, _, _, _, decision, _ = approved
    mh = surface.harness('arith')
    from g6.metaharness.api import confirmations_path
    fields = dict(project_id=confirmations_path(mh.workspace).stem, workflow_digest=mh.workflow.digest())
    # Baseline append_version has no scope fields. It can still express an unrecorded activation.
    import inspect
    if 'project_id' not in inspect.signature(mh.store.append_version).parameters:
        fields = {}
    proposal = mh._recorded('proposal', mh.ledger.rows('proposal')[-1]['_id'])[0]
    mh.ledger.append('decision', 'unapproved', {'workflow_digest': mh.workflow.digest(),
                                              'proposal_digest': proposal.digest()})
    mh.store.append_version('activate', proposal.candidate, at='2026-12-09', accepted_by='Ada',
                            decision_digest='unapproved', proposer='auto:brief', **fields)
    assert level2.credit(mh)['brief']['approved'] == 0

def test_workflow_and_foreign_project_get_no_approved_credit(tmp_path, approved):
    surface, wf, careful, brief, _, _ = approved
    mh = surface.harness('arith')
    assert level2.credit(mh)['careful']['approved'] == 1
    mh.workflow = replace(wf, name='different')
    assert level2.credit(mh)['careful']['approved'] == 0
    shutil.copytree(tmp_path / 'a', tmp_path / 'b')
    other = Surface({'arith': {'workflow': wf, 'workspace': tmp_path / 'b', 'strategies': [brief, careful]}})
    foreign = other.harness('arith')
    assert foreign.confirm('Bob')['head_version'] == 0
    assert level2.credit(foreign)['careful']['approved'] == 0

def test_edited_activation_cannot_transfer_credit_to_unapproved_proposal(approved):
    surface, wf, careful, brief, decision, unapproved = approved
    mh = surface.harness('arith')
    # An activation's local receipt binds (version, profile), but not decision_digest.
    # Add a synthetic decision naming the unapproved brief proposal, then edit only
    # the project's activation's decision reference. No host receipt is edited.
    mh.ledger.append('decision', 'synthetic-unapproved-decision', {
        'workflow_digest': wf.digest(), 'proposal_digest': unapproved,
        'candidate_digest': mh._recorded('proposal', unapproved)[0].candidate_digest,
        'verdict': 'recommend'})
    rewrite_store(mh, lambda body: body.update(decision_digest='synthetic-unapproved-decision'))
    fresh = Surface({'arith': {'workflow': wf, 'workspace': mh.workspace, 'strategies': [careful, brief]}})
    loaded = fresh.harness('arith')
    assert loaded.store.verify() == ()
    assert loaded._approved_here(1)
    counts = fresh.propose('arith', session='review2')['strategy_choice']['credit']
    assert counts['brief']['approved'] == 0, 'edited activation credited a proposal that Ada never activated'

def test_manual_rollback_credit_is_historical_observation(approved):
    surface, _, _, _, _, _ = approved
    mh = surface.harness('arith')
    assert mh.rollback(0, 'Ada')['head_version'] == 2
    # Record the current semantics without assuming owner intent about historical approvals.
    assert level2.credit(mh)['careful']['approved'] == 1

def test_forged_project_id_does_not_make_foreign_activation_approved_here(tmp_path, approved):
    surface, wf, careful, brief, _, _ = approved
    from g6.metaharness.api import confirmations_path
    from g6.metaharness.store import ProfileStore
    from types import SimpleNamespace
    source = surface.harness('arith')
    shutil.copytree(source.workspace, tmp_path / 'forged-copy')
    copied = SimpleNamespace(workspace=tmp_path / 'forged-copy')
    rewrite_store(copied, lambda body: body.update(project_id=confirmations_path(copied.workspace).stem,
                                                  workflow_digest=wf.digest()))
    other = Surface({'arith': {'workflow': wf, 'workspace': copied.workspace, 'strategies': [brief, careful]}})
    mh = other.harness('arith')
    assert mh.confirm('Bob')['head_version'] == 0
    assert level2.credit(mh)['careful']['approved'] == 0
