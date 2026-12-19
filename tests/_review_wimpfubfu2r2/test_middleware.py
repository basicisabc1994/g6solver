"""Real MCP calls with failures injected at individual production boundaries."""
import asyncio
from contextlib import contextmanager

import jsonschema
import pytest
from fastmcp import Client
from fastmcp.server.middleware import Middleware
from mcp.types import Implementation

from g6.core import ledger
from g6.invariants import check_envelope
from g6.metaharness.surface import Surface

CAP = 1_048_576


def server_for(tmp_path):
    from g6.mcp import build_server
    return build_server(Surface(workflow_root=tmp_path / 'workflows'))


def call(server, name='g6_help', arguments=None, **options):
    async def flow():
        async with Client(server, client_info=Implementation(name='codex', version='review2'), **options) as client:
            listed = next(t for t in await client.list_tools() if t.name == name)
            result = await asyncio.wait_for(client.call_tool(name, arguments or {}, raise_on_error=False), 4)
            return result, listed.outputSchema
    return asyncio.run(flow())


def refusal(result, schema):
    assert not result.is_error, 'middleware escaped as raw framework error: ' + str(result.content)[:180]
    data = result.structured_content
    assert isinstance(data, dict), 'middleware reply has no structured envelope'
    if schema:
        jsonschema.validate(data, schema)
    reply = data['result'] if 'completion_state' not in data and isinstance(data.get('result'), dict) else data
    assert check_envelope(reply) == []
    assert {'completion_state', 'warning_card', 'evidence', 'request_id', 'run_id'} <= reply.keys()
    assert reply['request_id'] and reply['run_id']
    assert reply['completion_state'] == 'blocked-escalated'
    assert reply['code'] == reply['warning_card']['code'] == 'G6_E_META_WORKFLOW_INVALID'
    assert len(ledger.canonical(data).encode('utf-8')) <= CAP
    assert 'PRIVATE_FAILURE_DETAIL' not in ledger.canonical(data)
    return reply


def failure():
    error = RuntimeError('PRIVATE_FAILURE_DETAIL' * 60_000)
    deep = 'private'
    for _ in range(1500):
        deep = [deep]
    error.data = deep
    return error


@pytest.mark.parametrize('kind', ['sync', 'async', 'timeout', 'malformed-return'])
def test_real_roots_callback_errors_are_measured(tmp_path, monkeypatch, kind):
    reached, measured = [], []
    from g6.metaharness import surface
    original = surface.wire_boundary
    def measure(value):
        if isinstance(value, dict) and value.get('completion_state') == 'blocked-escalated':
            measured.append(True)
        return original(value)
    monkeypatch.setattr(surface, 'wire_boundary', measure)
    def sync(*args):
        reached.append(True)
        raise failure()
    async def async_roots(*args):
        reached.append(True)
        if kind == 'timeout':
            raise TimeoutError('PRIVATE_FAILURE_DETAIL')
        if kind == 'malformed-return':
            return [{'uri': {'bad': []}}]
        raise failure()
    refusal(*call(server_for(tmp_path), roots=sync if kind == 'sync' else async_roots))
    assert reached and measured


@pytest.mark.parametrize('phase', ['clock', 'frame'])
def test_production_observer_failure_is_measured(tmp_path, monkeypatch, phase):
    from g6.mcp import workflow
    reached = []
    def failed(*args, **kwargs):
        reached.append(True)
        raise failure()
    if phase == 'clock':
        monkeypatch.setattr(workflow, 'now', failed)
        name, args = 'g6_help', {}
    else:
        @contextmanager
        def failed_frame(*args, **kwargs):
            failed()
            yield
        monkeypatch.setattr(workflow, '_frame_entry', failed_frame)
        name, args = 'g6_review_patch', {'repo': 'synthetic-repository', 'task': 'synthetic-task'}
    result, schema = call(server_for(tmp_path), name, args)
    assert reached, 'production observer failure was not exercised'
    refusal(result, schema)


@pytest.mark.parametrize('location', ['before-consent', 'after-consent'])
@pytest.mark.parametrize('kind', ['sync', 'async'])
def test_other_middleware_failure_is_measured(tmp_path, location, kind):
    server = server_for(tmp_path)
    reached = []
    def sync(*args):
        reached.append(True)
        raise failure()
    class Failing(Middleware):
        async def on_call_tool(self, context, call_next):
            if kind == 'sync':
                return sync()
            reached.append(True)
            await asyncio.sleep(0)
            raise failure()
    consent_index = next(i for i, m in enumerate(server.middleware) if type(m).__name__ == 'ConsentEgress')
    index = consent_index if location == 'before-consent' else consent_index + 1
    assert type(server.middleware[0]).__name__ == 'OutputSchema'
    server.middleware.insert(index, Failing())
    result, schema = call(server)
    assert reached
    refusal(result, schema)


def test_transport_install_failure_is_measured(tmp_path, monkeypatch):
    from g6.mcp import consent_transport
    reached = []
    original = consent_transport.install
    def failed(session):
        reached.append(True)
        # Instrument a real boundary dependency, without replacing transport,
        # schema registration, serialization or framework error handling.
        if len(reached) == 1:
            raise failure()
        return original(session)
    monkeypatch.setattr(consent_transport, 'install', failed)
    result, schema = call(server_for(tmp_path))
    assert reached
    size = sum(len(item.text.encode('utf-8')) for item in result.content if hasattr(item, 'text'))
    assert size <= CAP, f'transport setup echoed {size} diagnostic bytes before the wire measure'
    refusal(result, schema)


def test_only_consent_can_tag_a_middleware_failure(tmp_path):
    from g6.mcp import cloud_consent
    tag = getattr(cloud_consent, 'MiddlewareFailure', RuntimeError)
    server = server_for(tmp_path)
    class ForeignValidation(Middleware):
        async def on_call_tool(self, context, call_next):
            # A downstream component happens to raise the exported class.
            # It is not a failure of ConsentEgress.
            raise tag('PRIVATE_FAILURE_DETAIL')
    consent_index = next(i for i, m in enumerate(server.middleware) if type(m).__name__ == 'ConsentEgress')
    server.middleware.insert(consent_index + 1, ForeignValidation())
    result, _ = call(server, 'g6_find', {'query': {'wrong': [[]]}})
    assert result.is_error, 'a foreign tagged exception pre-empted framework validation'


def test_temporarily_hanging_roots_recovers_to_measured_error(tmp_path):
    async def flow():
        entered, release = asyncio.Event(), asyncio.Event()
        async def roots(*args):
            entered.set()
            await release.wait()
            raise TimeoutError('PRIVATE_FAILURE_DETAIL')
        async with Client(server_for(tmp_path), roots=roots,
                          client_info=Implementation(name='codex', version='review2')) as client:
            listed = next(t for t in await client.list_tools() if t.name == 'g6_help')
            pending = asyncio.create_task(client.call_tool('g6_help', {}, raise_on_error=False))
            await asyncio.wait_for(entered.wait(), 2)
            await asyncio.sleep(0.1)
            assert not pending.done(), 'hang control did not reach the callback wait'
            release.set()
            result = await asyncio.wait_for(pending, 2)
            refusal(result, listed.outputSchema)
    asyncio.run(flow())


@pytest.mark.parametrize('kind', ['validation', 'exception-group', 'deep-attached-data'])
def test_consent_internal_failures_keep_the_tag(tmp_path, monkeypatch, kind):
    from g6.mcp import cloud_consent
    reached = []
    async def failed(*args):
        reached.append(True)
        if kind == 'validation':
            from pydantic import TypeAdapter
            TypeAdapter(int).validate_python({'wrong': []})
        if kind == 'exception-group':
            raise ExceptionGroup('PRIVATE_FAILURE_DETAIL', [failure()])
        raise failure()
    monkeypatch.setattr(cloud_consent, 'client_roots', failed)
    result, schema = call(server_for(tmp_path))
    assert reached
    refusal(result, schema)
