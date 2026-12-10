"""Offline adversarial follow-up 3. Run through run_review.py REV (45s per node)."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core.ledger import canonical, ChainLedger
from g6.invariants import check_envelope
from g6.metaharness.surface import Surface
from tests._review_wimprover2.test_malformed import server_for, request
from tests.metaharness import _rig as rig

CAP = 1_048_576


def full_server(tmp_path, monkeypatch):
    from g6.mcp import build_server, families
    # Installed FastMCP 3 lacks the unrelated FastMCP 2 listing adapter.
    monkeypatch.setattr(families, 'install', lambda server, registered: None)
    return build_server(Surface(workflow_root=tmp_path / 'workflows'))


def unwrap(result):
    data = result.structured_content
    if isinstance(data, dict) and 'completion_state' not in data and isinstance(data.get('result'), dict):
        return data['result']
    return data


def assert_refused(result):
    assert not result.is_error, f'raw MCP error: {result.content}'
    reply = unwrap(result)
    assert isinstance(reply, dict), result
    assert check_envelope(reply) == []
    assert {'completion_state', 'warning_card', 'evidence', 'request_id', 'run_id'} <= reply.keys()
    assert reply['completion_state'] == 'blocked-escalated'
    assert reply['code'].startswith('G6_E_')
    return reply


@pytest.mark.parametrize('tool,arguments', [
    ('metaharness_inspect', {'workflow': ['Q' * (CAP + 1)]}),
    ('metaharness_rollback', {'workflow': 'unused', 'version': 'Q' * (CAP + 1)}),
    ('g6_find', {'query': 'grounding', 'limit': 'Q' * (CAP + 1)}),
])
def test_over_cap_wrong_type_reaches_boundary_before_schema_validation(tmp_path, monkeypatch, tool, arguments):
    server = full_server(tmp_path, monkeypatch)
    async def call():
        async with Client(server, client_info=Implementation(name='codex', version='review3')) as client:
            return await client.call_tool(tool, arguments, raise_on_error=False)
    reply = assert_refused(asyncio.run(call()))
    assert reply['measured_bytes'] > reply['cap_bytes'] == CAP


# LEAD NOTE 2026-12-10 (wire-improve-fu-b fu review 3 F4, ruled a 0.5.0 performance limit): the saved
# workflow document is decoded twice on propose (declared or missing name) and on inspect with a missing
# name. Those three parameter sets are strict xfails until the reload is folded; the others stay as written.
F4_LIMIT = {('metaharness_propose', True), ('metaharness_propose', False), ('metaharness_inspect', False)}


@pytest.fixture
def f4_limit_note(request):
    params = request.node.callspec.params
    if (params['tool'], params['exists']) in F4_LIMIT:
        request.node.add_marker(pytest.mark.xfail(
            strict=True, raises=AssertionError,
            reason='0.5.0 known limit: a saved workflow document is decoded twice on these lookup paths'))


@pytest.mark.parametrize('tool', ['metaharness_inspect', 'metaharness_confirm', 'metaharness_propose'])
@pytest.mark.parametrize('exists', [True, False], ids=['declared', 'missing-name'])
def test_saved_document_decoded_once_on_all_lookup_paths(tmp_path, monkeypatch, tool, exists, f4_limit_note):
    from g6.metaharness import declarative
    surface = Surface(workflow_root=tmp_path / 'workflows')
    spec = {'name': 'saved', 'task': 'Echo {input}',
            'cases': [{'input': 'a', 'expected': 'a'}, {'input': 'b', 'expected': 'b'}],
            'baseline_code': {'main.py': 'def solve(task):\n    return task\n'}}
    declarative.create(spec, surface.workflow_root)
    wf_digest = surface.harness('saved').workflow.digest()
    decoded = []
    decoder = declarative._decode_json
    def observe(text):
        decoded.append(len(text))
        return decoder(text)
    monkeypatch.setattr(declarative, '_decode_json', observe)
    arguments = {'workflow': 'saved' if exists else 'missing'}
    if tool == 'metaharness_confirm':
        arguments['workflow_digest'] = wf_digest
    reply = request(surface, tool, arguments)
    assert check_envelope(reply) == []
    assert len(decoded) == 1, f'one saved document decoded {len(decoded)} times in one MCP request'


def retained_reply(tmp_path, monkeypatch):
    from g6.core import ledger
    workflow, _ = rig.build(7)
    config = {'arith': {'workflow': workflow, 'workspace': tmp_path / 'ws'}}
    surface = Surface(config, workflow_root=tmp_path / 'workflows')
    mh = surface.harness('arith')
    assert mh.confirm('Fixture person')['code'] == 'G6_E_META_CONFIRMED'
    proposal = surface.propose('arith', session='fixture', profile={
        'routing': {'answer': 'local'}, 'prompt': 'CAREFUL: add the two numbers digit by digit.'})['proposal_digest']
    path = mh.workspace / 'ledger.jsonl'
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    path.unlink()
    chain = ChainLedger(path)
    for row in rows:
        if row['kind'] == 'candidate':
            row['body']['ignored_metadata'] = 'Z' * (CAP + 1)
        chain.append(row['kind'], row['id'], row['body'])
    decoded = []
    parser = ledger._parse
    def observe(text):
        decoded.append(len(text.encode('utf-8')))
        return parser(text)
    monkeypatch.setattr(ledger, '_parse', observe)
    fresh = Surface(config, workflow_root=surface.workflow_root)
    reply = request(fresh, 'metaharness_evaluate', {'workflow': 'arith', 'proposal_digest': proposal})
    return reply, decoded


def test_retained_record_measured_before_first_decoder(tmp_path, monkeypatch):
    reply, decoded = retained_reply(tmp_path, monkeypatch)
    assert check_envelope(reply) == []
    assert not any(size > CAP for size in decoded), f'over-cap retained row decoded first: {decoded}'


def test_retained_over_cap_refusal_keeps_measured_count(tmp_path, monkeypatch):
    reply, _ = retained_reply(tmp_path, monkeypatch)
    assert check_envelope(reply) == []
    assert reply.get('measured_bytes', 0) > CAP, (
        f'retained byte-cap refusal lost the count: code={reply.get("code")}, keys={sorted(reply)}')
    assert reply['cap_bytes'] == CAP
    assert reply['code'] == 'G6_E_META_WORKFLOW_INVALID'


@pytest.mark.parametrize('kind', ['deep', 'set', 'cycle', 'nan'])
def test_non_json_reply_keeps_full_envelope(tmp_path, monkeypatch, kind):
    from g6.metaharness.api import _envelope
    from g6.mcp import improve
    if kind == 'deep':
        value = 'leaf'
        for _ in range(2000):
            value = [value]
    elif kind == 'set':
        value = {1, 2}
    elif kind == 'cycle':
        value = []
        value.append(value)
    else:
        value = float('nan')
    monkeypatch.setattr(improve, 'status', lambda *args, **kwargs: _envelope(
        'qualified-draft', 'G6_E_META_INSPECT', 'fixture', nested=value))
    server = full_server(tmp_path, monkeypatch)
    async def call():
        async with Client(server, client_info=Implementation(name='codex', version='review3')) as client:
            return await client.call_tool('g6_improve_status', {}, raise_on_error=False)
    reply = assert_refused(asyncio.run(call()))
    assert reply['code'] == 'G6_E_META_WORKFLOW_INVALID'


def test_plain_production_registry_and_repeat_install(tmp_path):
    from fastmcp import Context
    from g6.mcp import _metaharness_tools
    handlers = {}
    class Plain:
        def tool(self, *args, **kwargs):
            def register(fn):
                handlers[fn.__name__] = fn
                return fn
            return register(args[0]) if args and callable(args[0]) else register
    server = Plain()
    _metaharness_tools(server, Surface(workflow_root=tmp_path / 'workflows'), Context)
    if hasattr(server, '_g6_wire_tools'):
        from g6.mcp.wire import install
        first = server.tool
        install(server)
        assert server.tool is first
    reply = handlers['metaharness_inspect']('Z' * (CAP + 1))
    assert check_envelope(reply) == []
    assert reply['measured_bytes'] > reply['cap_bytes'] == CAP


@pytest.mark.parametrize('asynchronous', [False, True], ids=['sync', 'async'])
def test_handler_exception_refusal_is_measured(asynchronous, monkeypatch):
    from g6.metaharness import surface as module
    measured = []
    original = module.wire_boundary
    def observe(value):
        if isinstance(value, dict) and value.get('completion_state') == 'blocked-escalated':
            measured.append(value)
        return original(value)
    monkeypatch.setattr(module, 'wire_boundary', observe)
    def handler(value):
        raise ValueError('private diagnostic')
    if asynchronous:
        async def async_handler(value):
            return handler(value)
        reply = asyncio.run(module.wire_tool(async_handler)('small'))
    else:
        reply = module.wire_tool(handler)('small')
    assert check_envelope(reply) == []
    assert reply['code'] == 'G6_E_META_WORKFLOW_INVALID'
    assert len(measured) == 1, 'exception refusal returned without the canonical wire measure'


@pytest.mark.parametrize('encoded', ['tuple', 'int-key'])
def test_json_compatible_non_exact_containers_stay_usable(encoded):
    from g6.metaharness.surface import wire_boundary
    payload = {'tuple': (1, 2)} if encoded == 'tuple' else {1: 'one'}
    assert wire_boundary(payload) is None
