# SPDX-License-Identifier: Apache-2.0
"""Repair 2: malformed episode events and scratch mkdir conflicts retain door envelopes."""
from __future__ import annotations

import asyncio
import json

import pytest


@pytest.fixture
def listed(monkeypatch, tmp_path):
    # Model the deferred certificate-bound listing without changing the registry.
    from g6.core import registry
    from g6.mcp import catalogue

    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    home = tmp_path / "home"
    monkeypatch.setenv("G6_HOME", str(home))
    return home


def invoke(door, op, params):
    params = {**params, "request_id": "repair2-request", "run_id": "repair2-run"}
    if door == "python":
        import g6
        return g6.invoke("research", op, params)
    from fastmcp import Client
    from g6.mcp import build_server

    async def call():
        async with Client(build_server()) as client:
            reply = await client.call_tool("g6_invoke", {
                "component": "research", "op": op, "params_json": json.dumps(params)})
            return json.loads(next(part.text for part in reply.content if part.type == "text"))

    return asyncio.run(call())


def refusal(reply, op, code):
    assert reply["ok"] is False, reply
    for answer in (reply, reply["result"]):
        assert answer["completion_state"] == "blocked-escalated", reply
        assert answer["warning_card"]["code"] == code, reply
        assert answer["request_id"], reply
        assert answer["run_id"] == "repair2-run", reply
        assert answer["evidence"], reply
    # MCP assigns the outer door request ID; the component retains the caller's ID.
    assert reply["result"]["request_id"] == "repair2-request", reply
    assert reply["result"]["label"] == "research", reply
    assert reply["result"]["op"] == op, reply


def episode_body():
    from g6.research.echa.episodes import Episode

    episode = Episode(episode_id="ep", task_id="task", task_family="repair2", repository_or_group_id="group",
                      split_id="split", standard_hash="a" * 64, executor_version="v1", harness_version="v1",
                      oracle_version="v1", component_versions={}, model_id="none", model_configuration={})
    episode.append("forecast", {"available": False})
    episode.append("action", {"count": 1})
    episode.append("tool_result", {"count": 1})
    return episode.freeze(candidate_artifact_hash="", outcome_state="qualified-draft", evidence_refs=[],
                          known_unknowns=[], run_cost=0, latency_seconds=0).to_dict()


def episode_jsonl(body):
    from g6.core.ledger import ChainLedger

    ledger = ChainLedger()
    ledger.append("episode", "ep", body)
    return "".join(json.dumps(row) + "\n" for row in ledger.entries())


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims"])
@pytest.mark.parametrize("index", [0, 3])
@pytest.mark.parametrize("event", [None, 1, "event", [], True], ids=["null", "int", "text", "list", "bool"])
def test_non_mapping_episode_event_is_indexed_refusal(listed, declared_mcp_grants, door, op, index, event):
    body = episode_body()
    body["events"][index] = event
    reply = invoke(door, op, {"ledger_jsonl": episode_jsonl(body)})
    refusal(reply, op, "G6_E_RESEARCH_LEDGER_BROKEN")
    assert f"episode event {index}:" in reply["warning_card"]["message"], reply
    assert not list((listed / "research" / "scratch").glob("*.jsonl"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims"])
@pytest.mark.parametrize("index", [0, 3])
@pytest.mark.parametrize("field", ["seq", "kind", "detail", "prev", "sha256"])
def test_missing_episode_event_field_is_indexed_refusal(listed, declared_mcp_grants, door, op, index, field):
    body = episode_body()
    del body["events"][index][field]
    reply = invoke(door, op, {"ledger_jsonl": episode_jsonl(body)})
    refusal(reply, op, "G6_E_RESEARCH_LEDGER_BROKEN")
    assert f"episode event {index}:" in reply["warning_card"]["message"], reply
    assert field in reply["warning_card"]["message"], reply
    assert not list((listed / "research" / "scratch").glob("*.jsonl"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims"])
@pytest.mark.parametrize("index", [0, 3])
@pytest.mark.parametrize(("field", "value"), [
    ("seq", "0"), ("seq", True), ("seq", 0.0), ("seq", None),
    ("kind", []), ("kind", None), ("detail", "detail"), ("detail", []), ("detail", None),
    ("prev", []), ("prev", None), ("sha256", {}), ("sha256", None),
])
def test_wrong_episode_event_field_type_is_indexed_refusal(
        listed, declared_mcp_grants, door, op, index, field, value):
    body = episode_body()
    body["events"][index][field] = value
    reply = invoke(door, op, {"ledger_jsonl": episode_jsonl(body)})
    refusal(reply, op, "G6_E_RESEARCH_LEDGER_BROKEN")
    assert f"episode event {index}:" in reply["warning_card"]["message"], reply
    assert field in reply["warning_card"]["message"], reply
    assert not list((listed / "research" / "scratch").glob("*.jsonl"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims"])
@pytest.mark.parametrize("events", [None, {}, {"event": {}}, "event", 1, False])
def test_episode_events_must_be_a_list(listed, declared_mcp_grants, door, op, events):
    body = episode_body()
    body["events"] = events
    reply = invoke(door, op, {"ledger_jsonl": episode_jsonl(body)})
    refusal(reply, op, "G6_E_RESEARCH_LEDGER_BROKEN")
    assert "episode events must be a list" in reply["warning_card"]["message"], reply
    assert not list((listed / "research" / "scratch").glob("*.jsonl"))


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_static_file_at_scratch_path_is_untouched_input_refusal(listed, declared_mcp_grants, door):
    scratch = listed / "research" / "scratch"
    scratch.parent.mkdir(parents=True)
    original = b"occupied\x00\xff\n"
    scratch.write_bytes(original)
    op = "echa_verify_ledger"
    # This ledger needs no scratch file to be generated and reaches mkdir directly.
    reply = invoke(door, op, {"ledger_jsonl": episode_jsonl(episode_body())})
    refusal(reply, op, "G6_E_RESEARCH_INPUT_INVALID")
    assert "research scratch storage refused:" in reply["warning_card"]["message"], reply
    assert scratch.is_file()
    assert scratch.read_bytes() == original
    assert list(scratch.parent.iterdir()) == [scratch]
