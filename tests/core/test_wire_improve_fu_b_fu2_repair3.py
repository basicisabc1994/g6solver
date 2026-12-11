"""Repair 3 exercises the real MCP validation and middleware boundaries."""
import asyncio
import os
from contextlib import contextmanager

import jsonschema
import pytest
from fastmcp import Client
from fastmcp.server.middleware import Middleware
from mcp.types import Implementation

from g6.core import ledger
from g6.invariants import check_envelope
from g6.metaharness.surface import Surface
from tests.core.test_wire_improve_fu_b_fu2_repair2 import CAP, server_for

MARKER = "PRIVATE_REPAIR_DETAIL"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for name, folder in (("G6_HOME", "state"), ("CLAUDE_CONFIG_DIR", "claude"), ("CODEX_HOME", "codex")):
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setenv("G6_MCP_SENSITIVE", "metaharness")
    monkeypatch.setenv("FASTMCP_CHECK_FOR_UPDATES", "off")
    monkeypatch.setenv("FASTMCP_ENV_FILE", os.devnull)
    monkeypatch.delenv("G6_METAHARNESS", raising=False)


def call(server, name="g6_help", arguments=None):
    async def flow():
        async with Client(server, client_info=Implementation(name="codex", version="repair3")) as client:
            schema = next(tool.outputSchema for tool in await client.list_tools() if tool.name == name)
            result = await asyncio.wait_for(client.call_tool(name, arguments or {}, raise_on_error=False), 4)
            return result, schema
    return asyncio.run(flow())


def refusal(result, schema):
    assert not result.is_error, "infrastructure failure became a framework input error"
    data = result.structured_content
    assert isinstance(data, dict)
    if schema:
        jsonschema.validate(data, schema)
    reply = data["result"] if "completion_state" not in data and isinstance(data.get("result"), dict) else data
    assert check_envelope(reply) == []
    assert {"completion_state", "warning_card", "evidence", "request_id", "run_id"} <= reply.keys()
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["request_id"] and reply["run_id"]
    assert reply["code"] == reply["warning_card"]["code"] == "G6_E_META_WORKFLOW_INVALID"
    assert len(ledger.canonical(data).encode("utf-8")) <= CAP
    text = "".join(item.text for item in result.content if hasattr(item, "text"))
    assert len(text.encode("utf-8")) <= CAP
    assert MARKER not in text + ledger.canonical(data)
    assert "Invalid tool call" not in text


def failure():
    error = RuntimeError(MARKER * 70_000)
    error.data = {"private": [MARKER]}
    return error


@pytest.mark.parametrize("phase", ["clock", "frame"])
def test_observer_failure_has_full_measured_envelope(tmp_path, monkeypatch, phase):
    from g6.mcp import workflow
    from g6.metaharness import surface

    reached, measured = [], []
    boundary = surface.wire_boundary

    def measure(value):
        if isinstance(value, dict) and value.get("completion_state") == "blocked-escalated":
            measured.append(True)
        return boundary(value)

    def failed(*args, **kwargs):
        reached.append(True)
        raise failure()

    monkeypatch.setattr(surface, "wire_boundary", measure)
    if phase == "clock":
        monkeypatch.setattr(workflow, "now", failed)
        name, arguments = "g6_help", {}
    else:
        @contextmanager
        def frame(*args, **kwargs):
            failed()
            yield
        monkeypatch.setattr(workflow, "_frame_entry", frame)
        name, arguments = "g6_review_patch", {"repo": "synthetic-repository", "task": "synthetic-task"}
    server = server_for(Surface(workflow_root=tmp_path / "workflows"), monkeypatch)
    refusal(*call(server, name, arguments))
    assert reached and measured


@pytest.mark.parametrize("location", ["before-consent", "after-consent"])
@pytest.mark.parametrize("kind", ["sync", "async"])
def test_other_middleware_failure_has_full_envelope(tmp_path, monkeypatch, location, kind):
    server = server_for(Surface(workflow_root=tmp_path / "workflows"), monkeypatch)
    reached = []

    def fail():
        reached.append(True)
        raise failure()

    class Failing(Middleware):
        async def on_call_tool(self, context, call_next):
            if kind == "sync":
                return fail()
            await asyncio.sleep(0)
            fail()

    index = next(i for i, middleware in enumerate(server.middleware)
                 if type(middleware).__name__ == "ConsentEgress")
    server.middleware.insert(index + (location == "after-consent"), Failing())
    refusal(*call(server))
    assert reached


@pytest.mark.parametrize("permanent", [False, True])
def test_transport_setup_failure_is_measured_and_masked(tmp_path, monkeypatch, permanent):
    from g6.mcp import consent_transport
    from g6.metaharness import surface

    events = []
    boundary, install = surface.wire_boundary, consent_transport.install

    def measure(value):
        events.append("egress" if isinstance(value, dict) and "completion_state" in value else "ingress")
        return boundary(value)

    def failed(session):
        events.append("install")
        if permanent or events.count("install") == 1:
            raise failure()
        return install(session)

    monkeypatch.setattr(surface, "wire_boundary", measure)
    monkeypatch.setattr(consent_transport, "install", failed)
    server = server_for(Surface(workflow_root=tmp_path / "workflows"), monkeypatch)
    refusal(*call(server))
    assert events[0] == "ingress"
    assert "install" in events and "egress" in events


@pytest.mark.parametrize("name,arguments", [
    ("g6_find", {"query": {"wrong": [[]]}}),
    ("g6_find", {"query": [{"wrong": []}]}),
    ("metaharness_job", {"job_id": {"wrong": []}}),
    ("metaharness_job", {"job_id": [{"wrong": []}]}),
])
def test_wrong_typed_argument_keeps_framework_answer(tmp_path, monkeypatch, name, arguments):
    server = server_for(Surface(workflow_root=tmp_path / "workflows"), monkeypatch)
    result, _ = call(server, name, arguments)
    assert result.is_error
    assert result.structured_content is None
    assert "Invalid tool call" in str(result.content)


def test_registration_alias_measures_caller_arguments(tmp_path, monkeypatch, declared_mcp_grants):
    from g6.metaharness import surface

    sizes, reached = [], []
    boundary = surface.wire_boundary

    def measure(value):
        if isinstance(value, dict) and "query" in value:
            sizes.append(len(ledger.canonical(value).encode("utf-8")))
        return boundary(value)

    monkeypatch.setattr(surface, "wire_boundary", measure)
    server = server_for(Surface(workflow_root=tmp_path / "workflows"), monkeypatch)

    @server.tool(name="repair_alias")
    def original_handler(query: str, limit: int = 5) -> dict:
        """Echo the alias call for the size test."""
        reached.append(limit)
        return {"ok": True}

    arguments = {"query": ""}
    arguments["query"] = "Q" * (CAP - len(ledger.canonical(arguments).encode("utf-8")))
    call(server, "repair_alias", arguments)
    assert reached == [5], "alias remeasured framework defaults"
    assert sizes and set(sizes) == {CAP}
