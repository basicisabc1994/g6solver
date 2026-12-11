"""Review 3: a roots callback that never answers (separate file: a hang must not stop other tests)."""
import asyncio

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.metaharness.surface import Surface


@pytest.mark.xfail(strict=True, reason='limit-wfb-roots-callback-no-deadline: call waits until the client answers; fix or restart the client')
def test_permanently_hung_roots_callback_gets_a_bounded_reply(tmp_path):
    from g6.mcp import build_server
    server = build_server(Surface(workflow_root=tmp_path / 'workflows'))

    async def flow():
        entered = asyncio.Event()
        async def roots(*args):
            entered.set()
            await asyncio.Event().wait()  # never answers
        async with Client(server, roots=roots, client_info=Implementation(name='codex', version='review3')) as client:
            pending = asyncio.create_task(client.call_tool('g6_help', {}, raise_on_error=False))
            await asyncio.wait_for(entered.wait(), 5)
            done, _ = await asyncio.wait({pending}, timeout=20)
            if not done:
                pending.cancel()
            return bool(done)

    assert asyncio.run(flow()), 'a client roots callback that never answers holds the tool call for over 20 s'
