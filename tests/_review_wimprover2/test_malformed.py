"""Real in-memory MCP requests; production registration, middleware and handlers, no model/provider."""
import asyncio
from dataclasses import replace
import os
import sys
from pathlib import Path
from types import SimpleNamespace
import pytest
from fastmcp import Client, Context, FastMCP
from mcp.types import Implementation
from g6.invariants import check_envelope
from g6.metaharness.surface import Surface
from tests.metaharness import _rig as rig

def server_for(surface):
    from g6.mcp import _metaharness_tools, cloud_consent
    # The installed FastMCP 3 lacks families.install's FastMCP-2 get_tools.
    # Register the real handler set directly, keeping real consent middleware.
    server = FastMCP('review2-offline')
    cloud_consent.install(server)
    _metaharness_tools(server, surface, Context)
    return server

def request(surface, tool, arguments):
    from g6.mcp.cloud_consent import request_grant
    class Dialog:
        async def elicit_form(self, **kwargs):
            return SimpleNamespace(action='accept', content={'value': 'Review fixture person'})
    async def flow():
        for source in ('workflows', 'component_data', 'model_inputs', 'jobs'):
            grant = await request_grant(SimpleNamespace(session=Dialog(), request_id='review-fixture'), source, 'openai:codex')
            assert grant['status'] == 'granted'
        async with Client(server_for(surface), client_info=Implementation(name='codex', version='review2')) as client:
            reply = await client.call_tool(tool, arguments, raise_on_error=False)
            assert not reply.is_error, f'MCP tool error instead of invalid-workflow envelope: {reply.content}'
            data = reply.data if isinstance(reply.data, dict) else reply.structured_content
            if tool in ('metaharness_run', 'metaharness_evaluate_start'):
                assert data['completion_state'] != 'verified'
                job = data['job_id']
                for _ in range(200):
                    polled = await client.call_tool('metaharness_job', {'job_id': job, 'detail': 'full'})
                    data = polled.data if isinstance(polled.data, dict) else polled.structured_content
                    assert data.get('completion_state') != 'verified'
                    if data['status'] in ('completed', 'failed'):
                        return data.get('result', data)
                    await asyncio.sleep(.01)
                pytest.fail('job did not finish within bounded poll')
            return data
    return asyncio.run(flow())

def invalid(reply):
    assert reply['completion_state'] == 'blocked-escalated', reply
    assert reply['warning_card']['code'] == 'G6_E_META_WORKFLOW_INVALID', reply
    assert {'completion_state', 'warning_card', 'evidence', 'request_id', 'run_id'} <= reply.keys()
    assert check_envelope(reply) == []

OPS = [
    ('metaharness_inspect', {}), ('metaharness_propose', {}), ('metaharness_diagnose', {}),
    ('metaharness_confirm', {'workflow_digest': 'unused'}),
    ('metaharness_propose_code', {'files_json': '{}', 'hypothesis': 'synthetic'}),
    ('metaharness_evaluate', {'proposal_digest': 'unused'}),
    ('metaharness_decide', {'report_digest': 'unused', 'proposal_digest': 'unused'}),
    ('metaharness_approve', {'decision_digest': 'unused'}), ('metaharness_rollback', {'version': 0}),
    ('metaharness_run', {'task_input': 'synthetic'}),
    ('metaharness_evaluate_start', {'proposal_digest': 'unused'}),
]

@pytest.mark.parametrize('tool,extra', OPS, ids=[op[0] for op in OPS])
@pytest.mark.parametrize('entry', [None, {'workflow': None}, {}, {'workflow': 'invalid'}], ids=['null', 'null-field', 'missing', 'wrong-type'])
def test_malformed_workflow_entry_every_mcp_op(tmp_path, tool, extra, entry):
    surface = Surface({'arith': entry}, workflow_root=tmp_path / 'workflows')
    invalid(request(surface, tool, {'workflow': 'arith', **extra}))

@pytest.mark.parametrize('strategies', [[None], ['invalid'], {'careful': {}}, 42, [None] * 10000,
                                       [[{'name': 'careful'}]]],
                         ids=['null-arm', 'string-arm', 'mapping', 'integer', 'huge-sequence', 'nested'])
def test_malformed_strategies_mcp_envelope(tmp_path, strategies):
    wf, _ = rig.build(7)
    surface = Surface({'arith': {'workflow': wf, 'workspace': tmp_path / 'ws', 'strategies': strategies}})
    invalid(request(surface, 'metaharness_propose', {'workflow': 'arith'}))

@pytest.mark.parametrize('tool,extra', OPS, ids=[op[0] for op in OPS])
def test_deep_workflow_data_mcp_envelope(tmp_path, tool, extra):
    wf, _ = rig.build(7)
    nested = 'leaf'
    # CPython 3.12's JSON encoder has a C-recursion limit independent of
    # sys.getrecursionlimit(); this deliberately exceeds both ordinary limits.
    for _ in range(max(4096, sys.getrecursionlimit() + 100)):
        nested = [nested]
    first = replace(wf.suite.held_out[0], expected=nested)
    wf = replace(wf, suite=replace(wf.suite, held_out=(first, *wf.suite.held_out[1:])))
    surface = Surface({'arith': {'workflow': wf, 'workspace': tmp_path / 'ws'}})
    invalid(request(surface, tool, {'workflow': 'arith', **extra}))

@pytest.mark.parametrize('workflows', ['None', '42', '[None]'])
def test_malformed_workflow_collection_mcp_envelope(tmp_path, monkeypatch, workflows):
    config = tmp_path / 'declared.py'
    config.write_text('WORKFLOWS = ' + workflows + '\n', encoding='utf-8')
    monkeypatch.setenv('G6_METAHARNESS', str(config))
    invalid(request(Surface(workflow_root=tmp_path / 'workflows'), 'metaharness_inspect', {'workflow': 'arith'}))

@pytest.mark.parametrize('oracle', [None, 'not-callable', 42])
def test_noncallable_workflow_oracle_mcp_envelope(tmp_path, oracle):
    wf, _ = rig.build(7)
    surface = Surface({'arith': {'workflow': replace(wf, oracle=oracle), 'workspace': tmp_path / 'ws'}})
    invalid(request(surface, 'metaharness_inspect', {'workflow': 'arith'}))

def test_oversized_integer_workflow_data_keeps_invalid_envelope(tmp_path):
    wf, _ = rig.build(7)
    first = replace(wf.suite.held_out[0], expected=10 ** 5000)
    wf = replace(wf, suite=replace(wf.suite, held_out=(first, *wf.suite.held_out[1:])))
    surface = Surface({'arith': {'workflow': wf, 'workspace': tmp_path / 'ws'}})
    invalid(request(surface, 'metaharness_inspect', {'workflow': 'arith'}))
