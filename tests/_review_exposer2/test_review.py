"""Review 2: production imports come from run_snapshot.py's named git archive."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time

import pytest
from pydantic import BaseModel, TypeAdapter

ROOT = Path(__file__).resolve().parents[2]
REAL_CONNECT = socket.socket.connect


def solver(output):
    from g6.core.registry import get_registry
    return get_registry().invoke("solver", "solve", {
        "goal": "What is 2 + 2?", "step_outputs": {"code_construction": output}}).unwrap()


def step(reply):
    return next(s["output"] for s in reply["steps"] if s["step_name"] == "code_construction")


class LaterLabel(BaseModel):
    completion_state: str = "verified"
    reliability_label: str = "verified"


def test_solver_model_serialized_after_door_has_no_verified():
    import g6
    reply = g6.invoke("solver", "solve", {"goal": "What is 2 + 2?", "step_outputs": {
        "code_construction": {"answer": "4", "assessment": LaterLabel()}}})
    wire = json.loads(TypeAdapter(dict).dump_json(reply))
    assert step(wire["result"])["assessment"]["completion_state"] != "verified", wire


@pytest.mark.parametrize("field,value", [("label", "verified"), ("status", "verified_ready"),
                                       ("verified", True)])
def test_solver_other_json_labels_are_capped_at_door(field, value):
    import g6
    from g6.core.door import state_of
    supplied = {"answer": "4", "assessment": {field: value}}
    # Raw registry output is explicitly unchecked. It is the door that must hold these aliases.
    assert step(solver(supplied))["assessment"][field] == value
    reply = g6.invoke("solver", "solve", {"goal": "What is 2 + 2?", "step_outputs": {
        "code_construction": supplied}})
    actual = step(reply["result"])["assessment"][field]
    assert not (actual is True or state_of(actual) == "verified"), (field, actual)
    assert supplied["assessment"][field] == value


def test_door_caps_original_labels_and_other_json_labels():
    import g6
    supplied = {"answer": "4", "completion_state": "verified", "label": "verified",
                "status": "verified_ready", "verified": True}
    reply = g6.invoke("solver", "solve", {"goal": "What is 2 + 2?", "step_outputs": {
        "code_construction": supplied}})
    actual = step(reply["result"])
    assert actual["label"] != "verified" and actual["status"] != "verified_ready"
    assert actual["verified"] is False
    assert actual.get("original_completion_state") != "verified"
    assert supplied["completion_state"] == "verified" and supplied["verified"] is True


def test_mcp_invoke_reply_caps_json_labels():
    from g6.mcp import invoke_reply
    params = {"goal": "What is 2 + 2?", "step_outputs": {"code_construction": {
        "answer": "4", "completion_state": "verified", "assessment": {
            "label": "verified", "status": "verified_ready", "verified": True}}}}
    reply = invoke_reply("solver", "solve", json.dumps(params))
    actual = step(reply["result"])
    assert actual["completion_state"] == "qualified-draft", reply
    assert actual.get("original_completion_state") != "verified", reply
    assert actual["assessment"] == {"label": "qualified-draft", "status": "qualified-draft", "verified": False}, reply


@pytest.mark.parametrize("component,code,want", [
    ("action_gating", "G6_E_GATE_TOKEN_LEDGER_BUSY", "retry"),
    ("abstraction", "G6_E_ABSTRACTION_NOT_TIGHTENED", "person")])
def test_runtime_refusal_resolver_knows_new_code(component, code, want):
    from g6.core.refusals import resolve
    refusal = resolve(code, component)
    assert refusal.declared and refusal.fix_by == want, refusal


def setup_token(monkeypatch, tmp_path):
    from g6.action_gating import native_ops, token_ops
    from g6.action_gating.token_store import ActionGatingStore
    store = ActionGatingStore(str(tmp_path / "ledger.db"))
    monkeypatch.setattr(native_ops, "_STORE", store)
    args = {"checkpoint": str(ROOT)}
    issued = token_ops.token_infer("action_gating", "issue_gate_token", token_ops.GateTokenInput(
        op_name="write_file", args=args)).unwrap()
    assert issued["authorized"], issued
    token = token_ops.GateTokenInput(op_name="write_file", args=args, gate_token=issued["gate_token"],
                                    global_safety_approved=True, audit_available=True)
    return native_ops, token_ops, store, token


def consume(ops, token):
    return ops.token_infer("action_gating", "consume_gate_token", token).unwrap()


def test_real_sqlite_busy_is_retry_then_one_success(monkeypatch, tmp_path):
    _, ops, store, token = setup_token(monkeypatch, tmp_path)
    store._conn.execute("PRAGMA busy_timeout=60")
    writer = sqlite3.connect(store._db_path)
    writer.execute("BEGIN IMMEDIATE")
    try:
        busy = consume(ops, token)
    finally:
        writer.rollback()
        writer.close()
    assert busy["completion_state"] == "blocked-escalated", busy
    assert busy["warning_card"]["code"] == "G6_E_GATE_TOKEN_LEDGER_BUSY", busy
    assert store.load_gate_authorization(token.gate_token)["consumed_at"] is None
    assert consume(ops, token)["completion_state"] == "qualified-draft"
    assert consume(ops, token)["warning_card"]["code"] == "G6_E_GATE_TOKEN_INVALID"


def test_lock_released_after_transaction_exception(monkeypatch, tmp_path):
    _, ops, store, token = setup_token(monkeypatch, tmp_path)
    store._conn.execute("CREATE TRIGGER reject_consume BEFORE UPDATE ON action_gate_policy_decisions "
                        "BEGIN SELECT RAISE(ABORT, 'injected constraint failure'); END")
    store._conn.commit()
    refused = consume(ops, token)
    assert refused["completion_state"] == "blocked-escalated"
    store._conn.execute("DROP TRIGGER reject_consume")
    store._conn.commit()
    with ThreadPoolExecutor(max_workers=1) as pool:
        assert pool.submit(consume, ops, token).result(timeout=8)["completion_state"] == "qualified-draft"


def test_two_processes_open_connection_before_racing_one_token(monkeypatch, tmp_path):
    _, _, store, token = setup_token(monkeypatch, tmp_path)
    workers = []
    try:
        for index in range(2):
            workers.append(subprocess.Popen([sys.executable, str(Path(__file__).with_name("token_worker.py")),
                store._db_path, token.model_dump_json(), str(tmp_path), str(index)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=dict(os.environ)))
        deadline = time.monotonic() + 25
        while not all((tmp_path / f"ready_{i}").exists() for i in range(2)):
            assert time.monotonic() < deadline, "workers failed to open ledger before race"
            assert all(p.poll() is None for p in workers), [p.communicate() for p in workers]
            time.sleep(0.02)
        (tmp_path / "go").write_text("race", encoding="utf-8")
        replies = []
        for process in workers:
            out, err = process.communicate(timeout=25)
            assert process.returncode == 0, (out, err)
            replies.append(json.loads(out))
        assert sum(r["completion_state"] == "qualified-draft" for r in replies) == 1, replies
        losers = [r for r in replies if r["completion_state"] != "qualified-draft"]
        assert len(losers) == 1 and losers[0]["warning_card"]["code"] == "G6_E_GATE_TOKEN_INVALID", replies
        assert "already been consumed" in losers[0]["error"]["message"], replies
    finally:
        for process in workers:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=10)


def setup_abstraction(monkeypatch):
    from g6.abstraction import ConcreteDomain, Library
    from g6.abstraction import server
    order = [(7 * i) % 40 for i in range(40)]
    domain = ConcreteDomain.from_rows(
        [{"x": k / 39, "score": -(k / 39 - 0.3) ** 2} for k in order],
        objective="score", maximise=True,
        param_spec={"x": {"kind": "float", "low": 0.0, "high": 1.0}}, name="toy")
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {"toy": domain})
    return server, domain


def call_server(server, name, *args, **kwargs):
    fn = getattr(server, name)
    return json.loads(getattr(fn, "fn", fn)(*args, **kwargs))


def test_not_tightened_preserves_current_entry_and_reports_no_change(monkeypatch):
    server, _ = setup_abstraction(monkeypatch)
    original = call_server(server, "evaluate_abstraction", json.dumps({
        "kind": "quotient", "radius": 0.1, "lipschitz": 0}), domain="toy", budget=20)
    current = server._library.get(original["entry_id"])
    before = current.to_dict()
    reply = call_server(server, "tighten_abstraction", original["entry_id"], budget=20)
    assert reply["new_entry"] is None and reply["tightening"]["tightened"] is False, reply
    assert server._library.get(original["entry_id"]).to_dict() == before
    expected = "qualified-draft" if before["status"] in {"checked", "provisional"} else "blocked-escalated"
    assert reply["completion_state"] == expected, reply
    assert reply["warning_card"]["code"] == "G6_E_ABSTRACTION_NOT_TIGHTENED", reply


def test_abstraction_envelope_does_not_overwrite_entry_evidence(monkeypatch):
    server, _ = setup_abstraction(monkeypatch)
    reply = call_server(server, "evaluate_abstraction", json.dumps({
        "kind": "quotient", "radius": 0.1, "lipschitz": 2}), domain="toy", budget=20)
    original = json.loads(json.dumps(server._library.get(reply["entry_id"]).to_dict(), default=str))
    assert all(reply[k] == v for k, v in original.items()), (original, reply)


def run_async(monkeypatch, awaitable):
    # Windows asyncio's own loopback socket pair is infrastructure, not task network I/O.
    with monkeypatch.context() as patch:
        patch.setattr(socket.socket, "connect", REAL_CONNECT)
        loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(awaitable)
    finally:
        loop.close()


def test_mcp_g6_invoke_caps_all_json_labels(monkeypatch, declared_mcp_grants):
    from fastmcp import Client, FastMCP
    from g6.mcp import build_server
    if not hasattr(FastMCP, "get_tools"):
        pytest.skip("Installed FastMCP 3.4.2 has no get_tools; pyproject requires >=2.14,<3")
    async def call():
        async with Client(build_server()) as client:
            reply = await client.call_tool("g6_invoke", {"component": "solver", "op": "solve",
                "params_json": json.dumps({"goal": "What is 2 + 2?", "step_outputs": {
                    "code_construction": {"answer": "4", "completion_state": "verified",
                        "assessment": {"label": "verified", "verified": True}}}})})
            return reply.data if isinstance(reply.data, dict) else reply.structured_content
    reply = run_async(monkeypatch, call())
    actual = step(reply["result"])
    assert actual["assessment"] == {"label": "qualified-draft", "verified": False}, reply
    assert actual.get("original_completion_state") != "verified", reply


def test_mcp_selector_tells_agent_to_retry_busy_ledger(monkeypatch):
    # Register the unchanged production g6_select on the SDK's in-memory MCP server.
    # This avoids the unrelated FastMCP-3 full-server listing incompatibility.
    from mcp.server.fastmcp import FastMCP
    from g6.mcp.selector import register
    server = FastMCP("review-selector")
    register(server)
    blocks = run_async(monkeypatch, server.call_tool("g6_select", {
        "task": "Consume the gate token once", "phase": "stuck", "rerank": "lexical",
        "last_outcome": "G6_E_GATE_TOKEN_LEDGER_BUSY"}))
    if isinstance(blocks, tuple):
        blocks = blocks[0]
    reply = json.loads(next(b.text for b in blocks if hasattr(b, "text")))
    assert reply["remedy"]["fix_by"] == "retry", (reply["remedy"], reply["next"])
    assert reply["next"]["tell_person"] is False, reply["next"]


def test_not_tightened_does_not_reaffirm_now_unsound_entry(monkeypatch):
    server, _ = setup_abstraction(monkeypatch)
    original = call_server(server, "evaluate_abstraction", json.dumps({
        "kind": "quotient", "radius": 0.1, "lipschitz": 2}), domain="toy", budget=20)
    assert original["status"] in {"checked", "provisional"}, original
    added = call_server(server, "record_evaluation", "toy", json.dumps({"x": 0.05}), 100.0)
    assert "recorded_index" in added, added
    # Dispatch the real registered MCP tool; no substitute tightening function.
    blocks = run_async(monkeypatch, server.mcp.call_tool("tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20}))
    if isinstance(blocks, tuple):
        blocks = blocks[0]
    reply = json.loads(next(b.text for b in blocks if hasattr(b, "text")))
    assert reply["tightening"]["tightened"] is False, reply
    assert "not sound" in reply["tightening"]["note"], reply
    fresh = call_server(server, "revalidate", original["entry_id"], budget=20)
    assert fresh["new_entry"]["status"] == "rejected", fresh
    assert fresh["completion_state"] == "blocked-escalated", fresh
    assert reply.get("completion_state") == "blocked-escalated", (
        reply.get("completion_state"), reply["tightening"]["note"], reply.get("evidence"))
