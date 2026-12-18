# SPDX-License-Identifier: Apache-2.0
"""Repair 3: MCP tightening failures, concurrent evidence, and solver-owned labels."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import threading

import pytest


def mcp_call(server, name, arguments):
    blocks = asyncio.run(server.mcp.call_tool(name, arguments))
    if isinstance(blocks, tuple):
        blocks = blocks[0]
    return json.loads(next(block.text for block in blocks if hasattr(block, "text")))


@pytest.fixture
def abstraction(monkeypatch):
    from g6.abstraction import ConcreteDomain, Library, server

    order = [(7 * i) % 40 for i in range(40)]
    domain = ConcreteDomain.from_rows(
        [{"x": k / 39, "score": -(k / 39 - 0.3) ** 2} for k in order],
        objective="score", maximise=True,
        param_spec={"x": {"kind": "float", "low": 0.0, "high": 1.0}}, name="toy")
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {"toy": domain})
    monkeypatch.delenv(server.STATE_ENV, raising=False)
    original = json.loads(server.evaluate_abstraction(
        json.dumps({"kind": "quotient", "radius": 0.1, "lipschitz": 2}), domain="toy", budget=20))
    assert original["status"] in {"checked", "provisional"}
    return server, original


@pytest.mark.parametrize("failure", [
    "missing-entry", "missing-domain", "instantiate", "search", "search-dump", "from-spec",
    "evaluate", "entry-dump", "autosave", "verdict", "serialize", "zero-budget"])
def test_tighten_exception_points_keep_the_mcp_blocked_envelope(monkeypatch, abstraction, failure):
    server, original = abstraction
    arguments = {"entry_id": original["entry_id"], "budget": 20}

    def fail(*args, **kwargs):
        raise RuntimeError("injected tightening failure")

    if failure == "missing-entry":
        arguments["entry_id"] = "missing"
    elif failure == "missing-domain":
        monkeypatch.setattr(server, "_domains", {})
    elif failure == "zero-budget":
        arguments["budget"] = 0
    elif failure in {"instantiate", "evaluate"}:
        monkeypatch.setattr(server._library, failure, fail)
    elif failure in {"search", "from-spec", "autosave"}:
        monkeypatch.setattr(server, {"search": "tighten_until", "from-spec": "from_spec",
                                    "autosave": "_autosave"}[failure], fail)
    elif failure == "entry-dump":
        from g6.abstraction.library import LibraryEntry
        monkeypatch.setattr(LibraryEntry, "to_dict", fail)
    elif failure == "search-dump":
        search = server.tighten_until

        def bad_dump(*args, **kwargs):
            result = search(*args, **kwargs)
            monkeypatch.setattr(type(result), "to_dict", fail)
            return result

        monkeypatch.setattr(server, "tighten_until", bad_dump)
    else:
        name = "_verdict" if failure == "verdict" else "_j"
        ordinary = getattr(server, name)
        first = True

        def fail_once(*args, **kwargs):
            nonlocal first
            if first:
                first = False
                fail()
            return ordinary(*args, **kwargs)

        monkeypatch.setattr(server, name, fail_once)

    reply = mcp_call(server, "tighten_abstraction", arguments)
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["warning_card"]["code"] == "G6_E_ABSTRACTION_NOT_TIGHTENED"
    assert reply["human_review_required"] is True
    assert reply["request_id"] and reply["run_id"]
    assert reply["new_entry"] is None
    assert reply["evidence"]["entry_id"] is None
    assert reply["evidence"]["module_status"] == ""
    assert reply["verification_report"]["module_status"] == ""
    assert reply["claims_ledger"] == {} and reply["grounding_quality"] == {}


def test_concurrent_revalidation_between_read_and_reply_refuses_superseded_evidence(monkeypatch, abstraction):
    server, original = abstraction
    ready, done = threading.Event(), threading.Event()
    observed = {}
    first = True

    def save_boundary():
        nonlocal first
        if first:
            first = False
            ready.set()
            assert done.wait(15), "revalidation did not complete"

    def revalidate():
        assert ready.wait(15), "tightening did not reach the save boundary"
        try:
            child = next(e for e in server._library.entries.values() if e.parent == original["entry_id"])
            observed["child"] = child.entry_id
            recorded = json.loads(server.record_evaluation("toy", json.dumps({"x": 0.05}), 100.0))
            assert "recorded_index" in recorded
            observed["fresh"] = json.loads(server.revalidate(child.entry_id, budget=20))
        finally:
            done.set()

    monkeypatch.setattr(server, "_autosave", save_boundary)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(revalidate)
        reply = mcp_call(server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
        future.result(timeout=15)
    fresh = observed["fresh"]["new_entry"]
    assert fresh["status"] == "rejected"
    assert server._library.get(observed["child"]).superseded_by == fresh["entry_id"]
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["warning_card"]["code"] == "G6_E_ABSTRACTION_NOT_TIGHTENED"
    assert reply["evidence"]["entry_id"] is None
    assert reply["evidence"]["module_status"] == ""


def solver_reply(surface, output, constraints=()):
    params = {"goal": "What is 2 + 2?", "complexity_override": "simple",
              "step_outputs": {"code_construction": output}, "constraints": list(constraints)}
    if surface == "raw":
        from g6.solver import SolverInput, solve
        return solve(SolverInput(goal=params["goal"], complexity_override="simple", constraints=list(constraints)),
                     {"code_construction": lambda ctx: output}).model_dump(mode="json")
    if surface == "registry":
        from g6.core.registry import get_registry
        return get_registry().invoke("solver", "solve", params).unwrap()
    if surface == "g6.invoke":
        import g6
        return g6.invoke("solver", "solve", params)["result"]
    from g6.mcp import invoke_reply
    return invoke_reply("solver", "solve", json.dumps(params))["result"]


@pytest.mark.parametrize("surface", ["raw", "registry", "g6.invoke", "mcp-reply"])
@pytest.mark.parametrize("label", ["completion_state", "reliability_label", "label_capped",
                                   "original_completion_state", "original_reliability_label", "original_other"])
def test_label_only_steps_have_no_answer_and_checks_are_unchecked(surface, label):
    reply = solver_reply(surface, {label: "verified"}, [
        {"raw": "contains state word", "kind": "contains", "value": "verified"},
        {"raw": "empty answer", "kind": "max_chars", "threshold": 0}])
    assert reply["final_answer"] == ""
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["success"] is False and reply["outcome"] == "unchecked"
    assert [check["verdict"] for check in reply["checks"]] == ["unchecked", "unchecked"]
    if surface == "raw":
        assert reply["constraints_satisfied"] == {}


@pytest.mark.parametrize("surface", ["raw", "registry", "g6.invoke", "mcp-reply"])
def test_explicit_answer_checks_match_the_returned_capped_text(surface):
    reply = solver_reply(surface, {"answer": "verified"}, [
        {"raw": "contains state word", "kind": "contains", "value": "verified"}])
    assert reply["final_answer"] == "qualified-draft"
    assert [check["verdict"] for check in reply["checks"]] == ["fail"]
    assert reply["success"] is False


@pytest.mark.parametrize("surface", ["registry", "g6.invoke", "mcp-reply"])
@pytest.mark.parametrize("state", [None, "qualified-draft", "blocked-escalated", "verified", "unknown"])
@pytest.mark.parametrize("marker", [False, True])
def test_caller_cap_and_original_fields_are_always_removed(surface, state, marker):
    assessment = {"original_completion_state": "verified", "original_reliability_label": "verified",
                  "original_other": "caller data", "label_capped": marker}
    if state is not None:
        assessment.update(completion_state=state, reliability_label=state)
    supplied = {"answer": "4", "nested": [assessment]}
    before = copy.deepcopy(supplied)
    reply = solver_reply(surface, supplied)
    step = next(s for s in reply["steps"] if s["step_name"] == "code_construction")
    actual = step["output"]["nested"][0]
    assert not any(key.startswith("original_") for key in actual)
    if state in {"verified", "unknown"}:
        assert actual == {"completion_state": "qualified-draft", "reliability_label": "qualified-draft",
                          "label_capped": True}
    elif state is None:
        assert actual == {}
    else:
        assert actual == {"completion_state": state, "reliability_label": state}
    assert supplied == before
