# SPDX-License-Identifier: Apache-2.0
"""Completion contract through the registered handlers and consent transport."""
import asyncio
import importlib
import inspect
from functools import wraps
from types import SimpleNamespace

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.invariants import check_envelope
from g6.metaharness.api import _envelope
from tests.core.test_wire_improve_fu_b_repair3 import full_server, isolated  # noqa: F401


@pytest.mark.parametrize("tool,arguments,module_name,attribute", [
    pytest.param("g6_allowances", {}, "g6.allowance", "report", id="g6_allowances"),
    pytest.param("g6_improve_status", {}, "g6.mcp.improve", "status", id="g6_improve_status"),
    pytest.param("g6_mission_status", {"mission_id": "unused"}, "g6.mcp.mission", "status",
                 id="g6_mission_status"),
    pytest.param("g6_invoke", {"component": "fixture", "op": "fixture"}, "g6.mcp", "invoke_reply",
                 id="g6_invoke"),
])
def test_deep_output_refusal_contract(tmp_path, monkeypatch, tool, arguments, module_name, attribute):
    nested = "withheld-fixture-leaf"
    for _ in range(160):
        nested = [nested]
    module = importlib.import_module(module_name)
    monkeypatch.setattr(module, attribute, lambda *args, **kwargs: _envelope(
        "qualified-draft", "G6_E_META_INSPECT", "fixture", nested=nested))
    server = full_server(tmp_path, monkeypatch)

    async def call():
        from g6.mcp.cloud_consent import request_grant

        class Dialog:
            async def elicit_form(self, **kwargs):
                return SimpleNamespace(action="accept", content={"value": "Fixture person"})

        # Match repair 3's grants. A boundary refusal retains its own code even
        # when consent withholds the producer's ungranted source classes.
        for source in ("improvement", "missions", "knowledge", "allowances"):
            await request_grant(SimpleNamespace(session=Dialog(), request_id="repair3c"), source, "openai:codex")
        async with Client(server, client_info=Implementation(name="codex", version="repair3c")) as client:
            result = await client.call_tool(tool, arguments, raise_on_error=False)
        assert not result.is_error, result.content
        return result.data if isinstance(result.data, dict) else result.structured_content

    reply = asyncio.run(call())
    assert check_envelope(reply) == []
    assert {"completion_state", "warning_card", "evidence", "request_id", "run_id"} <= reply.keys()
    assert reply["code"] == "G6_E_META_WORKFLOW_INVALID"
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["request_id"] and reply["run_id"]
    assert "nested" not in reply


# Lead note 2026-12-10: withheld_reply lives in the bound src/g6/mcp/cloud_consent.py.
# Its top-level code is the held issuance entry "consent-withheld reply needs a
# top-level G6_E code" (hunk bound_hunks_wimpfub_r3c.patch); it turns green at issuance.
@pytest.mark.xfail(strict=True, reason=(
    "ISSUANCE_050_HUNKS: consent-withheld reply needs a top-level G6_E code "
    "(bound src/g6/mcp/cloud_consent.py:340-341, hunk bound_hunks_wimpfub_r3c.patch); "
    "green at 0.5.0 issuance"))
def test_consent_replacement_has_top_level_code():
    from g6.core.cloud_consent import REQUIRED
    from g6.mcp.cloud_consent import withheld_reply

    reply = withheld_reply(provider="openai:codex")
    assert check_envelope(reply) == []
    assert {"completion_state", "warning_card", "evidence", "request_id", "run_id"} <= reply.keys()
    assert reply["code"] == REQUIRED


def test_g6_help_deep_output_refusal_is_normal_envelope(tmp_path, monkeypatch):
    from g6.mcp.cloud_consent import _source_function
    from g6.metaharness.surface import wire_tool

    server = full_server(tmp_path, monkeypatch)
    nested = "withheld-help-leaf"
    for _ in range(160):
        nested = [nested]

    async def call():
        async with Client(server, client_info=Implementation(name="codex", version="repair3c")) as client:
            tool = await server.get_tool("g6_help")

            @wraps(tool.fn)
            def producer(*args, **kwargs):
                return _envelope("qualified-draft", "G6_E_META_INSPECT", "fixture", nested=nested)

            # Retain the real registration's output schema and public marker.
            producer.__signature__ = inspect.signature(tool.fn)
            producer._g6_wire_boundary = False
            tool.fn = _source_function(wire_tool(producer))
            result = await client.call_tool("g6_help", {}, raise_on_error=False)
        assert not result.is_error, result.content
        return result.data if isinstance(result.data, dict) else result.structured_content

    reply = asyncio.run(call())
    if "completion_state" not in reply and isinstance(reply.get("result"), dict):
        reply = reply["result"]
    assert check_envelope(reply) == []
    assert {"completion_state", "warning_card", "evidence", "request_id", "run_id"} <= reply.keys()
    assert reply["code"] == "G6_E_META_WORKFLOW_INVALID"
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["request_id"] and reply["run_id"]
    assert "nested" not in reply


def test_g6_help_ordinary_reply_keeps_help_text(tmp_path, monkeypatch):
    from g6.core import discovery
    from g6.core.agent_guidance import text_for_agent
    from g6.mcp.workflow import HELP as workflow_help

    server = full_server(tmp_path, monkeypatch)

    async def call():
        async with Client(server, client_info=Implementation(name="codex", version="repair3c")) as client:
            return await client.call_tool("g6_help", {}, raise_on_error=False)

    result = asyncio.run(call())
    assert not result.is_error, result.content
    # Lead note 2026-12-10: the wire surface masks setting names in agent-facing
    # text (ruled wire policy), so the ordinary reply is the masked help text.
    expected = text_for_agent(discovery.HELP + " " + workflow_help)
    assert expected.startswith("What to do next: call g6_select")
    assert "Build agents from parts you can check" in expected
    assert len(result.content) == 1
    assert result.content[0].text == expected
    assert result.structured_content == {"result": expected}
