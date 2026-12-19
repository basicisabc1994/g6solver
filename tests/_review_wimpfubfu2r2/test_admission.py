"""Inventory-wide caller-size and malformed-argument preservation probes."""
import asyncio
from pathlib import Path

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core import ledger
from g6.metaharness.surface import Surface
from test_middleware import CAP, call, refusal, server_for
from tests._review_wimpfubfu2r1.test_inventory import example


def pytest_generate_tests(metafunc):
    if 'tool_name' in metafunc.fixturenames:
        from g6.mcp import build_server, families
        # Only the known FastMCP 3 listing compatibility adapter is substituted.
        import importlib.metadata
        with pytest.MonkeyPatch.context() as patch:
            if importlib.metadata.version('fastmcp').startswith('3.'):
                patch.setattr(families, 'install', lambda server, registered: None)
            server = build_server(Surface(workflow_root=Path('unused-inventory-root')))
            names = sorted(asyncio.run(server.get_tools()))
        assert 'metaharness_job' in names
        metafunc.parametrize('tool_name', names)


def test_nested_wrong_types_keep_framework_answer(tmp_path, tool_name):
    server = server_for(tmp_path)
    async def flow():
        async with Client(server, client_info=Implementation(name='codex', version='review2')) as client:
            tool = next(t for t in await client.list_tools() if t.name == tool_name)
            props = tool.inputSchema.get('properties', {})
            args = {key: example(spec) for key, spec in props.items()}
            checked = []
            for key, spec in props.items():
                types = {part.get('type') for part in spec.get('anyOf', [spec])}
                if not types & {'string', 'number', 'integer', 'boolean', 'array', 'object'}:
                    continue
                wrongs = []
                if 'object' not in types:
                    wrongs.append({'nested': [{'nested': [[[]]]}]})
                if 'array' not in types:
                    wrongs.append([{'nested': [[], {}]}])
                for wrong in wrongs:
                    body = {**args, key: wrong}
                    assert len(ledger.canonical(body).encode()) < CAP
                    result = await asyncio.wait_for(client.call_tool(tool_name, body, raise_on_error=False), 4)
                    assert result.is_error, (tool_name, key, 'malformed input became a successful envelope')
                    assert result.structured_content is None
                    assert 'Invalid tool call' in str(result.content), (tool_name, key, result.content)
                    checked.append(key)
            if not checked:
                pytest.skip('no typed field with an excluded object or array type')
    asyncio.run(flow())


def test_over_cap_wrong_types_before_validation(tmp_path, tool_name):
    server = server_for(tmp_path)
    async def flow():
        async with Client(server, client_info=Implementation(name='codex', version='review2')) as client:
            tool = next(t for t in await client.list_tools() if t.name == tool_name)
            props = tool.inputSchema.get('properties', {})
            args = {key: example(spec) for key, spec in props.items()}
            for key in list(props) or ['undeclared']:
                for wrong in ({'nested': [['Q' * CAP]]}, ['Q' * CAP]):
                    body = {**args, key: wrong}
                    size = len(ledger.canonical(body).encode())
                    assert size > CAP
                    result = await asyncio.wait_for(client.call_tool(tool_name, body, raise_on_error=False), 4)
                    reply = refusal(result, tool.outputSchema)
                    assert reply['measured_bytes'] == size and reply['cap_bytes'] == CAP
    asyncio.run(flow())


@pytest.mark.parametrize('delta', [-1, 0, 1])
@pytest.mark.parametrize('explicit', [False, True])
def test_cap_edges_with_framework_defaults(tmp_path, monkeypatch, declared_mcp_grants, delta, explicit):
    from g6.core import discovery
    reached = []
    monkeypatch.setattr(discovery, 'find', lambda query, limit, **kw: reached.append(limit) or [])
    args = {'query': '', **({'limit': 5} if explicit else {})}
    args['query'] = 'Q' * (CAP + delta - len(ledger.canonical(args).encode()))
    result, schema = call(server_for(tmp_path), 'g6_find', args)
    if delta > 0:
        reply = refusal(result, schema)
        assert reply['measured_bytes'] == CAP + delta
        assert not reached
    else:
        assert reached == [5], 'caller at/below cap refused after framework expanded defaults'


@pytest.mark.parametrize('delta', [-1, 0, 1])
@pytest.mark.parametrize('name,field', [('g6_find', 'query'), ('metaharness_job', 'job_id')])
def test_wrong_type_at_cap_edge(tmp_path, delta, name, field):
    args = {field: {'nested': ['']}}
    args[field]['nested'][0] = 'Q' * (CAP + delta - len(ledger.canonical(args).encode()))
    result, schema = call(server_for(tmp_path), name, args)
    if delta > 0:
        assert refusal(result, schema)['measured_bytes'] == CAP + delta
    else:
        assert result.is_error, 'under-cap malformed argument bypassed framework validation'
        assert result.structured_content is None


@pytest.mark.parametrize('delta', [-1, 0, 1])
def test_extra_fields_still_obey_ingress_first(tmp_path, delta):
    args = {'query': 'synthetic', 'query_alias': ''}
    args['query_alias'] = 'Q' * (CAP + delta - len(ledger.canonical(args).encode()))
    result, schema = call(server_for(tmp_path), 'g6_find', args)
    if delta > 0:
        assert refusal(result, schema)['measured_bytes'] == CAP + delta
    else:
        assert result.is_error
        assert result.structured_content['code'] == 'G6_E_INPUT_VALIDATION'


# LEAD NOTE: 12-18 open findings as limits; retain the module's R7 runner guard.
@pytest.mark.xfail(strict=True, reason='0.5.0 known limit limit-wfb-alias-defaults-remeasured')
def test_registered_name_alias_uses_caller_measure(tmp_path, monkeypatch, declared_mcp_grants):
    from g6.metaharness import surface
    measurements = []
    boundary = surface.wire_boundary
    def observe(value):
        if isinstance(value, dict) and 'query' in value:
            measurements.append(len(ledger.canonical(value).encode()))
        return boundary(value)
    monkeypatch.setattr(surface, 'wire_boundary', observe)
    server = server_for(tmp_path)
    reached = []
    @server.tool(name='review_alias')
    def original_name(query: str, limit: int = 5) -> dict:
        reached.append(True)
        return {'ok': True}
    explicit = {'query': '', 'limit': 5}
    explicit['query'] = 'Q' * (CAP - len(ledger.canonical(explicit).encode()))
    call(server, 'review_alias', explicit)
    assert reached, 'explicit-default alias control did not reach the registered handler'
    reached.clear()
    measurements.clear()
    args = {'query': ''}
    args['query'] = 'Q' * (CAP - len(ledger.canonical(args).encode()))
    call(server, 'review_alias', args)
    assert reached, f'published name alias remeasured framework defaults: caller={CAP}, measures={measurements}'
