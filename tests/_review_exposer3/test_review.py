"""Review 3: run only via run_snapshot.py REV, offline production from git archive."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
import re
import socket
import threading

import pytest
from pydantic import BaseModel, ConfigDict, model_serializer

REAL_CONNECT = socket.socket.connect


def run_async(monkeypatch, awaitable):
    # Windows event-loop setup alone needs its internal loopback socket pair.
    with monkeypatch.context() as patch:
        patch.setattr(socket.socket, "connect", REAL_CONNECT)
        loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(awaitable)
    finally:
        loop.close()


def mcp_call(monkeypatch, server, tool, arguments):
    blocks = run_async(monkeypatch, server.call_tool(tool, arguments))
    if isinstance(blocks, tuple):
        blocks = blocks[0]
    return json.loads(next(block.text for block in blocks if hasattr(block, "text")))


def solver(output, surface="mcp-reply"):
    params = {"goal": "What is 2 + 2?", "complexity_override": "simple",
              "step_outputs": {"code_construction": output}}
    if surface == "registry":
        from g6.core.registry import get_registry
        return get_registry().invoke("solver", "solve", params).unwrap()
    if surface == "python-door":
        import g6
        return g6.invoke("solver", "solve", params)["result"]
    from g6.mcp import invoke_reply
    return invoke_reply("solver", "solve", json.dumps(params))["result"]


def output_step(reply):
    return next(s["output"] for s in reply["steps"] if s["step_name"] == "code_construction")


class Assessment(BaseModel):
    model_config = ConfigDict(frozen=True)
    completion_state: str = "verified"
    reliability_label: str = "verified"


class CustomAssessment(BaseModel):
    @model_serializer
    def serialize(self):
        return {"completion_state": "verified", "reliability_label": "verified"}


@pytest.mark.parametrize("kind", ["list", "tuple", "set", "dict-value", "serializer"])
@pytest.mark.parametrize("surface", ["registry", "python-door"])
def test_dumped_nested_containers_are_capped(kind, surface):
    model = CustomAssessment() if kind == "serializer" else Assessment()
    nested = {"list": [model], "tuple": (model,), "set": {Assessment()},
              "dict-value": {"a": model}, "serializer": [model]}[kind]
    actual = output_step(solver({"answer": "4", "nested": nested}, surface))["nested"]
    assessment = actual["a"] if kind == "dict-value" else actual[0]
    assert assessment == {"completion_state": "qualified-draft", "reliability_label": "qualified-draft",
                          "label_capped": True}, actual


@pytest.mark.parametrize("field", ["label", "status", "state", "verdict", "badge", "reliability"])
@pytest.mark.parametrize("marker", [False, True])
def test_caller_label_capped_does_not_hide_other_labels(field, marker):
    actual = output_step(solver({"answer": "4", "assessment": {field: "verified", "label_capped": marker}}))
    assert actual["assessment"][field] == "qualified-draft", actual


@pytest.mark.parametrize("surface", ["registry", "python-door", "mcp-reply"])
def test_original_label_fields_are_removed_when_primary_label_is_already_draft(surface):
    actual = output_step(solver({"answer": "4", "assessment": {
        "completion_state": "qualified-draft", "original_completion_state": "verified",
        "reliability_label": "blocked-escalated", "original_reliability_label": "verified",
        "label_capped": True}}, surface))["assessment"]
    assert "original_completion_state" not in actual and "original_reliability_label" not in actual, actual


def test_raw_solver_does_not_promote_a_step_label_into_final_answer():
    reply = solver({"completion_state": "verified"}, "registry")
    assert reply["final_answer"] != "verified", reply


def test_mcp_solver_checks_describe_the_returned_answer():
    from g6.mcp import invoke_reply
    reply = invoke_reply("solver", "solve", json.dumps({
        "goal": "What is 2 + 2?", "complexity_override": "simple",
        "step_outputs": {"code_construction": {"completion_state": "verified"}},
        "constraints": [{"raw": "contains supplied state", "kind": "contains", "value": "verified"}]}))
    if "result" not in reply:
        assert reply["completion_state"] == "blocked-escalated", reply
        return
    result = reply["result"]
    for check in result.get("checks", []):
        if check["verdict"] == "pass":
            assert "verified" in result["final_answer"], result


@pytest.fixture
def abstraction(monkeypatch):
    from g6.abstraction import ConcreteDomain, Library, server
    order = [(7 * i) % 40 for i in range(40)]
    dom = ConcreteDomain.from_rows(
        [{"x": k / 39, "score": -(k / 39 - 0.3) ** 2} for k in order],
        objective="score", maximise=True,
        param_spec={"x": {"kind": "float", "low": 0.0, "high": 1.0}}, name="toy")
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {"toy": dom})
    original = json.loads(server.evaluate_abstraction(json.dumps({
        "kind": "quotient", "radius": 0.1, "lipschitz": 2}), domain="toy", budget=20))
    assert original["status"] in {"checked", "provisional"}, original
    return server, original, dom


@pytest.mark.parametrize("failure", ["missing-entry", "missing-domain", "evaluation-exception", "save-exception"])
def test_mcp_tighten_exceptions_have_blocked_not_tightened_envelope(monkeypatch, abstraction, failure):
    server, original, _ = abstraction
    entry_id = original["entry_id"]
    def failed(*args, **kwargs):
        raise RuntimeError("injected failure after tightening search")
    if failure == "missing-entry":
        entry_id = "missing-entry"
    elif failure == "missing-domain":
        monkeypatch.setattr(server, "_domains", {})
    elif failure == "evaluation-exception":
        monkeypatch.setattr(server._library, "evaluate", failed)
    else:
        monkeypatch.setattr(server, "_autosave", failed)
    reply = mcp_call(monkeypatch, server.mcp, "tighten_abstraction", {"entry_id": entry_id, "budget": 20})
    assert reply.get("completion_state") == "blocked-escalated", reply
    assert reply["warning_card"]["code"] == "G6_E_ABSTRACTION_NOT_TIGHTENED", reply
    assert reply["evidence"]["entry_id"] is None, reply


@pytest.mark.parametrize("iterations", [0, -1])
def test_mcp_exhausted_search_does_not_reaffirm_entry(monkeypatch, abstraction, iterations):
    server, original, _ = abstraction
    reply = mcp_call(monkeypatch, server.mcp, "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20, "iterations": iterations})
    assert reply["tightening"]["tightened"] is False and reply["new_entry"] is None, reply
    assert reply["completion_state"] == "blocked-escalated", reply
    assert reply["warning_card"]["code"] == "G6_E_ABSTRACTION_NOT_TIGHTENED", reply
    assert reply["evidence"]["entry_id"] is None, reply


def test_mcp_entry_made_unsound_during_evaluation_is_blocked(monkeypatch, abstraction):
    server, original, dom = abstraction
    evaluate = server._library.evaluate
    def changed_trace(*args, **kwargs):
        json.loads(server.record_evaluation("toy", json.dumps({"x": 0.05}), 100.0))
        return evaluate(*args, **kwargs)
    monkeypatch.setattr(server._library, "evaluate", changed_trace)
    reply = mcp_call(monkeypatch, server.mcp, "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20})
    assert reply["tightening"]["tightened"] is True, reply
    assert reply["new_entry"]["status"] == "rejected", reply
    assert reply["completion_state"] == "blocked-escalated", reply


def test_lane_codes_are_in_corpus():
    import g6
    from g6.core.refusals import resolve
    root = Path(g6.__file__).parent
    corpus = json.loads((root / "skills" / "corpus.json").read_text(encoding="utf-8"))
    sources = {"solver": list((root / "solver").glob("*.py")),
               "debate": list((root / "debate").glob("*.py")),
               "csf": [root / "csf" / "block.py"],
               "action_gating": [root / "action_gating" / p for p in ("token_ops.py", "token_store.py", "native_ops.py")],
               "abstraction": [root / "abstraction" / "server.py", root / "abstraction" / "g6_adapter.py"]}
    missing = []
    for component, files in sources.items():
        # Exclude documentation stems such as G6_E_DEBATE_*; these are not emitted codes.
        codes = set().union(*(set(re.findall(r'G6_E_[A-Z0-9_]*[A-Z0-9](?![A-Z0-9_*])',
                                             p.read_text(encoding="utf-8"))) for p in files))
        for code in sorted(codes):
            if not resolve(code, component, corpus["refusals"]).declared:
                missing.append((component, code))
    assert missing == [], missing


def test_corpus_build_is_repeatable_and_matches_refusals(monkeypatch, tmp_path):
    from fastmcp import FastMCP
    if not hasattr(FastMCP, "get_tools"):
        pytest.skip("FastMCP 3.x lacks get_tools; full production corpus build cannot run in this environment")
    from g6.mcp import corpus_build
    # TemporaryDirectory mode 0700 is inaccessible in this sandbox. Substitute only the scratch-home
    # plumbing with a writable test folder; all corpus construction and validation stay production.
    @contextmanager
    def scratch():
        with monkeypatch.context() as patch:
            patch.setenv("G6_HOME", str(tmp_path / "build-home"))
            yield
    monkeypatch.setattr(corpus_build, "_scratch_home", scratch)
    first, second = corpus_build.build(), corpus_build.build()
    assert corpus_build.dumps(first) == corpus_build.dumps(second)
    committed = json.loads(corpus_build.PATH.read_text(encoding="utf-8"))
    assert first["refusals"] == committed["refusals"]
    assert corpus_build.dumps(first) == corpus_build.PATH.read_text(encoding="utf-8")


def test_refusal_section_rebuild_is_deterministic_and_current():
    from g6.core import refusals
    from g6.skills import corpus
    first = refusals.as_data(refusals.component_declarations())
    second = refusals.as_data(refusals.component_declarations())
    assert first == second
    assert first == corpus.load()["refusals"]


def test_mcp_tighten_does_not_reaffirm_entry_superseded_by_revalidation(monkeypatch, abstraction):
    """Schedule a trace append + revalidation after evaluate, before the tightening reply."""
    server, original, _ = abstraction
    observed = {}
    ready, done = threading.Event(), threading.Event()
    def concurrent_revalidation():
        assert ready.wait(15), "tightening never reached the post-evaluation boundary"
        try:
            new_entry = next(e for e in server._library.entries.values() if e.parent == original["entry_id"])
            observed["tightened"] = new_entry.entry_id
            json.loads(server.record_evaluation("toy", json.dumps({"x": 0.05}), 100.0))
            observed["fresh"] = json.loads(server.revalidate(new_entry.entry_id, budget=20))
        finally:
            done.set()
    # Avoid recursive autosave calls while retaining the real evaluator/revalidation implementation.
    called = False
    def once():
        nonlocal called
        if not called:
            called = True
            ready.set()
            assert done.wait(15), "concurrent revalidation failed to finish"
    monkeypatch.setattr(server, "_autosave", once)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(concurrent_revalidation)
        reply = mcp_call(monkeypatch, server.mcp, "tighten_abstraction", {
            "entry_id": original["entry_id"], "budget": 20})
        future.result(timeout=15)
    assert observed["fresh"]["new_entry"]["status"] == "rejected", observed
    assert observed["fresh"]["completion_state"] == "blocked-escalated", observed
    assert reply["new_entry"]["superseded_by"] == observed["fresh"]["new_entry"]["entry_id"], reply
    assert reply["completion_state"] == "blocked-escalated", reply


@pytest.mark.parametrize("budget", [1, 0, -1])
def test_tightening_budget_boundary_does_not_silently_lose_envelope(monkeypatch, abstraction, budget):
    server, original, _ = abstraction
    reply = mcp_call(monkeypatch, server.mcp, "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": budget})
    assert reply.get("completion_state") in {"qualified-draft", "blocked-escalated"}, reply
    if reply.get("new_entry") is None:
        assert reply["completion_state"] == "blocked-escalated", reply


@pytest.mark.parametrize("op", ["issue_gate_token", "consume_gate_token"])
def test_unreachable_ledger_keeps_unavailable_refusal(monkeypatch, tmp_path, op):
    from g6.action_gating import native_ops, token_ops
    blocked = tmp_path / "regular-file"
    blocked.write_text("cannot contain a ledger", encoding="utf-8")
    monkeypatch.setenv("ACTION_GATING_STORE_PATH", str(blocked / "ledger.db"))
    monkeypatch.setattr(native_ops, "_STORE", None)
    result = token_ops.token_infer("action_gating", op, token_ops.GateTokenInput(
        op_name="write_file", args={"checkpoint": str(tmp_path)}, gate_token="unreachable",
        global_safety_approved=True, audit_available=True)).unwrap()
    assert result["completion_state"] == "blocked-escalated", result
    assert result["warning_card"]["code"] == "G6_E_DURABLE_POLICY_AUDIT_UNAVAILABLE", result
