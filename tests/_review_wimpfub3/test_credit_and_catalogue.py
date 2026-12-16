"""Fresh relational checks for the approved-proposal and catalogue boundaries."""
import asyncio
from dataclasses import replace
import json
import shutil
from types import SimpleNamespace

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core.ledger import ChainLedger
from g6.invariants import check_envelope
from g6.metaharness.surface import Surface
from tests._review_wimprover2.test_credit import approved  # fixture only
from tests._review_wimprover2.test_malformed import request
from test_adversarial import full_server, unwrap


@pytest.mark.parametrize('record', ['candidate', 'proposal'])
def test_extra_nested_summary_or_attribution_cannot_keep_approval(approved, record):
    surface, wf, careful, brief, _, _ = approved
    mh = surface.harness('arith')
    path = mh.workspace / 'ledger.jsonl'
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    path.unlink()
    chain = ChainLedger(path)
    for row in rows:
        if row['kind'] == record and row['body'].get('strategy') == 'careful':
            row['body']['new_attribution'] = {'summary': 'edited after consent', 'strategy': 'brief'}
        chain.append(row['kind'], row['id'], row['body'])
    fresh = Surface({'arith': {'workflow': wf, 'workspace': mh.workspace, 'strategies': [careful, brief]}})
    reply = request(fresh, 'metaharness_propose', {'workflow': 'arith'})
    assert check_envelope(reply) == []
    assert sum(item['approved'] for item in reply['strategy_choice']['credit'].values()) == 0


@pytest.mark.parametrize('scope', ['project', 'workflow'])
def test_approved_bytes_cannot_credit_another_scope(tmp_path, approved, scope):
    surface, wf, careful, brief, _, _ = approved
    mh = surface.harness('arith')
    workspace = mh.workspace
    if scope == 'project':
        workspace = tmp_path / 'foreign'
        shutil.copytree(mh.workspace, workspace)
    else:
        wf = replace(wf, name='other_workflow')
    fresh = Surface({'arith': {'workflow': wf, 'workspace': workspace, 'strategies': [careful, brief]}})
    # A new scope may be confirmed; old approval history must still earn nothing.
    fresh.harness('arith').confirm('Fixture person')
    reply = request(fresh, 'metaharness_propose', {'workflow': 'arith'})
    assert check_envelope(reply) == []
    assert sum(item['approved'] for item in reply['strategy_choice']['credit'].values()) == 0


@pytest.mark.parametrize('damage', ['missing', 'invalid-checkpoint'])
def test_demotion_with_uncertain_history_is_full_refusal(approved, damage):
    from g6.metaharness import credit_ledger, monitor
    surface = approved[0]
    mh = surface.harness('arith')
    history, checkpoint = credit_ledger.paths(mh.workspace)
    if damage == 'missing':
        history.unlink()
    else:
        checkpoint.write_text('null', encoding='utf-8')
    for index in range(monitor.pairs_to_detect(1.0, mh.workflow.policy.demote_alpha) + 1):
        mh.ledger.append('run', f'review3-audit-{index}', {
            'workflow_digest': mh.workflow.digest(), 'profile_digest': mh.store.versions()[1]['profile_digest'],
            'purpose': 'audit', 'completion_state': 'qualified-draft', 'head_version': 1, 'difference': 1.0})
    before = mh.store.versions()
    reply = mh.monitor()
    assert check_envelope(reply) == []
    assert reply['completion_state'] == 'blocked-escalated'
    assert reply['code'] == 'G6_E_META_WORKFLOW_INVALID'
    assert mh.store.versions() == before
    fresh = Surface(surface._config)
    result = request(fresh, 'metaharness_propose', {'workflow': 'arith'})
    assert sum(item['approved'] for item in result['strategy_choice']['credit'].values()) == 0


def test_demotion_store_replay_still_has_no_credit(approved):
    from g6.metaharness import monitor
    surface = approved[0]
    mh = surface.harness('arith')
    saved = (mh.workspace / 'store.jsonl').read_bytes()
    for index in range(monitor.pairs_to_detect(1.0, mh.workflow.policy.demote_alpha) + 1):
        mh.ledger.append('run', f'review3-replay-{index}', {
            'workflow_digest': mh.workflow.digest(), 'profile_digest': mh.store.versions()[1]['profile_digest'],
            'purpose': 'audit', 'completion_state': 'qualified-draft', 'head_version': 1, 'difference': 1.0})
    assert mh.monitor()['code'] == 'G6_E_META_DRIFT_DEMOTED'
    (mh.workspace / 'store.jsonl').write_bytes(saved)
    reply = request(Surface(surface._config), 'metaharness_propose', {'workflow': 'arith'})
    assert check_envelope(reply) == []
    assert reply['strategy_choice']['credit']['careful']['approved'] == 0


def test_non_catalogue_cannot_make_unknown_source_public_by_code(tmp_path, monkeypatch):
    from g6.core import cloud_consent as policy
    from g6.metaharness.api import _envelope
    from g6.mcp import improve
    marker = 'UNGRANTED_PRIVATE_REVIEW3'
    monkeypatch.setattr(improve, 'status', lambda *args, **kwargs: policy.bind_output(_envelope(
        'blocked-escalated', 'G6_E_META_WORKFLOW_INVALID', marker), (policy.UNKNOWN,)))
    server = full_server(tmp_path, monkeypatch)
    async def call():
        async with Client(server, client_info=Implementation(name='codex', version='review3')) as client:
            return await client.call_tool('g6_improve_status', {}, raise_on_error=False)
    result = asyncio.run(call())
    assert not result.is_error
    assert marker not in str(result)
    reply = unwrap(result)
    assert check_envelope(reply) == []
    assert reply['cloud_consent_code'] == 'G6_E_CLOUD_CONSENT_REQUIRED'


def test_extension_content_stays_hidden_on_all_catalogue_routes(tmp_path, monkeypatch):
    from g6.core import registry
    marker = 'review3privateextension'
    package = tmp_path / 'extensions' / marker
    package.mkdir(parents=True)
    (package / '__init__.py').write_text(f'"""{marker} grounding private catalogue text."""\n', encoding='utf-8')
    monkeypatch.syspath_prepend(str(package.parent))
    monkeypatch.setattr(registry, '_REGISTRY', None)
    monkeypatch.setattr(registry.metadata, 'entry_points', lambda **kwargs: [SimpleNamespace(name=marker, value=marker)])
    server = full_server(tmp_path, monkeypatch)
    async def call():
        async with Client(server, client_info=Implementation(name='codex', version='review3')) as client:
            for tool, arguments in [('g6_components', {}), ('g6_find', {'query': 'grounding', 'limit': 1000}),
                                    ('g6_describe', {'component': marker}), ('g6_help', {})]:
                result = await client.call_tool(tool, arguments, raise_on_error=False)
                assert not result.is_error, result.content
                # g6_describe may repeat the caller's own literal name; no extension text is permitted.
                assert marker + ' grounding private' not in str(result)
                if tool in ('g6_components', 'g6_find'):
                    assert marker not in str(result)
                    reply = unwrap(result)
                    assert check_envelope(reply) == []
                    assert reply['code'] == 'G6_E_CLOUD_CONSENT_REQUIRED'
                    assert reply['repair']['call']['tool'] == 'g6_cloud_grant'
    try:
        asyncio.run(call())
    finally:
        registry._REGISTRY = None
