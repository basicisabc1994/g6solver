"""MCP admission preserves framework validation and measures caller bytes."""
import asyncio
import os
from pathlib import Path

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core import ledger
from g6.metaharness.surface import Surface
from tests.core.test_wire_improve_fu_b_fu2_repair2 import CAP, call, server_for


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for name, folder in (("G6_HOME", "state"), ("CLAUDE_CONFIG_DIR", "claude"), ("CODEX_HOME", "codex")):
        monkeypatch.setenv(name, str(tmp_path / folder))
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, "C:\\nonexistent\\g6-no-host.exe")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setenv("G6_MCP_SENSITIVE", "metaharness")
    monkeypatch.setenv("FASTMCP_CHECK_FOR_UPDATES", "off")
    monkeypatch.setenv("FASTMCP_ENV_FILE", os.devnull)
    monkeypatch.delenv("G6_METAHARNESS", raising=False)


def pytest_generate_tests(metafunc):
    if "tool_name" in metafunc.fixturenames:
        with pytest.MonkeyPatch.context() as patch:
            server = server_for(Surface(workflow_root=Path("unused-inventory-root")), patch)

            async def inventory():
                if hasattr(server, "get_tools"):
                    return sorted(await server.get_tools())
                return sorted(tool.name for tool in await server.list_tools())

            names = asyncio.run(inventory())
        assert "metaharness_job" in names
        metafunc.parametrize("tool_name", names)


def example(spec):
    if "default" in spec:
        return spec["default"]
    if "enum" in spec:
        return spec["enum"][0]
    if "anyOf" in spec:
        return example(next(part for part in spec["anyOf"] if part.get("type") != "null"))
    return {"string": "unused", "integer": 0, "number": 0.0, "boolean": False,
            "object": {}, "array": []}.get(spec.get("type"))


def test_under_cap_wrong_type_keeps_framework_validation(tmp_path, monkeypatch, tool_name):
    """Turning argument validation into a normal tool envelope must fail here."""
    server = server_for(Surface(workflow_root=tmp_path / "workflows"), monkeypatch)

    async def flow():
        async with Client(server, client_info=Implementation(name="codex", version="repair2c")) as client:
            listed = next(tool for tool in await client.list_tools() if tool.name == tool_name)
            properties = listed.inputSchema.get("properties", {})
            defaults = {name: example(spec) for name, spec in properties.items()}
            checked = []
            for field, spec in properties.items():
                types = {part.get("type") for part in spec.get("anyOf", [spec])}
                if "object" not in types and types & {"string", "number", "integer", "boolean", "array"}:
                    wrong = {"wrong-type": []}
                elif not types & {"number", "integer"} and types & {"object", "array"}:
                    wrong = 42
                else:
                    continue
                arguments = {**defaults, field: wrong}
                assert len(ledger.canonical(arguments).encode("utf-8")) < CAP
                result = await client.call_tool(tool_name, arguments, raise_on_error=False)
                assert result.is_error, (tool_name, field, "framework accepted wrong type")
                text = str(result.content).lower()
                assert "validation" in text or "invalid tool call" in text, (tool_name, field, result.content)
                checked.append(field)
            if tool_name == "metaharness_job":
                assert "job_id" in checked
            if not checked:
                pytest.skip("tool has no typed caller arguments")

    asyncio.run(flow())


@pytest.mark.parametrize("explicit", [False, True], ids=["omitted-default", "explicit-default"])
def test_exact_cap_well_typed_caller_reaches_find(tmp_path, monkeypatch, declared_mcp_grants, explicit):
    """Measuring framework defaults instead of caller bytes must fail here."""
    from g6.core import discovery

    reached = []

    def find(query, limit, *, names):
        reached.append((query, limit))
        return []

    monkeypatch.setattr(discovery, "find", find)
    arguments = {"query": "", **({"limit": 5} if explicit else {})}
    arguments["query"] = "x" * (CAP - len(ledger.canonical(arguments).encode("utf-8")))
    assert len(ledger.canonical(arguments).encode("utf-8")) == CAP
    call(server_for(Surface(workflow_root=tmp_path / "workflows"), monkeypatch), "g6_find", arguments)
    assert reached == [(arguments["query"], 5)]
