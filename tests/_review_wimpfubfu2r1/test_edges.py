"""Independent review nodes. Run only through run_review.py REV test_edges.py.

Every node gets the runner plugin's 45 second hard kill timer. No model/network.
"""
import asyncio
import json
from pathlib import Path

import jsonschema
import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core import ledger
from g6.invariants import check_envelope
from g6.metaharness.surface import Surface
from tests.metaharness import _rig as rig

CAP = 1_048_576


def server_for(surface, monkeypatch):
    from g6.mcp import build_server, families
    # Only the known FastMCP 3 inventory incompatibility is bypassed. All
    # registrations, validation, wire, consent and transport remain production.
    import importlib.metadata
    if importlib.metadata.version('fastmcp').startswith('3.'):
        monkeypatch.setattr(families, 'install', lambda server, registered: None)
    return build_server(surface)


def call(server, name, arguments):
    async def flow():
        async with Client(server, client_info=Implementation(name='codex', version='fu2r1')) as client:
            published = {tool.name: tool for tool in await client.list_tools()}
            result = await client.call_tool(name, arguments, raise_on_error=False)
            return result, published[name].outputSchema
    return asyncio.run(flow())


def refusal(result, schema):
    assert not result.is_error, 'raw MCP error instead of measured envelope: ' + str(result.content)[:300]
    data = result.structured_content
    if schema:
        jsonschema.validate(data, schema)
    reply = data['result'] if 'completion_state' not in data and isinstance(data.get('result'), dict) else data
    assert check_envelope(reply) == []
    assert {'completion_state', 'warning_card', 'evidence', 'request_id', 'run_id'} <= reply.keys()
    assert reply['request_id'] and reply['run_id']
    assert reply['code'] == reply['warning_card']['code'] == 'G6_E_META_WORKFLOW_INVALID'
    assert reply['completion_state'] == 'blocked-escalated'
    return reply


@pytest.mark.parametrize('warm', [False, True], ids=['fresh', 'held'])
# LEAD NOTE: 12-18 open findings as limits; both fresh and held cases.
@pytest.mark.xfail(strict=True, reason='0.5.0 known limit limit-ledger-growth-after-size-check')
def test_growth_after_preflight_is_bounded_before_decode(tmp_path, monkeypatch, warm):
    workflow, _ = rig.build(7)
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    path = workspace / 'ledger.jsonl'
    ledger.ChainLedger(path).append('evaluation', 'safe', {})
    surface = Surface({'arith': {'workflow': workflow, 'workspace': workspace}},
                      workflow_root=tmp_path / 'workflows')
    if warm:
        surface.harness('arith')
    # Prepare a legitimate complete chain with one over-cap retained row.
    larger = tmp_path / 'larger.jsonl'
    larger.write_bytes(path.read_bytes())
    ledger.ChainLedger(larger).append('evaluation', 'growing', {'ignored': 'Z' * (CAP + 1)})
    larger_bytes = larger.read_bytes()
    original_consumer = ledger._file_head if warm else ledger._read
    grows = []

    def racing_consumer(target, *args, **kwargs):
        # Append at the first actual consumer, after any preflight it has.
        # Delegate unchanged; neither the scanner nor parser is replaced.
        if target == path and not grows:
            grows.append(True)
            path.write_bytes(larger_bytes)
        return original_consumer(target, *args, **kwargs)

    decoded = []
    original_parse = ledger._parse

    def observe(text):
        decoded.append(len(text.encode('utf-8')))
        return original_parse(text)

    monkeypatch.setattr(ledger, '_file_head' if warm else '_read', racing_consumer)
    monkeypatch.setattr(ledger, '_parse', observe)
    result, schema = call(server_for(surface, monkeypatch), 'metaharness_inspect', {'workflow': 'arith'})
    assert grows, 'race was not exercised'
    assert not any(size > CAP for size in decoded), f'over-cap retained row reached decoder after preflight: {decoded}'
    reply = refusal(result, schema)
    assert reply['measured_bytes'] > reply['cap_bytes'] == CAP


@pytest.mark.parametrize('damage', ['truncated', 'directory', 'symlink'])
def test_retained_damage_is_safe_mcp_refusal(tmp_path, monkeypatch, damage, declared_mcp_grants):
    workflow, stub = rig.build(7)
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    target = workspace / 'ledger.jsonl'
    if damage == 'truncated':
        target.write_bytes(b'{"seq":0,')
    elif damage == 'directory':
        target.mkdir()
    else:
        source = tmp_path / 'target.jsonl'
        source.write_bytes(b'Z' * (CAP + 1))
        # LEAD NOTE: 12-18 symlink platform skip, only when link creation is unavailable.
        try:
            target.symlink_to(source)
        except (OSError, NotImplementedError):
            pytest.skip("symbolic links need extra rights on this platform")
    surface = Surface({'arith': {'workflow': workflow, 'workspace': workspace}},
                      workflow_root=tmp_path / 'workflows')
    calls = stub.calls
    reply = refusal(*call(server_for(surface, monkeypatch), 'metaharness_inspect', {'workflow': 'arith'}))
    assert stub.calls == calls
    if damage == 'symlink':
        assert reply['measured_bytes'] > CAP


def test_middleware_exception_has_bounded_envelope(tmp_path, monkeypatch):
    from g6.mcp import cloud_consent
    marker = 'PRIVATE_MIDDLEWARE_DETAIL'
    async def failed(*args, **kwargs):
        raise ValueError(marker * 60_000)
    monkeypatch.setattr(cloud_consent, 'client_roots', failed)
    surface = Surface(workflow_root=tmp_path / 'workflows')
    server = server_for(surface, monkeypatch)
    tool, arguments = 'g6_help', {}
    result, schema = call(server, tool, arguments)
    reply = refusal(result, schema)
    assert marker not in json.dumps(reply)
    assert len(ledger.canonical(reply).encode()) <= CAP


def test_real_client_roots_error_is_a_measured_envelope(tmp_path, monkeypatch):
    server = server_for(Surface(workflow_root=tmp_path / 'workflows'), monkeypatch)
    reached = []
    async def roots(context):
        reached.append(True)
        raise RuntimeError('roots temporarily unavailable')
    async def flow():
        async with Client(server, roots=roots,
                          client_info=Implementation(name='codex', version='fu2r1')) as client:
            listed = next(t for t in await client.list_tools() if t.name == 'g6_help')
            result = await client.call_tool('g6_help', {}, raise_on_error=False)
            return result, listed.outputSchema
    result, schema = asyncio.run(flow())
    assert reached, 'client roots handler was not reached'
    refusal(result, schema)


@pytest.mark.parametrize('kind', ['sync', 'async-consent'])
def test_handler_exception_text_and_attached_data_are_measured(tmp_path, monkeypatch, kind):
    from g6.metaharness import surface as module
    measured = []
    boundary = getattr(module, 'wire_boundary', None)
    def observe(value):
        if isinstance(value, dict) and value.get('completion_state') == 'blocked-escalated':
            measured.append(value)
        return boundary(value)
    if boundary is not None:
        monkeypatch.setattr(module, 'wire_boundary', observe)
    deep = 'leaf'
    for _ in range(2000):
        deep = [deep]
    error = RuntimeError('PRIVATE_EXCEPTION_DETAIL' * 60_000)
    error.data = deep
    workflow, _ = rig.build(7)
    surface = Surface({'arith': {'workflow': workflow, 'workspace': tmp_path / 'workspace'}},
                      workflow_root=tmp_path / 'workflows')
    if kind == 'sync':
        from g6.mcp import improve
        def failed(*args, **kwargs):
            raise error
        monkeypatch.setattr(improve, 'status', failed)
        tool, arguments = 'g6_improve_status', {}
    else:
        from g6.mcp import consent
        async def failed(*args, **kwargs):
            raise error
        monkeypatch.setattr(consent, 'request_consent', failed)
        tool, arguments = 'metaharness_confirm', {'workflow': 'arith', 'workflow_digest': workflow.digest()}
    result, schema = call(server_for(surface, monkeypatch), tool, arguments)
    reply = refusal(result, schema)
    assert measured, 'handler exception bypassed shared outbound measure'
    assert 'PRIVATE_EXCEPTION_DETAIL' not in json.dumps(reply)


@pytest.mark.parametrize('tool', ['g6_find', 'metaharness_inspect'])
def test_exact_cap_input_is_not_refused_by_added_wrapper_bytes(tmp_path, monkeypatch, tool, declared_mcp_grants):
    from g6.metaharness import surface as module
    measurements = []
    boundary = getattr(module, 'wire_boundary', None)
    def observe(value):
        refused = boundary(value)
        if isinstance(value, dict) and 'query' in value:
            measurements.append((sorted(value), len(ledger.canonical(value).encode()), refused is not None))
        return refused
    if boundary is not None:
        monkeypatch.setattr(module, 'wire_boundary', observe)
    surface = Surface(workflow_root=tmp_path / 'workflows')
    server = server_for(surface, monkeypatch)
    reached = []
    key = 'query' if tool == 'g6_find' else 'workflow'
    arguments = {key: ''}
    arguments[key] = 'x' * (CAP - len(ledger.canonical(arguments).encode()))
    assert len(ledger.canonical(arguments).encode()) == CAP
    if tool == 'g6_find':
        from g6.core import discovery
        monkeypatch.setattr(discovery, 'find', lambda *args, **kwargs: reached.append(True) or [])
    else:
        from g6.metaharness.api import _envelope
        monkeypatch.setattr(surface, 'inspect', lambda *args, **kwargs: reached.append(True) or _envelope(
            'qualified-draft', 'G6_E_META_INSPECT', 'fixture'))
    # At the older 8f base the client can reject an unrelated consent output
    # schema. Ingress is observable independently through the producer spy.
    try:
        result, _ = call(server, tool, arguments)
    except RuntimeError as exc:
        assert 'Invalid structured content' in str(exc)
    omitted_reached = bool(reached)
    measured = None
    if not omitted_reached:
        reply = result.structured_content
        if isinstance(reply.get('result'), dict):
            reply = reply['result']
        measured = reply.get('measured_bytes')
    if tool == 'g6_find':
        reached.clear()
        explicit = {'query': '', 'limit': 5}
        explicit['query'] = 'x' * (CAP - len(ledger.canonical(explicit).encode()))
        assert len(ledger.canonical(explicit).encode()) == CAP
        try:
            call(server, tool, explicit)
        except RuntimeError as exc:
            assert 'Invalid structured content' in str(exc)
        assert reached, 'explicit-default exact-cap control did not reach producer'
    detail = '' if omitted_reached else str({k: v for k, v in reply.items() if k in ('code', 'message', 'cap_bytes', 'measured_bytes')})
    assert omitted_reached, f'exact-cap caller arguments refused after wrapper/default fields were added: measured={measured}, caller={CAP}, reply={detail}, measurements={measurements}'
