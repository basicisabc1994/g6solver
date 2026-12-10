"""F1-F3: admission before validation/decoding and measured exception refusals."""
import asyncio
import os

import jsonschema
import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core import ledger
from g6.invariants import check_envelope
from g6.metaharness import surface as surface_module
from g6.metaharness.surface import Surface, wire_tool
from tests.metaharness import _rig as rig

CAP = 1_048_576


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for name, folder in (("G6_HOME", "state"), ("CLAUDE_CONFIG_DIR", "claude"), ("CODEX_HOME", "codex")):
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setenv("G6_MCP_SENSITIVE", "metaharness")
    monkeypatch.setenv("FASTMCP_CHECK_FOR_UPDATES", "off")
    monkeypatch.setenv("FASTMCP_ENV_FILE", os.devnull)
    monkeypatch.delenv("G6_METAHARNESS", raising=False)


def refused(reply):
    assert check_envelope(reply) == []
    assert {"completion_state", "warning_card", "evidence", "request_id", "run_id"} <= reply.keys()
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["code"] == reply["warning_card"]["code"] == "G6_E_META_WORKFLOW_INVALID"
    assert reply["request_id"] and reply["run_id"]
    assert reply["evidence"] == []


@pytest.mark.parametrize("tool,arguments", [
    ("metaharness_inspect", {"workflow": ["Q" * (CAP + 1)]}),
    ("metaharness_rollback", {"workflow": "unused", "version": "Q" * (CAP + 1)}),
    ("g6_find", {"query": "grounding", "limit": "Q" * (CAP + 1)}),
])
def test_wrong_type_over_cap_uses_schema_refusal(tmp_path, tool, arguments):
    # Moving admission back into the handler loses these refusals to schema validation.
    from g6.mcp import build_server

    server = build_server(Surface(workflow_root=tmp_path / "workflows"))

    async def call():
        schema = (await server.get_tool(tool)).output_schema
        async with Client(server, client_info=Implementation(name="codex", version="fixture")) as client:
            result = await client.call_tool(tool, arguments, raise_on_error=False)
        assert not result.is_error, result.content
        data = result.structured_content
        if schema:
            jsonschema.validate(data, schema)
        return data["result"] if "completion_state" not in data and "result" in data else data

    reply = asyncio.run(call())
    refused(reply)
    assert reply["measured_bytes"] > reply["cap_bytes"] == CAP


@pytest.mark.parametrize("filename,kind,body", [
    ("ledger.jsonl", "candidate", {}),
    ("store.jsonl", "workflow", {"workflow_digest": "fixture", "accepted_by": "Fixture person"}),
])
def test_retained_row_measured_before_decoder(tmp_path, monkeypatch, filename, kind, body):
    # Checking only after ChainLedger opens would allow its first decoder to see this row.
    workflow, _ = rig.build(7)
    workspace = tmp_path / "runs"
    workspace.mkdir()
    path = workspace / filename
    ledger.ChainLedger(path).append(kind, "fixture", {**body, "ignored_metadata": "Z" * (CAP + 1)})
    measured = len(path.read_bytes())
    decoded = []
    parser = ledger._parse

    def observe(text):
        decoded.append(text)
        return parser(text)

    monkeypatch.setattr(ledger, "_parse", observe)
    surface = Surface({"arith": {"workflow": workflow, "workspace": workspace}},
                      workflow_root=tmp_path / "workflows")
    reply = surface.inspect("arith")
    assert decoded == [], "retained row reached a decoder before size admission"
    refused(reply)
    assert reply["measured_bytes"] == measured > CAP
    assert reply["cap_bytes"] == CAP


@pytest.mark.parametrize("asynchronous", [False, True], ids=["sync", "async"])
def test_handler_exception_measured_once_outbound(monkeypatch, asynchronous):
    # An exception must join the ordinary egress path instead of returning early.
    measured = []
    boundary = surface_module.wire_boundary

    def observe(value):
        if isinstance(value, dict) and value.get("completion_state") == "blocked-escalated":
            measured.append(value)
        return boundary(value)

    monkeypatch.setattr(surface_module, "wire_boundary", observe)

    def handler(value):
        raise ValueError("PRIVATE_EXCEPTION_DETAIL")

    if asynchronous:
        async def async_handler(value):
            return handler(value)
        reply = asyncio.run(wire_tool(async_handler)("small"))
    else:
        reply = wire_tool(handler)("small")
    refused(reply)
    assert "PRIVATE_EXCEPTION_DETAIL" not in ledger.canonical(reply)
    assert measured == [reply]
