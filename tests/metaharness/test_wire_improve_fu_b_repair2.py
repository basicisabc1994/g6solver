"""Repair 2: bound wire data before use and withhold uncertain approval credit."""
import asyncio
import json
import os
from pathlib import Path

import pytest

from g6.core.agent_guidance import GUIDANCE_FIELDS
from g6.core.ledger import ChainLedger, canonical
from g6.core.reliability_envelope import ReliabilityEnvelope
from g6.invariants import check_envelope
from g6.metaharness import credit_ledger, level2, monitor
from g6.metaharness.surface import Surface
from tests.metaharness import _rig as rig
from tests._review_wimprover2 import test_credit as credit_rig
from tests._review_wimprover2.test_malformed import request, server_for


CAP = 1_048_576
MARKER = "WITHHELD_REPAIR2_"
HUGE = MARKER * 70_000
approved = credit_rig.approved


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", "metaharness")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setenv("FASTMCP_CHECK_FOR_UPDATES", "off")
    monkeypatch.setenv("FASTMCP_ENV_FILE", os.devnull)
    monkeypatch.delenv("G6_METAHARNESS", raising=False)


def bounded(reply):
    assert check_envelope(reply) == []
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["code"] == reply["warning_card"]["code"] == "G6_E_META_WORKFLOW_INVALID"
    assert reply["measured_bytes"] > reply["cap_bytes"] == CAP
    assert MARKER not in canonical(reply)
    assert len(canonical(reply).encode("utf-8")) < CAP
    assert reply["evidence"] == []
    # LEAD NOTE 2026-12-09 (wimp-fu-b repair 2, own tests): MCP replies also carry agent-guidance fields
    # (e.g. the repair block). The allowed key set is the documented envelope schema: the production
    # agent-guidance field list, the standard envelope fields and the boundary's own fields. Nothing else.
    assert set(reply) <= set(GUIDANCE_FIELDS) | set(ReliabilityEnvelope.model_fields) | {
        "code", "message", "next_action", "measured_bytes", "cap_bytes"}


def surface_for(tmp_path):
    workflow, _ = rig.build(7)
    surface = Surface({"arith": {"workflow": workflow, "workspace": tmp_path / "runs"}},
                      workflow_root=tmp_path / "workflows")
    assert surface.harness("arith").confirm("Ada")["code"] == "G6_E_META_CONFIRMED"
    return surface


@pytest.mark.parametrize("field", ["unknown", "routing", "proposer", "hints"])
def test_each_proposal_argument_is_withheld(tmp_path, field):
    surface = surface_for(tmp_path)
    args = {"workflow": "arith"}
    profile = {"prompt": "CAREFUL"}
    if field == "unknown":
        profile[HUGE] = True
    elif field == "routing":
        profile["routing"] = {"answer": HUGE}
    elif field == "hints":
        profile["hints"] = [HUGE]
    else:
        args["proposer"] = HUGE
    args["profile_json"] = json.dumps(profile)
    bounded(request(surface, "metaharness_propose", args))


def test_raw_invalid_json_is_bounded_before_decoder(tmp_path):
    # Removing the MCP wrapper must fail this: the decoder's own refusal has no byte count.
    bounded(request(surface_for(tmp_path), "metaharness_propose",
                    {"workflow": "arith", "profile_json": HUGE + "{"}))


@pytest.mark.parametrize("route", ["mcp", "cli"])
@pytest.mark.parametrize("kind", ["name", "saved-workflow", "evidence", "exception"])
def test_outbound_field_kinds_withheld(tmp_path, monkeypatch, capsys, route, kind):
    surface = surface_for(tmp_path)
    name = "arith"
    if kind == "name":
        name = HUGE
    elif kind == "saved-workflow":
        folder = surface.workflow_root / "saved"
        folder.mkdir(parents=True)
        (folder / "workflow.json").write_text(json.dumps({HUGE: True}), encoding="utf-8")
        name = "saved"
    elif kind == "evidence":
        mh = surface.harness(name)
        ChainLedger(mh.workspace / "ledger.jsonl").append("evaluation", "oversized", {"evidence": HUGE})
    else:
        # A runtime failure during discovery supplies exception text to inspect on both surfaces.
        def failed_load():
            raise ValueError(HUGE)
        monkeypatch.setattr(surface, "_load", failed_load)
    if route == "mcp":
        bounded(request(surface, "metaharness_inspect", {"workflow": name}))
    else:
        import g6.cli
        monkeypatch.setattr("g6.metaharness.surface.Surface", lambda: surface)
        g6.cli._main(["workflow", "inspect", name])
        bounded(json.loads(capsys.readouterr().out))


def test_strategy_exception_is_withheld(tmp_path):
    class ErrorStrategy:
        name = "error"

        def propose(self, view, runner):
            raise ValueError(HUGE)

    surface = surface_for(tmp_path)
    surface._config["arith"]["strategy"] = ErrorStrategy()
    bounded(request(surface, "metaharness_propose", {"workflow": "arith"}))


@pytest.mark.parametrize("route", ["mcp", "cli"])
@pytest.mark.parametrize("field", ["message", "warning_card", "evidence", "request_id", "run_id",
                                   "workflow", "evaluations", "recommended_next_steps"])
def test_each_reply_field_is_bounded(tmp_path, monkeypatch, capsys, route, field):
    from g6.metaharness.api import _envelope

    surface = surface_for(tmp_path)
    mh = surface.harness("arith")
    reply = _envelope("qualified-draft", "G6_E_META_INSPECT", "inspection")
    reply[field] = HUGE
    monkeypatch.setattr(mh, "inspect", lambda: reply)
    if route == "mcp":
        bounded(request(surface, "metaharness_inspect", {"workflow": "arith"}))
    else:
        import g6.cli
        monkeypatch.setattr("g6.metaharness.surface.Surface", lambda: surface)
        g6.cli._main(["workflow", "inspect", "arith"])
        bounded(json.loads(capsys.readouterr().out))


def test_aggregate_reply_cannot_bypass_cap_with_small_fields(tmp_path, monkeypatch):
    from g6.metaharness.api import _envelope

    surface = surface_for(tmp_path)
    reply = _envelope("qualified-draft", "G6_E_META_INSPECT", "inspection",
                      first=HUGE[:600_000], second=HUGE[:600_000])
    monkeypatch.setattr(surface.harness("arith"), "inspect", lambda: reply)
    bounded(request(surface, "metaharness_inspect", {"workflow": "arith"}))


@pytest.mark.parametrize("asynchronous", [False, True])
def test_mcp_adapter_gates_before_handler_and_bounds_output(asynchronous):
    from g6.metaharness.surface import wire_tool

    def handler(value):
        # An oversized input must never reach validation or any side effect.
        assert value != HUGE
        from g6.metaharness.api import _envelope
        return _envelope("qualified-draft", "G6_E_META_INSPECT", "inspection", retained=HUGE)

    if asynchronous:
        async def async_handler(value):
            return handler(value)
        guarded = wire_tool(async_handler)
        bounded(asyncio.run(guarded(HUGE)))
        bounded(asyncio.run(guarded("small")))
    else:
        guarded = wire_tool(handler)
        bounded(guarded(HUGE))
        bounded(guarded("small"))


def test_registered_metaharness_boundary_inventory(tmp_path):
    # Enumerate production registrations, including future tools. No parallel maintained name list.
    from types import SimpleNamespace

    from fastmcp import Client
    from mcp.types import Implementation
    from g6.mcp.cloud_consent import request_grant
    from g6.metaharness import surface as surface_module

    # LEAD NOTE 2026-12-09 (wimp-fu-b repair 2, own tests): an unnamed, ungranted client gets the cloud-consent
    # middleware's withheld reply on every tool, so the boundary reply never reached bounded(). Name the client
    # and grant its sources exactly as request() does, so every tool and string argument reaches the boundary.
    class Dialog:
        async def elicit_form(self, **kwargs):
            return SimpleNamespace(action="accept", content={"value": "Review fixture person"})

    async def inventory():
        for source in ("workflows", "component_data", "model_inputs", "jobs"):
            grant = await request_grant(SimpleNamespace(session=Dialog(), request_id="repair2-inventory"),
                                        source, "openai:codex")
            assert grant["status"] == "granted"
        async with Client(server_for(surface_for(tmp_path)),
                          client_info=Implementation(name="codex", version="repair2")) as client:
            tools = [tool for tool in await client.list_tools() if tool.name.startswith("metaharness_")]
            assert tools
            for tool in tools:
                properties = tool.inputSchema["properties"]
                args = {key: (0 if spec.get("type") == "integer" else "unused")
                        for key, spec in properties.items()}
                for key, spec in properties.items():
                    if spec.get("type") != "string":
                        continue
                    result = await client.call_tool(tool.name, {**args, key: HUGE}, raise_on_error=False)
                    assert not result.is_error, (tool.name, key)
                    bounded(result.data if isinstance(result.data, dict) else result.structured_content)

    asyncio.run(inventory())
    # Output routing is also required, including jobs and consent-only handlers.
    # A registration without the wrapper is observable even if it rejects every input.
    import ast
    source = Path(__file__).resolve().parents[2] / "src" / "g6" / "mcp" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    handlers = [node for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name.startswith("metaharness_")]
    assert handlers
    assert all(any(isinstance(dec, ast.Name) and dec.id == "wire_tool" for dec in node.decorator_list)
               for node in handlers), "every registered metaharness handler must use the surface wire boundary"
    assert callable(surface_module.wire_tool)


@pytest.mark.parametrize("damage", ["missing", "unreadable", "non-object"])
def test_unknown_history_blocks_demotion_and_credit(approved, monkeypatch, damage):
    surface = approved[0]
    mh = surface.harness("arith")
    assert level2.credit(mh)["careful"]["approved"] == 1
    path, _ = credit_ledger.paths(mh.workspace)
    if damage == "missing":
        path.unlink()
    elif damage == "non-object":
        path.write_text("null\n", encoding="utf-8")
    else:
        read_bytes = Path.read_bytes

        def unreadable(target):
            if target == path:
                raise PermissionError("synthetic unreadable credit history")
            return read_bytes(target)
        monkeypatch.setattr(Path, "read_bytes", unreadable)
    for index in range(monitor.pairs_to_detect(1.0, mh.workflow.policy.demote_alpha) + 1):
        mh.ledger.append("run", f"repair2-drift-{index}", {
            "workflow_digest": mh.workflow.digest(), "profile_digest": mh.store.versions()[1]["profile_digest"],
            "purpose": "audit", "completion_state": "qualified-draft", "head_version": 1, "difference": 1.0,
        })
    before = mh.store.versions()
    reply = mh.monitor()
    assert check_envelope(reply) == []
    assert reply["code"] == "G6_E_META_WORKFLOW_INVALID"
    assert mh.store.versions() == before
    assert level2.credit(mh)["careful"]["approved"] == 0
    if damage == "missing":
        assert not path.exists()
