"""Fresh retained-row refusals expose zero rows and never evaluate the candidate."""
import asyncio
import json
import os

import jsonschema
import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core.ledger import ChainLedger, LedgerError
from g6.invariants import check_envelope
from g6.metaharness.surface import Surface
from tests.metaharness import _rig as rig

CAP = 1_048_576


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch, no_real_host_program, declared_mcp_grants):
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "G6_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, "C:" + chr(92) + "nonexistent" + chr(92) + "g6-no-host.exe")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setenv("G6_MCP_SENSITIVE", "metaharness")
    monkeypatch.setenv("FASTMCP_CHECK_FOR_UPDATES", "off")
    monkeypatch.setenv("FASTMCP_ENV_FILE", os.devnull)
    monkeypatch.delenv("G6_METAHARNESS", raising=False)


def request(surface, tool, arguments):
    from g6.mcp import build_server

    server = build_server(surface)

    async def call():
        schema = (await server.get_tool(tool)).output_schema
        async with Client(server, client_info=Implementation(name="codex", version="fixture")) as client:
            result = await client.call_tool(tool, arguments, raise_on_error=False)
        assert not result.is_error, result.content
        reply = result.structured_content
        if schema:
            jsonschema.validate(reply, schema)
        return reply["result"] if "completion_state" not in reply and "result" in reply else reply

    return asyncio.run(call())


def fresh_candidate(tmp_path, *, oversized):
    workflow, stub = rig.build(7)
    surface = Surface({"arith": {"workflow": workflow, "workspace": tmp_path / "workspace"}},
                      workflow_root=tmp_path / "workflows")
    mh = surface.harness("arith")
    assert mh.confirm("Fixture person")["code"] == "G6_E_META_CONFIRMED"
    proposed = request(surface, "metaharness_propose", {
        "workflow": "arith", "profile_json": json.dumps({
            "routing": {"answer": "local"}, "prompt": "CAREFUL: add the two numbers digit by digit."})})
    assert proposed["code"] == "G6_E_META_PROPOSED"
    proposal = proposed["proposal_digest"]
    path = mh.workspace / "ledger.jsonl"
    if oversized:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        path.unlink()
        chain = ChainLedger(path)
        changed = False
        for row in rows:
            if row["kind"] == "candidate" and row["id"] == proposal:
                row["body"]["retained_metadata"] = "Z" * (CAP + 1)
                changed = True
            chain.append(row["kind"], row["id"], row["body"])
        assert changed
    return Surface(surface._config, workflow_root=surface.workflow_root), proposal, path, stub


def refused(reply):
    assert check_envelope(reply) == []
    assert {"completion_state", "warning_card", "evidence", "request_id", "run_id"} <= reply.keys()
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["code"] == reply["warning_card"]["code"] == "G6_E_META_WORKFLOW_INVALID"
    assert reply["request_id"] and reply["run_id"]
    assert reply["evidence"] == []


def test_fresh_oversized_candidate_exposes_zero_evaluation_rows(tmp_path):
    # Returning None for a refused ledger must fail this unchanged rows idiom.
    fresh, _, path, stub = fresh_candidate(tmp_path, oversized=True)
    before, calls = path.read_bytes(), stub.calls
    refused(request(fresh, "metaharness_inspect", {"workflow": "arith"}))
    ledger = fresh.harness("arith").ledger
    assert ledger.rows("evaluation") == []
    # An empty read view must not become a replacement writable ledger.
    with pytest.raises(LedgerError):
        ledger.append("evaluation", "must-not-write", {})
    assert ledger.rows() == []
    assert path.read_bytes() == before
    assert stub.calls == calls


def test_fresh_oversized_candidate_mcp_evaluate_is_withheld(tmp_path):
    # A valid refusal alone is insufficient: neither execution nor a row may occur.
    fresh, proposal, path, stub = fresh_candidate(tmp_path, oversized=True)
    before, calls = path.read_bytes(), stub.calls
    reply = request(fresh, "metaharness_evaluate", {"workflow": "arith", "proposal_digest": proposal})
    refused(reply)
    assert reply["measured_bytes"] == max(map(len, before.splitlines(keepends=True))) > CAP
    assert reply["cap_bytes"] == CAP
    assert path.read_bytes() == before
    assert stub.calls == calls
    assert fresh.harness("arith").ledger.rows("evaluation") == []


def test_fresh_ordinary_candidate_mcp_evaluates_normally(tmp_path):
    # Replacing all ledgers with an empty view would break this control.
    fresh, proposal, path, stub = fresh_candidate(tmp_path, oversized=False)
    before, calls = path.read_bytes(), stub.calls
    assert fresh.harness("arith").ledger.rows("evaluation") == []
    reply = request(fresh, "metaharness_evaluate", {"workflow": "arith", "proposal_digest": proposal})
    assert check_envelope(reply) == []
    assert reply["completion_state"] == "qualified-draft"
    assert reply["code"] == "G6_E_META_EVALUATED"
    rows = fresh.harness("arith").ledger.rows("evaluation")
    assert len(rows) == 1
    assert rows[0]["report_digest"] == reply["report_digest"]
    assert path.read_bytes().startswith(before) and len(path.read_bytes()) > len(before)
    assert stub.calls > calls
