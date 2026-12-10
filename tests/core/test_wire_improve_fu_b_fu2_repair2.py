"""Repair 2: retained bytes, middleware failures and caller-sized MCP admission."""
import asyncio
import os

import jsonschema
import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core import ledger
from g6.invariants import check_envelope
from g6.metaharness.surface import Surface
from tests.metaharness import _rig as rig

CAP = 1_048_576


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch, declared_mcp_grants):
    for name, folder in (("G6_HOME", "state"), ("CLAUDE_CONFIG_DIR", "claude"), ("CODEX_HOME", "codex")):
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setenv("G6_MCP_SENSITIVE", "metaharness")
    monkeypatch.setenv("FASTMCP_CHECK_FOR_UPDATES", "off")
    monkeypatch.setenv("FASTMCP_ENV_FILE", os.devnull)
    monkeypatch.delenv("G6_METAHARNESS", raising=False)


def server_for(surface, monkeypatch):
    import importlib.metadata
    from g6.mcp import build_server, families

    if importlib.metadata.version("fastmcp").startswith("3."):
        monkeypatch.setattr(families, "install", lambda server, registered: None)
    return build_server(surface)


def call(server, name, arguments, **client_options):
    async def flow():
        async with Client(server, client_info=Implementation(name="codex", version="repair2"),
                          **client_options) as client:
            schema = next(tool.outputSchema for tool in await client.list_tools() if tool.name == name)
            result = await client.call_tool(name, arguments, raise_on_error=False)
            assert not result.is_error, result.content
            if schema:
                jsonschema.validate(result.structured_content, schema)
            value = result.structured_content
            return value["result"] if "completion_state" not in value and isinstance(value.get("result"), dict) else value
    return asyncio.run(flow())


def refused(reply):
    assert check_envelope(reply) == []
    assert {"completion_state", "warning_card", "evidence", "request_id", "run_id"} <= reply.keys()
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["code"] == reply["warning_card"]["code"] == "G6_E_META_WORKFLOW_INVALID"
    assert reply["request_id"] and reply["run_id"]
    assert len(ledger.canonical(reply).encode("utf-8")) <= CAP


# Lead note 2026-12-11: F1 needs the certificate-bound core ledger reader. The
# whole F1 change (core/ledger.py, metaharness/store.py, metaharness/api.py) is
# held in the 0.5.0 issuance batch as entry bound_hunks_wimpfubfu2_r2.patch and
# must be applied before 0.5.0 ships; this node is a strict xfail until then.
@pytest.mark.xfail(strict=True, reason="F1 held for 0.5.0 issuance: bound_hunks_wimpfubfu2_r2.patch "
                   "(core/ledger.py + metaharness/store.py + metaharness/api.py), must apply before 0.5.0 ships")
@pytest.mark.parametrize("warm", [False, True], ids=["fresh", "held"])
def test_growth_at_real_consumer_is_bounded_before_decode(tmp_path, monkeypatch, warm):
    workflow, _ = rig.build(7)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    path = workspace / "ledger.jsonl"
    ledger.ChainLedger(path).append("evaluation", "safe", {})
    surface = Surface({"arith": {"workflow": workflow, "workspace": workspace}},
                      workflow_root=tmp_path / "workflows")
    if warm:
        surface.harness("arith")
    larger = tmp_path / "larger.jsonl"
    larger.write_bytes(path.read_bytes())
    ledger.ChainLedger(larger).append("evaluation", "large", {"ignored": "Z" * (CAP + 1)})
    larger_bytes = larger.read_bytes()
    consumer_name = "_file_head" if warm else "_read"
    consumer = getattr(ledger, consumer_name)
    grew, decoded = [], []
    parser = ledger._parse

    def racing_consumer(target, *args, **kwargs):
        if target == path and not grew:
            grew.append(True)
            path.write_bytes(larger_bytes)
        return consumer(target, *args, **kwargs)

    def observe(text):
        decoded.append(len(text.encode("utf-8")))
        return parser(text)

    monkeypatch.setattr(ledger, consumer_name, racing_consumer)
    monkeypatch.setattr(ledger, "_parse", observe)
    reply = call(server_for(surface, monkeypatch), "metaharness_inspect", {"workflow": "arith"})
    assert grew, "growth must occur at the actual consumer"
    assert all(size <= CAP for size in decoded), "over-cap bytes reached the decoder"
    refused(reply)
    assert reply["measured_bytes"] > reply["cap_bytes"] == CAP


@pytest.mark.parametrize("failure", ["middleware", "client-roots"])
def test_middleware_failure_returns_measured_envelope(tmp_path, monkeypatch, failure):
    from g6.mcp import cloud_consent
    from g6.metaharness import surface as module

    reached, measured = [], []
    marker = "PRIVATE_ROOTS_DETAIL"
    boundary = module.wire_boundary

    def observe(value):
        if isinstance(value, dict) and value.get("completion_state") == "blocked-escalated":
            measured.append(value)
        return boundary(value)

    async def failed(*args, **kwargs):
        reached.append(True)
        raise RuntimeError(marker * 60_000)

    monkeypatch.setattr(module, "wire_boundary", observe)
    options = {}
    if failure == "middleware":
        monkeypatch.setattr(cloud_consent, "client_roots", failed)
    else:
        options["roots"] = failed
    reply = call(server_for(Surface(workflow_root=tmp_path / "workflows"), monkeypatch),
                 "g6_help", {}, **options)
    assert reached
    refused(reply)
    assert measured, "middleware failure bypassed the shared outbound measure"
    assert marker not in ledger.canonical(reply)


@pytest.mark.parametrize("explicit", [False, True], ids=["omitted-default", "explicit-default"])
def test_exact_cap_caller_reaches_find(tmp_path, monkeypatch, declared_mcp_grants, explicit):
    from g6.core import discovery

    reached = []
    monkeypatch.setattr(discovery, "find", lambda *args, **kwargs: reached.append(True) or [])
    arguments = {"query": "", **({"limit": 5} if explicit else {})}
    arguments["query"] = "x" * (CAP - len(ledger.canonical(arguments).encode("utf-8")))
    assert len(ledger.canonical(arguments).encode("utf-8")) == CAP
    call(server_for(Surface(workflow_root=tmp_path / "workflows"), monkeypatch), "g6_find", arguments)
    assert reached, "framework defaults caused refusal of an exact-cap caller request"
