# SPDX-License-Identifier: Apache-2.0
"""Review 2: no stale tightening support or serialized solver label claims."""
import asyncio
import json

import pytest
from pydantic import BaseModel, TypeAdapter


class StepAssessment(BaseModel):
    completion_state: str = "verified"
    reliability_label: str = "verified"


@pytest.fixture
def now_unsound_entry(monkeypatch):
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
    assert original["completion_state"] == "qualified-draft"
    recorded = json.loads(server.record_evaluation("toy", json.dumps({"x": 0.05}), 100.0))
    assert "recorded_index" in recorded
    return server, original


def test_mcp_not_tightened_blocks_without_reaffirming_stale_evidence(now_unsound_entry):
    server, original = now_unsound_entry
    before = server._library.get(original["entry_id"]).to_dict()
    blocks = asyncio.run(server.mcp.call_tool("tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20}))
    if isinstance(blocks, tuple):
        blocks = blocks[0]
    reply = json.loads(next(block.text for block in blocks if hasattr(block, "text")))
    assert reply["new_entry"] is None
    assert reply["tightening"]["tightened"] is False
    assert "not sound" in reply["tightening"]["note"]
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["warning_card"]["code"] == "G6_E_ABSTRACTION_NOT_TIGHTENED"
    assert reply["human_review_required"] is True
    assert reply["request_id"] and reply["run_id"]
    evidence = reply["evidence"]
    assert evidence["entry_id"] is None
    assert evidence["trace_len"] is None
    assert evidence["module_status"] == ""
    assert evidence["oracle_strength"] == ""
    assert evidence["calibration"] == {}
    assert all(value is None for value in evidence["robust"].values())
    assert all(value is None for value in evidence["mdl"].values())
    assert reply["verification_report"]["module_status"] == ""
    assert server._library.get(original["entry_id"]).to_dict() == before
    fresh = json.loads(server.revalidate(original["entry_id"], budget=20))
    assert fresh["new_entry"]["status"] == "rejected"
    assert fresh["completion_state"] == "blocked-escalated"


def test_g6_invoke_abstraction_without_block_refuses_without_stale_evidence(now_unsound_entry):
    # No generic abstraction block exists. Do not invent a test-only route to the MCP tool.
    import g6

    _, original = now_unsound_entry
    reply = g6.invoke("abstraction", "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20})
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["warning_card"]["code"] == "G6_E_NO_BLOCK"
    assert reply["evidence"] == []
    assert "result" not in reply


@pytest.mark.parametrize("surface", ["registry", "g6.invoke", "mcp-reply"])
@pytest.mark.parametrize("assessment_kind", ["model", "dict"])
@pytest.mark.parametrize("run_kind", ["complete", "incomplete", "checked"])
def test_solver_nested_labels_leave_no_original_word_in_python_or_json(surface, assessment_kind, run_kind):
    import g6
    from g6.core.registry import get_registry
    from g6.mcp import invoke_reply

    assessment = (StepAssessment() if assessment_kind == "model" else
                  {"completion_state": "verified", "reliability_label": "verified"})
    supplied = {"answer": "4", "nested": [{"assessment": assessment}], "retained": [
        {"completion_state": "blocked-escalated", "reliability_label": "blocked-escalated"},
        {"completion_state": "qualified-draft", "reliability_label": "qualified-draft"}]}
    params = {"goal": "What is 2 + 2?", "complexity_override": "simple", "step_outputs": {
        "goal_setting": {"goal": "add two numbers"}, "code_construction": supplied,
        "solution_execution": {"log": "ran"}, "solution_evaluation": {"ok": True}}}
    if run_kind == "incomplete":
        params["step_outputs"] = {"code_construction": supplied}
    elif run_kind == "checked":
        params["constraints"] = [{"raw": "says 4", "kind": "contains", "value": "4"}]
    if surface == "registry":
        reply = get_registry().invoke("solver", "solve", params).unwrap()
        result = reply
    elif surface == "g6.invoke":
        reply = g6.invoke("solver", "solve", params)
        result = reply["result"]
    else:
        # MCP accepts JSON; dump the same model before sending it through the production reply entry point.
        reply = invoke_reply("solver", "solve", TypeAdapter(dict).dump_json(params).decode("utf-8"))
        result = reply["result"]
    actual = next(step["output"] for step in result["steps"] if step["step_name"] == "code_construction")

    def assert_plain_and_capped(value):
        assert not isinstance(value, BaseModel)
        if isinstance(value, dict):
            assert "original_completion_state" not in value
            assert "original_reliability_label" not in value
            for item in value.values():
                assert_plain_and_capped(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                assert_plain_and_capped(item)
        elif isinstance(value, str):
            assert "verified" not in value

    assert_plain_and_capped(reply)
    capped = actual["nested"][0]["assessment"]
    assert capped == {"completion_state": "qualified-draft", "reliability_label": "qualified-draft",
                      "label_capped": True}
    assert actual["retained"] == [
        {"completion_state": "blocked-escalated", "reliability_label": "blocked-escalated"},
        {"completion_state": "qualified-draft", "reliability_label": "qualified-draft"}]
    serialized = TypeAdapter(dict).dump_json(reply).decode("utf-8")

    # LEAD NOTE 2026-12-09 (expose r2, ruling F3 scope: values not keys): the boolean step-record field
    # "verified" is an existing persisted name; only string VALUES must not carry the state literal.
    def string_values(value):
        if isinstance(value, dict):
            for item in value.values():
                yield from string_values(item)
        elif isinstance(value, list):
            for item in value:
                yield from string_values(item)
        elif isinstance(value, str):
            yield value

    assert not any("verified" in text for text in string_values(json.loads(serialized)))
    assert "original_completion_state" not in serialized
    assert "original_reliability_label" not in serialized
    assert json.loads(serialized) == reply
    if assessment_kind == "model":
        assert assessment.completion_state == assessment.reliability_label == "verified"
    else:
        assert assessment == {"completion_state": "verified", "reliability_label": "verified"}
