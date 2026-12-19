"""Relational controls for earlier approval-credit and catalogue claims."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core.ledger import ChainLedger
from g6.metaharness.surface import Surface
from tests._review_wimprover2.test_credit import approved
from test_edges import server_for, call


@pytest.mark.parametrize('edited_kind', ['candidate', 'proposal'])
def test_whole_approved_record_still_binds_credit(approved, monkeypatch, declared_mcp_grants, edited_kind):
    surface, workflow, careful, brief, _, _ = approved
    mh = surface.harness('arith')
    path = mh.workspace / 'ledger.jsonl'
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    path.unlink()
    changed = False
    chain = ChainLedger(path)
    for row in rows:
        if row['kind'] == edited_kind and row['body'].get('strategy') == 'careful':
            row['body']['unused_nested_metadata'] = {'attribution': ['brief', {'approved': True}]}
            changed = True
        chain.append(row['kind'], row['id'], row['body'])
    assert changed
    fresh = Surface({'arith': {'workflow': workflow, 'workspace': mh.workspace, 'clock': mh._clock,
                               'strategies': [careful, brief]}}, workflow_root=surface.workflow_root)
    result, _ = call(server_for(fresh, monkeypatch), 'metaharness_propose', {'workflow': 'arith'})
    assert not result.is_error
    counts = result.structured_content['strategy_choice']['credit']
    assert sum(item['approved'] for item in counts.values()) == 0


def test_demotion_revocation_survives_store_replay_over_mcp(approved, monkeypatch, declared_mcp_grants):
    from g6.metaharness import monitor
    surface = approved[0]
    mh = surface.harness('arith')
    saved = (mh.workspace / 'store.jsonl').read_bytes()
    for index in range(monitor.pairs_to_detect(1.0, mh.workflow.policy.demote_alpha) + 1):
        mh.ledger.append('run', f'new-review-audit-{index}', {
            'workflow_digest': mh.workflow.digest(), 'profile_digest': mh.store.versions()[1]['profile_digest'],
            'purpose': 'audit', 'completion_state': 'qualified-draft', 'head_version': 1, 'difference': 1.0})
    assert mh.monitor()['code'] == 'G6_E_META_DRIFT_DEMOTED'
    (mh.workspace / 'store.jsonl').write_bytes(saved)
    fresh = Surface(surface._config, workflow_root=surface.workflow_root)
    result, _ = call(server_for(fresh, monkeypatch), 'metaharness_propose', {'workflow': 'arith'})
    assert not result.is_error
    assert result.structured_content['strategy_choice']['credit']['careful']['approved'] == 0


def test_ungranted_extension_catalogue_keeps_schema_and_code(tmp_path, monkeypatch):
    import jsonschema
    from g6.core import registry
    marker = 'fu2reviewprivateextension'
    package = tmp_path / 'extensions' / marker
    package.mkdir(parents=True)
    (package / '__init__.py').write_text('"""Private extension grounding description."""\n', encoding='utf-8')
    monkeypatch.syspath_prepend(str(package.parent))
    monkeypatch.setattr(registry, '_REGISTRY', None)
    monkeypatch.setattr(registry.metadata, 'entry_points',
                        lambda **kwargs: [SimpleNamespace(name=marker, value=marker)])
    server = server_for(Surface(workflow_root=tmp_path / 'workflows'), monkeypatch)
    async def flow():
        async with Client(server, client_info=Implementation(name='codex', version='fu2r1')) as client:
            listed = {t.name: t for t in await client.list_tools()}
            for name, args in [('g6_components', {}), ('g6_find', {'query': 'grounding', 'limit': 1000})]:
                result = await client.call_tool(name, args, raise_on_error=False)
                assert not result.is_error
                jsonschema.validate(result.structured_content, listed[name].outputSchema)
                data = result.structured_content
                reply = data['result'] if listed[name].outputSchema.get('x-fastmcp-wrap-result') else data
                assert data['code'] == reply['code'] == 'G6_E_CLOUD_CONSENT_REQUIRED'
                assert marker not in str(data)
                assert 'Private extension grounding description.' not in str(data)
                assert 'result' in reply, (name, sorted(data), sorted(reply), reply.get('code'), reply.get('message'))
                assert 'grounding' in str(reply['result'])
    try:
        asyncio.run(flow())
    finally:
        registry._REGISTRY = None
