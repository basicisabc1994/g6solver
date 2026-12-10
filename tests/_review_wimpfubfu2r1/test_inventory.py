"""Real MCP client input checks derived from the production tool registry."""
import asyncio
from pathlib import Path

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.metaharness.surface import Surface
from test_edges import CAP, server_for, refusal


def pytest_generate_tests(metafunc):
    if 'tool_name' in metafunc.fixturenames:
        with pytest.MonkeyPatch.context() as patch:
            server = server_for(Surface(workflow_root=Path('unused-inventory-root')), patch)
            tools = asyncio.run(server.get_tools())
        metafunc.parametrize('tool_name', sorted(tools))


def example(spec):
    if 'default' in spec:
        return spec['default']
    if 'enum' in spec:
        return spec['enum'][0]
    if 'anyOf' in spec:
        return example(next(p for p in spec['anyOf'] if p.get('type') != 'null'))
    return {'string': 'unused', 'integer': 0, 'number': 0.0, 'boolean': False,
            'object': {}, 'array': []}.get(spec.get('type'))


def test_all_registered_arguments_size_before_validation(tmp_path, monkeypatch, tool_name):
    server = server_for(Surface(workflow_root=tmp_path / 'workflows'), monkeypatch)
    async def flow():
        async with Client(server, client_info=Implementation(name='codex', version='fu2r1')) as client:
            listed = next(t for t in await client.list_tools() if t.name == tool_name)
            properties = listed.inputSchema.get('properties', {})
            defaults = {name: example(spec) for name, spec in properties.items()}
            # Every field gets an over-cap value, even a schema's non-string
            # field. Also cover tools that declare no arguments.
            fields = list(properties) or ['undeclared']
            for field in fields:
                for shape in ('string', 'list', 'object'):
                    huge = 'Q' * (CAP + 1)
                    payload = {'string': huge, 'list': [huge], 'object': {'nested': [huge]}}[shape]
                    result = await client.call_tool(tool_name, {**defaults, field: payload}, raise_on_error=False)
                    reply = refusal(result, listed.outputSchema)
                    assert reply['measured_bytes'] > reply['cap_bytes'] == CAP, (tool_name, field, shape)
            if properties:
                field = next(iter(properties))
                for wrong in (None, 42, False):
                    arguments = {**defaults, field: wrong, 'padding': 'Q' * (CAP + 1)}
                    reply = refusal(await client.call_tool(tool_name, arguments, raise_on_error=False), listed.outputSchema)
                    assert reply['measured_bytes'] > reply['cap_bytes'] == CAP
    asyncio.run(flow())


def test_under_cap_wrong_type_keeps_framework_validation(tmp_path, monkeypatch, tool_name):
    server = server_for(Surface(workflow_root=tmp_path / 'workflows'), monkeypatch)
    async def flow():
        async with Client(server, client_info=Implementation(name='codex', version='fu2r1')) as client:
            listed = next(t for t in await client.list_tools() if t.name == tool_name)
            properties = listed.inputSchema.get('properties', {})
            defaults = {name: example(spec) for name, spec in properties.items()}
            checked = 0
            for field, spec in properties.items():
                possibilities = spec.get('anyOf', [spec])
                types = {s.get('type') for s in possibilities}
                if 'object' not in types and types & {'string', 'number', 'integer', 'boolean', 'array'}:
                    wrong = {'wrong-type': []}
                elif 'number' not in types and 'integer' not in types and types & {'object', 'array'}:
                    wrong = 42
                else:
                    continue
                result = await client.call_tool(tool_name, {**defaults, field: wrong}, raise_on_error=False)
                assert result.is_error, (tool_name, field, 'framework accepted wrong type')
                text = str(result.content).lower()
                assert 'validation' in text or 'invalid tool call' in text, (tool_name, field, result.content)
                checked += 1
            if not checked:
                pytest.skip('tool has no typed caller arguments')
    asyncio.run(flow())
