"""Review 3: real MCP calls, faults injected at single production boundaries.

R2-F2a: a valid request hitting an untagged middleware failure gets the measured,
schema-shaped G6 envelope with its own code, never the framework's "Invalid tool call".
R2-F2b: transport setup failures are capped and masked before any echo.
"""
import asyncio
from contextlib import contextmanager

import jsonschema
import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware
from mcp.types import Implementation

from g6.core import ledger
from g6.invariants import check_envelope
from g6.metaharness.surface import Surface

CAP = 1_048_576
MARKER = 'PRIVATE_R3_DETAIL'


def server_for(tmp_path):
    from g6.mcp import build_server
    return build_server(Surface(workflow_root=tmp_path / 'workflows'))


def call(server, name='g6_help', arguments=None, **options):
    async def flow():
        async with Client(server, client_info=Implementation(name='codex', version='review3'), **options) as client:
            listed = next(t for t in await client.list_tools() if t.name == name)
            result = await asyncio.wait_for(client.call_tool(name, arguments or {}, raise_on_error=False), 8)
            return result, listed.outputSchema
    return asyncio.run(flow())


def refusal(result, schema):
    text = ''.join(getattr(item, 'text', '') for item in result.content)
    assert not result.is_error, 'valid request got a raw framework error: ' + text[:160]
    assert 'Invalid tool call' not in text
    data = result.structured_content
    assert isinstance(data, dict), 'no structured envelope'
    if schema:
        jsonschema.validate(data, schema)
    reply = data['result'] if 'completion_state' not in data and isinstance(data.get('result'), dict) else data
    assert check_envelope(reply) == []
    assert {'completion_state', 'warning_card', 'evidence', 'request_id', 'run_id'} <= reply.keys()
    assert reply['completion_state'] == 'blocked-escalated'
    assert reply['code'] == reply['warning_card']['code'] == 'G6_E_META_WORKFLOW_INVALID'
    assert len(ledger.canonical(data).encode('utf-8')) <= CAP
    assert len(text.encode('utf-8')) <= CAP
    assert MARKER not in text + ledger.canonical(data)
    return reply


def validation_error():
    """A genuine pydantic ValidationError raised by an internal component, not by tool-argument validation."""
    from pydantic import TypeAdapter, ValidationError
    try:
        TypeAdapter(int).validate_python(MARKER * 70_000)
    except ValidationError as exc:
        return exc
    raise AssertionError('control: pydantic accepted the value')


def tool_error_from_validation():
    try:
        raise validation_error()
    except Exception as exc:
        try:
            raise ToolError(MARKER) from exc
        except ToolError as wrapped:
            return wrapped


def huge():
    error = RuntimeError(MARKER * 70_000)
    deep = MARKER
    for _ in range(1500):
        deep = [deep]
    error.data = deep
    return error


class Unprintable(Exception):
    def __str__(self):
        raise RuntimeError(MARKER)


FAULTS = {
    'validation': validation_error,
    'tool-error-from-validation': tool_error_from_validation,
}


# --- (a) R2-F2a: untagged ValidationError-typed failures on a valid request -------------------------------

@pytest.mark.parametrize('fault', sorted(FAULTS))
@pytest.mark.xfail(strict=True, reason='limit-wfb-middleware-failure-labelled-invalid: internal validation-typed failure gets the framework label')
def test_observer_validation_typed_failure_is_measured(tmp_path, monkeypatch, fault):
    """The production WorkflowObserver's clock raises a ValidationError-typed internal failure."""
    from g6.mcp import workflow
    reached = []
    def failed(*args, **kwargs):
        reached.append(True)
        raise FAULTS[fault]()
    monkeypatch.setattr(workflow, 'now', failed)
    result, schema = call(server_for(tmp_path))
    assert reached, 'fault not exercised'
    refusal(result, schema)


@pytest.mark.parametrize('fault', sorted(FAULTS))
@pytest.mark.xfail(strict=True, reason='limit-wfb-middleware-failure-labelled-invalid: internal validation-typed failure gets the framework label')
def test_observer_frame_validation_typed_failure_is_measured(tmp_path, monkeypatch, fault):
    from g6.mcp import workflow
    reached = []
    @contextmanager
    def failed_frame(*args, **kwargs):
        reached.append(True)
        raise FAULTS[fault]()
        yield  # pragma: no cover
    monkeypatch.setattr(workflow, '_frame_entry', failed_frame)
    result, schema = call(server_for(tmp_path), 'g6_review_patch',
                          {'repo': 'synthetic-repository', 'task': 'synthetic-task'})
    assert reached, 'fault not exercised'
    refusal(result, schema)


@pytest.mark.xfail(strict=True, reason='limit-wfb-middleware-failure-labelled-invalid: internal validation-typed failure gets the framework label')
def test_consent_source_wrapper_validation_failure_is_measured(tmp_path, monkeypatch):
    """Consent's registration wrapper runs inside tool.run, outside wire_tool's handler catch."""
    from g6.core import external_data
    reached = []
    def failed(value):
        reached.append(True)
        raise validation_error()
    monkeypatch.setattr(external_data, 'caller_echo', failed)
    result, schema = call(server_for(tmp_path), 'g6_find', {'query': 'review'})
    assert reached, 'fault not exercised'
    refusal(result, schema)


@pytest.mark.parametrize('location', ['before-consent', 'after-consent'])
@pytest.mark.parametrize('fault', sorted(FAULTS))
@pytest.mark.parametrize('kind', ['sync', 'async'])
@pytest.mark.xfail(strict=True, reason='limit-wfb-middleware-failure-labelled-invalid: internal validation-typed failure gets the framework label')
def test_other_middleware_validation_typed_failure_is_measured(tmp_path, location, fault, kind):
    server = server_for(tmp_path)
    reached = []
    def fail():
        reached.append(True)
        raise FAULTS[fault]()
    class Failing(Middleware):
        async def on_call_tool(self, context, call_next):
            if kind == 'async':
                await asyncio.sleep(0)
            return fail()
    index = next(i for i, m in enumerate(server.middleware) if type(m).__name__ == 'ConsentEgress')
    server.middleware.insert(index + (location == 'after-consent'), Failing())
    result, schema = call(server)
    assert reached
    refusal(result, schema)


def test_control_runtime_middleware_failure_is_measured(tmp_path):
    """Control: the RuntimeError form closed by repair 3."""
    server = server_for(tmp_path)
    class Failing(Middleware):
        async def on_call_tool(self, context, call_next):
            raise huge()
    index = next(i for i, m in enumerate(server.middleware) if type(m).__name__ == 'ConsentEgress')
    server.middleware.insert(index + 1, Failing())
    refusal(*call(server))


# --- (a) the fallback's own handoff ----------------------------------------------------------------------

@pytest.mark.xfail(strict=True, reason='limit-wfb-prepare-fallback-masked: second prepare failure escapes as a masked framework error')
def test_fallback_handoff_failure_is_not_a_framework_input_error(tmp_path, monkeypatch):
    """prepare() fails permanently for every reply; the wire fallback calls it again inside its except block."""
    from g6.mcp import consent_transport
    reached = []
    def failed(*args, **kwargs):
        reached.append(True)
        raise RuntimeError(MARKER)
    monkeypatch.setattr(consent_transport, 'prepare', failed)
    result, schema = call(server_for(tmp_path), 'g6_find', {'query': 'review'})
    assert reached
    text = ''.join(getattr(item, 'text', '') for item in result.content)
    assert MARKER not in text
    assert 'Invalid tool call' not in text, 'consent handoff failure reported as an invalid caller input'


# --- (b) R2-F2b: transport setup failures -----------------------------------------------------------------

SETUP = {
    'huge-deep': huge,
    'validation': validation_error,
    'tool-error-from-validation': tool_error_from_validation,
    'exception-group': lambda: ExceptionGroup(MARKER, [huge(), validation_error()]),
    'unprintable': Unprintable,
}


@pytest.mark.parametrize('permanent', [False, True], ids=['once', 'permanent'])
@pytest.mark.parametrize('fault', sorted(SETUP))
def test_transport_setup_failure_is_capped_and_masked(tmp_path, monkeypatch, fault, permanent):
    from g6.mcp import consent_transport
    events = []
    original = consent_transport.install
    def failed(session):
        events.append('install')
        if permanent or events.count('install') == 1:
            raise SETUP[fault]()
        return original(session)
    monkeypatch.setattr(consent_transport, 'install', failed)
    result, schema = call(server_for(tmp_path))
    assert events
    refusal(result, schema)


@pytest.mark.parametrize('fault', ['huge-deep', 'validation'])
def test_transport_setup_failure_on_over_cap_request(tmp_path, monkeypatch, fault):
    """Over-cap ingress plus setup failure: still a measured envelope, nothing echoed."""
    from g6.mcp import consent_transport
    def failed(session):
        raise SETUP[fault]()
    monkeypatch.setattr(consent_transport, 'install', failed)
    arguments = {'query': MARKER * (CAP // len(MARKER) + 2)}
    refusal(*call(server_for(tmp_path), 'g6_find', arguments))
