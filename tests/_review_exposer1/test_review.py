"""Adversarial acceptance checks, loaded only with run_snapshot.py's revision."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
from pathlib import Path
import socket
import subprocess
import threading

import pytest


ROOT = Path(__file__).resolve().parents[2]
REAL_SOCKET_CONNECT = socket.socket.connect
TRANSCRIPT = {"question": "Adopt the plan?", "exchanges": [
    {"agent_name": "Ada", "agent_role": "proposer", "round_number": 1, "response": "Adopt the staged plan"},
    {"agent_name": "Bo", "agent_role": "critic", "round_number": 1, "response": "Adopt the staged plan"}]}


def states(value, path="$"):
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ("completion_state", "reliability_label") and item == "verified":
                found.append(path + "." + key)
            found += states(item, path + "." + key)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            found += states(item, f"{path}[{index}]")
    return found


def require_block(name):
    from g6.core.registry import get_registry
    registry = get_registry()
    if registry.get_class(name) is None:
        pytest.skip(f"{name} has no block at this revision")
    return registry


def test_solver_raw_step_output_never_surfaces_verified():
    registry = require_block("solver")
    params = {"goal": "What is 2 + 2?", "step_outputs": {
        "goal_setting": "add two numbers", "code_construction": {"answer": "4", "completion_state": "verified",
        "nested": {"reliability_label": "verified"}},
        "solution_execution": {"log": "ran"}, "solution_evaluation": {"ok": True}}}
    raw = registry.invoke("solver", "solve", params).unwrap()
    assert raw["completion_state"] == "qualified-draft"
    assert states(raw) == [], f"Raw solver state claims: {states(raw)}"


def test_solver_door_holds_nested_step_claims():
    require_block("solver")
    import g6
    reply = g6.invoke("solver", "solve", {"goal": "What is 2 + 2?", "step_outputs": {
        "code_construction": {"answer": "4", "completion_state": "verified"}}})
    assert states(reply) == []


def token_setup(monkeypatch):
    from g6.action_gating import native_ops
    monkeypatch.setattr(native_ops, "_STORE", None)
    monkeypatch.setattr(native_ops, "_TOKENS", {})
    args = {"checkpoint": str(ROOT)}
    return native_ops, args


def test_token_adapter_consumption_never_surfaces_verified(monkeypatch):
    mod = pytest.importorskip("g6.action_gating.token_ops")
    native, args = token_setup(monkeypatch)
    issued = mod.token_infer("action_gating", "issue_gate_token", mod.GateTokenInput(
        op_name="write_file", args=args)).unwrap()
    assert issued["authorized"] is True, issued
    reply = mod.token_infer("action_gating", "consume_gate_token", mod.GateTokenInput(
        op_name="write_file", args=args, gate_token=issued["gate_token"],
        global_safety_approved=True, audit_available=True)).unwrap()
    assert reply["completion_state"] == "qualified-draft", reply
    assert states(reply) == [], f"Token consumption state claims: {states(reply)}; reply={reply}"


def test_native_consumption_never_surfaces_verified(monkeypatch):
    native, args = token_setup(monkeypatch)
    token = native.issue_gate_token(native._backend_action("local", "write_file", args))
    reply = native.execute_backend_op("local", "write_file", args, token.token, True, True)
    assert states(reply) == [], f"Native consumption state claims: {states(reply)}"


def test_token_replay_scope_and_concurrent_consumption(monkeypatch):
    mod = pytest.importorskip("g6.action_gating.token_ops")
    native, args = token_setup(monkeypatch)
    issue = mod.token_infer("action_gating", "issue_gate_token", mod.GateTokenInput(
        op_name="write_file", args=args)).unwrap()
    def consume(**kw):
        return mod.token_infer("action_gating", "consume_gate_token", mod.GateTokenInput(
            op_name="write_file", gate_token=issue["gate_token"], global_safety_approved=True,
            audit_available=True, **kw)).unwrap()
    wrong = consume(args={"checkpoint": str(ROOT), "content": "changed"})
    assert wrong["warning_card"]["code"] == "G6_E_GATE_TOKEN_SCOPE"
    # Force both callers to observe an unconsumed record before either tries the atomic UPDATE.
    store = native._get_store()
    load = store.load_gate_authorization
    barrier = threading.Barrier(2)
    def simultaneous_load(token):
        record = load(token)
        barrier.wait(timeout=10)
        return record
    with monkeypatch.context() as patch:
        patch.setattr(store, "load_gate_authorization", simultaneous_load)
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda _: consume(args=args), range(2)))
    assert sum(r["completion_state"] == "qualified-draft" for r in replies) <= 1, replies
    replay = consume(args=args)
    assert replay["warning_card"]["code"] == "G6_E_GATE_TOKEN_INVALID", replay


@pytest.mark.parametrize("op", ["issue_gate_token", "consume_gate_token"])
def test_token_ungranted_doors_do_not_issue_or_consume(op, monkeypatch):
    import g6
    from g6.mcp import invoke_reply
    from g6.core.registry import get_registry
    monkeypatch.delenv("G6_MCP_SENSITIVE", raising=False)
    params = {"token": {"op_name": "write_file", "gate_token": "absent"}}
    # Registration is intentionally deferred; either refusal at the sensitive door or unknown op is safe.
    for reply in (g6.invoke("action_gating", op, params), invoke_reply("action_gating", op, json.dumps(params))):
        assert reply["completion_state"] == "blocked-escalated", reply
    from returns.result import Failure
    assert isinstance(get_registry().invoke("action_gating", op, params, block_sensitive=True), Failure)


@pytest.mark.parametrize("op", ["run_debate", "judge_agreement"])
def test_mcp_debate_requires_consent_before_transport(op, monkeypatch, tmp_path):
    require_block("debate")
    from fastmcp import Client
    from fastmcp import FastMCP
    if not hasattr(FastMCP, "get_tools"):
        pytest.skip("Installed FastMCP 3.4.2 lacks get_tools; project requires fastmcp>=2.14,<3")
    from g6.mcp import build_server
    from g6.core import llm
    home = tmp_path / "g6"
    home.mkdir(exist_ok=True)
    # A configured model is not a sharing grant. This synthetic key is never sent.
    (home / ".env").write_text("G6_LLM_PROVIDER=openai\nG6_LLM_MODEL=review-test\nOPENAI_API_KEY=synthetic\n")
    monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    attempted = []
    def trap(*args, **kwargs):
        attempted.append(args[0])
        raise llm.LLMError("offline review transport trap; nothing sent")
    monkeypatch.setattr(llm, "_post_json", trap)
    params = ({"question": "private unreleased plan", "agents": [{"name": "Ada", "role": "proposer"}]}
              if op == "run_debate" else {"transcript": TRANSCRIPT})
    async def call():
        async with Client(build_server()) as client:
            return await client.call_tool("g6_invoke", {"component": "debate", "op": op,
                                                       "params_json": json.dumps(params)})
    # Create asyncio's internal socketpair with the real connect function, before trapping every actual I/O send.
    # The MCP client is in-memory; no sockets are used by the tool call itself.
    with monkeypatch.context() as setup:
        setup.setattr(socket.socket, "connect", REAL_SOCKET_CONNECT)
        loop = asyncio.new_event_loop()
    reply = asyncio.run(call(), loop_factory=lambda: loop)
    assert attempted == [], f"Unconsented model transport reached: {attempted}; MCP reply={reply}"


@pytest.mark.parametrize("surface", ["python", "mcp_reply"])
@pytest.mark.parametrize("op", ["run_debate", "judge_agreement"])
def test_checked_debate_requires_consent_before_transport(surface, op, monkeypatch, tmp_path):
    require_block("debate")
    import g6
    from g6.mcp import invoke_reply
    from g6.core import llm
    home = tmp_path / "g6"
    home.mkdir(exist_ok=True)
    (home / ".env").write_text("G6_LLM_PROVIDER=openai\nG6_LLM_MODEL=review-test\nOPENAI_API_KEY=synthetic\n")
    monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    attempted = []
    def trap(*args, **kwargs):
        attempted.append(args[0])
        raise llm.LLMError("offline review transport trap; nothing sent")
    monkeypatch.setattr(llm, "_post_json", trap)
    params = ({"question": "private unreleased plan", "agents": [{"name": "Ada", "role": "proposer"}]}
              if op == "run_debate" else {"transcript": TRANSCRIPT})
    reply = (g6.invoke("debate", op, params) if surface == "python"
             else invoke_reply("debate", op, json.dumps(params)))
    assert attempted == [], f"Unconsented model transport reached: {attempted}; reply={reply}"
    assert "G6_E_CLOUD_CONSENT_REQUIRED" in json.dumps(reply), reply


def abstraction_setup(monkeypatch):
    from g6.abstraction import ConcreteDomain, Library
    from g6.abstraction import server
    order = [(7 * i) % 40 for i in range(40)]
    dom = ConcreteDomain.from_rows([{"x": k / 39, "score": -(k / 39 - 0.3) ** 2} for k in order],
        objective="score", maximise=True, param_spec={"x": {"kind": "float", "low": 0.0, "high": 1.0}}, name="toy")
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {"toy": dom})
    monkeypatch.delenv(server.STATE_ENV, raising=False)
    return server


def call_server(server, name, *args, **kwargs):
    fn = getattr(server, name)
    return json.loads(getattr(fn, "fn", fn)(*args, **kwargs))


def test_unchanged_tightening_still_has_verdict_envelope(monkeypatch):
    server = abstraction_setup(monkeypatch)
    entry = call_server(server, "evaluate_abstraction", json.dumps({"kind": "quotient", "radius": 0.1,
                        "lipschitz": 0.0}), domain="toy", budget=20)
    assert "entry_id" in entry, entry
    reply = call_server(server, "tighten_abstraction", entry["entry_id"], budget=20)
    assert reply["new_entry"] is None and reply["tightening"]["tightened"] is False, reply
    assert reply.get("completion_state") in ("qualified-draft", "blocked-escalated"), reply


@pytest.mark.parametrize("status,expected", [("checked", "qualified-draft"), ("provisional", "qualified-draft"),
    ("rejected", "blocked-escalated"), ("degenerate", "blocked-escalated"), ("verified", "blocked-escalated")])
def test_abstraction_status_and_reply_fields(monkeypatch, status, expected):
    server = abstraction_setup(monkeypatch)
    if not hasattr(server, "_verdict"):
        pytest.skip("_verdict absent before this lane")
    # These are the real field shapes used at the five server call sites.
    entry = {"status": status, "entry_id": "e1", "spec": {}, "domain_name": "toy"}
    for payload in (entry, {"new_entry": entry, "refinement": {"note": "unchanged"}},
                    {"new_entry": entry, "revalidated": "e0"}, {"meta_domain": {}, "lifted_entry": entry},
                    {"new_entry": entry, "tightening": {"tightened": True}}):
        reply = server._verdict("review", entry, payload)
        assert {key: reply[key] for key in payload} == payload
        assert reply["completion_state"] == expected
        assert states(reply) == []


@pytest.mark.parametrize("component", ["debate", "solver"])
def test_route_corpus_and_catalogue_match_real_ops(component):
    registry = require_block(component)
    actual = registry.invoke(component, "ops").unwrap()["ops"]
    route = json.loads((ROOT / "src/g6/skills/using-g6/routing.json").read_text())
    corpus = json.loads((ROOT / "src/g6/skills/corpus.json").read_text())
    catalog = json.loads((ROOT / "catalog/components.json").read_text())
    assert route["release"] == corpus["release"] == "0.5.0"
    rows = {key.split("/", 1)[1]: value for key, value in route["entries"].items()
            if key.startswith(f"op:{component}/")}
    assert set(rows) == set(actual)
    assert all(row["route"] == "discover" and row["since"] == "0.5.0" for row in rows.values())
    assert corpus["components"][component]["ops"] == actual
    assert next(row for row in catalog if row["name"] == component)["ops"] == actual


def test_retired_modules_have_no_live_imports_or_certificate_bindings():
    names = ("g6.action_gating.honesty", "g6.epistemic_integrity.honesty", "g6.goal_engine.goal_tree")
    if any(importlib.util.find_spec(name) is not None for name in names):
        pytest.skip("retirement not present at this revision")
    import ast
    for folder in (ROOT / "src", ROOT / "validation"):
        for path in folder.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    assert not set(n.name for n in node.names).intersection(names), str(path)
                if isinstance(node, ast.ImportFrom):
                    assert node.module not in names, str(path)
    for path in (ROOT / "src").rglob("certificate/*.json"):
        text = path.read_text(encoding="utf-8")
        assert not any(n.replace("g6.", "").replace(".", "/") + ".py" in text for n in names), str(path)


def test_retired_detector_is_not_still_advertised_in_component_contract():
    from g6.core.registry import get_registry
    from g6.core.block_contract import DETECTOR_REGISTRY
    import importlib
    # On the base, the advertised check can be imported and registered from the shipped module.
    name = "g6.epistemic_integrity.honesty"
    if importlib.util.find_spec(name) is not None:
        importlib.import_module(name)
    contract = get_registry().describe("epistemic_integrity")["contract"]
    dangling = [m["detector"] for m in contract["known_failure_modes"]
                if m["detector"] == "adjudication_at_tests" and m["detector"] not in DETECTOR_REGISTRY]
    assert dangling == [], f"g6_describe still advertises removed detector(s): {dangling}"
