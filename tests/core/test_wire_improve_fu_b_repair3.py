"""Final repair: raw ingress and bounded replies through the real MCP registry."""
import asyncio
import inspect
import json
import os
from functools import wraps
from types import SimpleNamespace

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core.ledger import canonical
from g6.invariants import check_envelope
from g6.metaharness.api import _envelope
from g6.metaharness.surface import Surface
from tests._review_wimpfub2.test_boundary import (  # noqa: F401
    test_deep_retained_json_still_returns_full_mcp_envelope,
    test_g6_improve_status_oversized_folder_is_withheld,
    test_oversized_retained_candidate_is_withheld_before_evaluation,
    test_repair_enrichment_cannot_push_measured_reply_over_cap,
    test_saved_workflow_is_measured_before_json_decoder,
)
from tests._review_wimprover2.test_malformed import request


CAP = 1_048_576


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch, no_real_host_program):
    for name in ("HOME", "USERPROFILE", "CLAUDE_CONFIG_DIR", "G6_HOME", "CODEX_HOME"):
        folder = tmp_path / name.lower()
        folder.mkdir()
        monkeypatch.setenv(name, str(folder))
    for name in ("G6_CLAUDE", "G6_CODEX"):
        # Construct the prohibited host locator without retaining a machine path in this file.
        monkeypatch.setenv(name, "C:" + chr(92) + "nonexistent" + chr(92) + "g6-no-host.exe")
    monkeypatch.setenv("G6_MCP_SENSITIVE", "metaharness")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setenv("FASTMCP_CHECK_FOR_UPDATES", "off")
    monkeypatch.setenv("FASTMCP_ENV_FILE", os.devnull)
    monkeypatch.delenv("G6_METAHARNESS", raising=False)


def full_server(tmp_path, monkeypatch):
    from g6.mcp import build_server, families

    # FastMCP 3 removed the listing API used by this unrelated description adapter.
    # Keep every production registration, handler and consent layer in place.
    monkeypatch.setattr(families, "install", lambda server, registered: None)
    return build_server(Surface(workflow_root=tmp_path / "workflows"))


def envelope(reply):
    assert check_envelope(reply) == []
    assert {"completion_state", "warning_card", "evidence", "request_id", "run_id"} <= reply.keys()
    assert len(canonical(reply).encode("utf-8")) <= CAP


def test_live_registry_has_no_unwrapped_tool(tmp_path, monkeypatch):
    # Omitting any registration wrapper must fail, including tools outside metaharness.
    server = full_server(tmp_path, monkeypatch)

    async def inventory():
        async with Client(server) as client:
            tools = await client.list_tools()
        assert tools
        for published in tools:
            tool = await server.get_tool(published.name)
            handler = tool.fn
            wrapped = False
            while handler is not None:
                wrapped |= bool(getattr(handler, "_g6_wire_boundary", False))
                handler = getattr(handler, "__wrapped__", None)
            assert wrapped, published.name

    asyncio.run(inventory())


@pytest.mark.parametrize("tool,arguments,target,attribute", [
    ("g6_allowances", {}, "g6.allowance", "report"),
    ("g6_improve_status", {}, "g6.mcp.improve", "status"),
    ("g6_mission_status", {"mission_id": "unused"}, "g6.mcp.mission", "status"),
    ("g6_invoke", {"component": "fixture", "op": "fixture"}, "g6.mcp", "invoke_reply"),
])
def test_deep_outbound_tool_families(tmp_path, monkeypatch, tool, arguments, target, attribute):
    import importlib

    module = importlib.import_module(target)
    nested = "leaf"
    for _ in range(160):
        nested = [nested]
    monkeypatch.setattr(module, attribute, lambda *args, **kwargs: _envelope(
        "qualified-draft", "G6_E_META_INSPECT", "fixture", nested=nested))
    server = full_server(tmp_path, monkeypatch)

    async def flow():
        from g6.mcp.cloud_consent import request_grant

        class Dialog:
            async def elicit_form(self, **kwargs):
                return SimpleNamespace(action="accept", content={"value": "Fixture person"})

        for source in ("improvement", "missions", "knowledge", "allowances"):
            await request_grant(SimpleNamespace(session=Dialog(), request_id="repair3"), source, "openai:codex")
        async with Client(server, client_info=Implementation(name="codex", version="repair3")) as client:
            result = await client.call_tool(tool, arguments, raise_on_error=False)
            assert not result.is_error, result.content
            return result.data if isinstance(result.data, dict) else result.structured_content

    reply = asyncio.run(flow())
    envelope(reply)
    assert reply["code"] == "G6_E_META_WORKFLOW_INVALID"


def test_deep_outbound_every_registered_schema(tmp_path, monkeypatch):
    # A future family/schema must also survive hostile retained output before
    # FastMCP serializes it. Substitute only the producer; use the real guards,
    # consent snapshot, schemas, registry, transport and client.
    from g6.mcp.cloud_consent import _source_function
    from g6.metaharness.surface import wire_tool

    server = full_server(tmp_path, monkeypatch)
    nested = "leaf"
    for _ in range(160):
        nested = [nested]

    def argument(spec):
        if "default" in spec:
            return spec["default"]
        if "enum" in spec:
            return spec["enum"][0]
        if "anyOf" in spec:
            return argument(next(item for item in spec["anyOf"] if item.get("type") != "null"))
        return {"string": "fixture", "integer": 0, "number": 0.0,
                "boolean": False, "array": [], "object": {}}.get(spec.get("type"))

    async def flow():
        async with Client(server, client_info=Implementation(name="codex", version="repair3")) as client:
            published = await client.list_tools()
            assert published
            for listed in published:
                tool = await server.get_tool(listed.name)

                @wraps(tool.fn)
                def producer(*args, **kwargs):
                    return _envelope("qualified-draft", "G6_E_META_INSPECT", "fixture", nested=nested)

                producer.__signature__ = inspect.signature(tool.fn)
                producer._g6_wire_boundary = False
                tool.fn = _source_function(wire_tool(producer))
                schema = listed.inputSchema
                arguments = {key: argument(schema["properties"][key]) for key in schema.get("required", [])}
                result = await client.call_tool(listed.name, arguments, raise_on_error=False)
                assert not result.is_error, (listed.name, result.content)
                reply = result.data if isinstance(result.data, dict) else result.structured_content
                # Preserve FastMCP's published scalar/list result wrapper.
                if "completion_state" not in reply and isinstance(reply.get("result"), dict):
                    reply = reply["result"]
                envelope(reply)
                assert reply["code"] == "G6_E_META_WORKFLOW_INVALID", (listed.name, reply)

    asyncio.run(flow())


@pytest.mark.parametrize("over_cap", [False, True])
@pytest.mark.parametrize("shared_root", [False, True])
def test_saved_raw_bytes_are_checked_and_decoded_once(tmp_path, monkeypatch, over_cap, shared_root):
    from g6.metaharness import declarative

    surface = Surface(workflow_root=tmp_path / "workflows")
    if shared_root:
        monkeypatch.setenv("G6_HOME", str(tmp_path))
    spec = {"name": "saved", "task": "Echo {input}",
            "cases": [{"input": "a", "expected": "a"}, {"input": "b", "expected": "b"}],
            "baseline_code": {"main.py": "def solve(task):\n    return task\n"}}
    declarative.create(spec, surface.workflow_root)
    target = surface.workflow_root / "saved" / "workflow.json"
    raw = json.dumps(spec).encode("utf-8")
    if over_cap:
        # Raw whitespace counts, even though the canonical decoded value is tiny.
        raw = b" " * CAP + raw
    target.write_bytes(raw)
    decoder = declarative._decode_json
    decoded = []

    def observe(text):
        decoded.append(text)
        return decoder(text)

    monkeypatch.setattr(declarative, "_decode_json", observe)
    reply = request(surface, "metaharness_inspect", {"workflow": "saved"})
    envelope(reply)
    assert len(decoded) == (0 if over_cap else 1)
    if over_cap:
        assert reply["code"] == "G6_E_META_WORKFLOW_INVALID"
        assert reply["measured_bytes"] == len(raw)
    else:
        assert reply["code"] == "G6_E_META_INSPECT"


def test_under_cap_reply_keeps_handler_fields(tmp_path, monkeypatch):
    from tests._review_wimpfub2.test_boundary import surface_for

    surface = surface_for(tmp_path)
    reply = _envelope("qualified-draft", "G6_E_META_INSPECT", "ordinary", optional=None, detail={"value": 7})
    monkeypatch.setattr(surface.harness("arith"), "inspect", lambda: reply)
    actual = request(surface, "metaharness_inspect", {"workflow": "arith"})
    envelope(actual)
    for key, value in reply.items():
        assert actual[key] == value
