"""Review 3: R2-L1 registration aliases and the non-string job id observer skip, over real MCP calls."""
import asyncio
import functools

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core import ledger
from g6.metaharness.surface import Surface

CAP = 1_048_576


def server_for(tmp_path):
    from g6.mcp import build_server
    return build_server(Surface(workflow_root=tmp_path / 'workflows'))


def call(server, name, arguments):
    async def flow():
        async with Client(server, client_info=Implementation(name='codex', version='review3')) as client:
            return await asyncio.wait_for(client.call_tool(name, arguments, raise_on_error=False), 8)
    return asyncio.run(flow())


def at(size):
    arguments = {'query': ''}
    arguments['query'] = 'Q' * (size - len(ledger.canonical(arguments).encode('utf-8')))
    assert len(ledger.canonical(arguments).encode('utf-8')) == size
    return arguments


class Holder:
    def __init__(self, reached):
        self.reached = reached

    def method_handler(self, query: str, limit: int = 5) -> dict:
        """Bound-method alias."""
        self.reached.append(limit)
        return {'ok': True}


def plain_decorator(fn):
    def wrapper(query: str, limit: int = 5) -> dict:
        return fn(query, limit)
    wrapper.__doc__ = 'Decorated without functools.wraps.'
    return wrapper


def wrapping_decorator(fn):
    @functools.wraps(fn)
    def wrapper(query: str, limit: int = 5) -> dict:
        return fn(query, limit)
    return wrapper


def register(server, form, reached):
    def original_handler(query: str, limit: int = 5) -> dict:
        """Plain alias."""
        reached.append(limit)
        return {'ok': True}
    if form == 'plain':
        server.tool(name='review3_alias')(original_handler)
    elif form == 'two-aliases':
        server.tool(name='review3_other')(original_handler)
        server.tool(name='review3_alias')(original_handler)
    elif form == 'bound-method':
        server.tool(name='review3_alias')(Holder(reached).method_handler)
    elif form == 'decorator-no-wraps':
        server.tool(name='review3_alias')(plain_decorator(original_handler))
    elif form == 'decorator-wraps':
        server.tool(name='review3_alias')(wrapping_decorator(original_handler))
    elif form == 'shared-name':
        # A second, different function with the same __name__ under another alias.
        def other(query: str) -> dict:
            """Same-named other handler."""
            return {'ok': 'other'}
        other.__name__ = 'original_handler'
        server.tool(name='review3_other')(other)
        server.tool(name='review3_alias')(original_handler)
    return 'review3_alias'


FORMS = ['plain', 'two-aliases', 'bound-method', 'decorator-no-wraps', 'decorator-wraps', 'shared-name']


@pytest.mark.parametrize('delta', [-1, 0, 1], ids=['under', 'at', 'over'])
@pytest.mark.parametrize('form', FORMS)
def test_alias_measures_caller_arguments_at_canonical_name(tmp_path, monkeypatch, declared_mcp_grants, form, delta):
    from g6.metaharness import surface
    sizes, reached = [], []
    boundary = surface.wire_boundary
    def measure(value):
        if isinstance(value, dict) and 'query' in value:
            sizes.append(len(ledger.canonical(value).encode('utf-8')))
        return boundary(value)
    monkeypatch.setattr(surface, 'wire_boundary', measure)
    server = server_for(tmp_path)
    name = register(server, form, reached)
    result = call(server, name, at(CAP + delta))
    assert sizes and set(sizes) == {CAP + delta}, f'measured {sorted(set(sizes))}, caller {CAP + delta}'
    if delta <= 0:
        assert reached == [5], f'handler not reached once with default: {reached}; {str(result.content)[:160]}'
    else:
        assert reached == []
        data = result.structured_content
        reply = data.get('result', data) if 'completion_state' not in data else data
        assert reply['code'] == 'G6_E_META_WORKFLOW_INVALID'
        assert reply['measured_bytes'] == CAP + 1


@pytest.mark.parametrize('job_id', [1, 1.5, True, None, [], {}, ['x'], {'job': ['x']}, [[[]]]],
                         ids=['int', 'float', 'bool', 'null', 'empty-list', 'empty-dict', 'list', 'dict', 'nested'])
def test_non_string_job_id_keeps_framework_validation(tmp_path, job_id):
    result = call(server_for(tmp_path), 'metaharness_job', {'job_id': job_id})
    assert result.is_error, str(result.structured_content)[:200]
    assert result.structured_content is None
    assert 'Invalid tool call' in str(result.content)


def test_string_job_id_control_still_reaches_the_tool(tmp_path):
    result = call(server_for(tmp_path), 'metaharness_job', {'job_id': 'unknown-review3-job'})
    assert not result.is_error, str(result.content)[:200]
    assert isinstance(result.structured_content, dict)
