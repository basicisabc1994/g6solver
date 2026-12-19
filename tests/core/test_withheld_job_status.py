# SPDX-License-Identifier: Apache-2.0
"""Schema shaping preserves checked job controls when consent withholds content."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from mcp import types
from mcp.shared.message import SessionMessage

from g6.core import cloud_consent as cloud
from g6.core.guidance_builders import blocked_reply
from g6.core.ledger import digest
from g6.mcp import consent_transport as transport


@pytest.mark.parametrize('status', ['completed', 'failed'])
@pytest.mark.parametrize('damage', ['none', 'job-digest', 'shaped-digest', 'body-digest'])
def test_withheld_job_keeps_only_checked_controls(status, damage):
    marker = 'PRIVATE_DAMAGED_RECORD_RESULT'
    refused = blocked_reply('[G6_E_NO_CLEAN_REVIEW] ' + marker)
    value = ({'ok': True, 'job_id': 'synthetic-job', 'status': status, 'result': refused}
             if status == 'completed' else {**refused, 'job_id': 'synthetic-job', 'status': status})
    result = types.CallToolResult(content=[types.TextContent(type='text', text=json.dumps(value))],
                                  structuredContent=value)
    job = {'job_id': 'synthetic-job', 'status': status, 'digest': digest(value),
           'metadata': {'error_code': 'G6_E_NO_CLEAN_REVIEW', 'recovery': 'Start a new review session.'}}
    body = result.model_dump(mode='json', by_alias=True, exclude_none=True)
    ticket = transport.Ticket((cloud.UNKNOWN,), 'openai:codex', frozenset(), digest(body), job)
    if damage == 'job-digest':
        job['digest'] = '0' * 64
    elif damage == 'shaped-digest':
        job['digest'] = digest(transport.refusal_content(value, None))
    elif damage == 'body-digest':
        ticket = transport.replace(ticket, body_sha256='0' * 64)
    shown = []

    async def send(request_id, response):
        packet = SessionMessage(types.JSONRPCMessage(types.JSONRPCResponse(
            jsonrpc='2.0', id=request_id,
            result=response.root.model_dump(mode='json', by_alias=True, exclude_none=True))))
        checked = transport._OUTBOUND.get()
        assert checked.sources == (cloud.UNKNOWN,)
        reply = transport._refused(packet, checked, 'openai:codex', session)
        shown.append(reply.message.root.result['structuredContent'])

    session = SimpleNamespace(_g6_tickets={(int, 1): ticket}, _g6_output_schemas={(int, 1): None},
                              _g6_original_response=send,
                              client_params=SimpleNamespace(clientInfo=SimpleNamespace(name='codex')))
    asyncio.run(transport._Session._send_response(session, 1, types.ServerResult(result)))
    assert marker not in json.dumps(shown)
    if damage == 'none':
        assert shown[0]['status'] == status
        assert shown[0]['job_id'] == 'synthetic-job'
        withheld = shown[0]['result'] if status == 'completed' else shown[0]
        assert withheld['recovery'] == 'Start a new review session.'
        assert withheld['warning_card']['code'] == 'G6_E_NO_CLEAN_REVIEW'
    else:
        assert 'status' not in shown[0] and 'job_id' not in shown[0]
