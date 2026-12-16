"""Review 2: real component doors, loaded only from the runner's named snapshot."""
from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
import sys
from decimal import Decimal

import pytest


@pytest.fixture(autouse=True)
def safety(monkeypatch, tmp_path):
    import g6
    assert Path(g6.__file__).resolve().is_relative_to(Path.cwd() / "src"), g6.__file__
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.delenv("G6_ECHA_RESEARCH", raising=False)
    monkeypatch.delenv("G6_MISSION_BRIDGE", raising=False)
    from g6.core import host_models, llm
    monkeypatch.setattr(host_models, "find_program", lambda *a, **k: None)
    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())


@pytest.fixture
def listed(monkeypatch):
    # The explicitly deferred registry listing is not a finding.
    from g6.core import registry
    from g6.mcp import catalogue
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})


def invoke(door, op, params):
    params = {**params, "request_id": "r2-request", "run_id": "r2-run"}
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def labelled(reply, op):
    from g6.core.door import state_of
    pending = [reply]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            assert value.get("verified") is not True, value
            pending.extend(value.values())
        elif isinstance(value, (list, tuple)):
            pending.extend(value)
        elif isinstance(value, str):
            assert state_of(value) != "verified", value
    assert reply["completion_state"] in {"qualified-draft", "blocked-escalated"}, reply
    assert reply["warning_card"]["code"] not in {
        "G6_E_INVOKE_FAILED", "G6_E_SCREEN_RAW_FAILED", "G6_E_INPUT_VALIDATION"}, reply
    assert reply["result"]["label"] == "research", reply
    assert reply["result"]["op"] == op, reply
    assert reply["result"]["request_id"] == "r2-request", reply
    assert reply["result"]["run_id"] == "r2-run", reply
    assert not list(Path(os.environ["G6_HOME"]).rglob("*.jsonl"))


def refusal(reply, op, code):
    labelled(reply, op)
    assert not reply["ok"] and reply["completion_state"] == "blocked-escalated", reply
    assert reply["warning_card"]["code"] == code, reply


def proposal(cost=1):
    return dict(proposal_id="p", proposer="agent-a", source_case_ids=["c"], target_component="guards",
                intended_change="flag drop", predicted_benefit="flag drops", falsifiers=["miss"],
                test_plan="controls", candidate_hash="a" * 64, baseline_hash="b" * 64,
                transfer_hypothesis="other schemas", cost_cap=cost, rollback="remove rule")


def ahi_params():
    return {"proposal": proposal(), "controls": [
        {"name": "bad", "kind": "negative", "case": {"drop": True}, "authored_by": "evaluator"},
        {"name": "good", "kind": "positive", "case": {"drop": False}, "authored_by": "evaluator"}],
        "guard": [{"field": "drop", "op": "equals", "value": True}]}


def jsonl(kind, body):
    from g6.core.ledger import ChainLedger
    ledger = ChainLedger()
    ledger.append(kind, "record-1", body)
    return "".join(json.dumps(row) + "\n" for row in ledger.entries())


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims"])
@pytest.mark.parametrize("events", [[None], [1], ["event"], {"event": {}}], ids=["null", "int", "text", "object"])
def test_episode_event_shape_has_ledger_refusal(listed, door, op, events):
    from g6.research.echa.episodes import Episode
    episode = Episode(episode_id="ep", task_id="task", task_family="review", repository_or_group_id="group",
                      split_id="split", standard_hash="a"*64, executor_version="v1", harness_version="v1",
                      oracle_version="v1", component_versions={}, model_id="none", model_configuration={})
    episode.append("forecast", {"available": False})
    body = episode.freeze(candidate_artifact_hash="", outcome_state="qualified-draft", evidence_refs=[],
                          known_unknowns=[], run_cost=0, latency_seconds=0).to_dict()
    body["events"] = events
    text = jsonl("episode", body)
    # finally ensures cleanup is checked even if an exception escapes the Python door.
    try:
        reply = invoke(door, op, {"ledger_jsonl": text})
    finally:
        assert not list(Path(os.environ["G6_HOME"]).rglob("*.jsonl"))
    refusal(reply, op, "G6_E_RESEARCH_LEDGER_BROKEN")


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_static_file_at_scratch_path_returns_envelope(listed, door):
    home = Path(os.environ["G6_HOME"])
    (home / "research").mkdir(parents=True)
    (home / "research" / "scratch").write_text("occupied", encoding="utf-8")
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    labelled(reply, "echa_verify_ledger")
    assert reply["ok"] is False, reply
    assert (home / "research" / "scratch").read_text(encoding="utf-8") == "occupied"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("cost", ["1", None, True, 0, -1, 10**400, float("nan"), float("inf"), {}, []],
                         ids=["numeric-string", "null", "bool", "zero", "negative", "huge", "nan", "infinity", "dict", "list"])
def test_cost_types_are_input_refusals(listed, door, cost):
    refusal(invoke(door, "ahi_validate_locally", {"proposal": proposal(cost)}),
            "ahi_validate_locally", "G6_E_RESEARCH_INPUT_INVALID")


@pytest.mark.parametrize("cost", [Decimal("1"), type("Int", (int,), {})(1), type("Float", (float,), {})(1)],
                         ids=["decimal", "int-subclass", "float-subclass"])
def test_python_extended_cost_types_are_refused(listed, cost):
    refusal(invoke("python", "ahi_validate_locally", {"proposal": proposal(cost)}),
            "ahi_validate_locally", "G6_E_RESEARCH_INPUT_INVALID")


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims"])
@pytest.mark.parametrize("change", ["hash", "schema", "predicates", "provenance"])
def test_semantically_invalid_standard_is_refused(listed, door, op, change):
    from g6.research.echa.records import StandardRef
    body = StandardRef.from_text("s", "the standard", "owner", ["p"]).to_dict()
    body.update({"hash": {"standard_sha256": "0"*64}, "schema": {"schema_version": "echa.v0"},
                 "predicates": {"mandatory_predicates": [None]}, "provenance": {"source_provenance": ""}}[change])
    refusal(invoke(door, op, {"ledger_jsonl": jsonl("standard", body)}), op, "G6_E_RESEARCH_LEDGER_BROKEN")


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op,params", [
    ("echa_example", {"claim_ids": [None]}),
    ("echa_verify_ledger", {"expect_head": {"nested": []}}),
    ("echa_evaluate_claims", {"claim_ids": [["claim"]]}),
    ("echa_certificate_view", {"certificate": {"artifact_sha": "a", "checks": [None]}, "artifact_sha256": "a"}),
    ("mission_validate", {"mission": {"nodes": [None], "standard": []}}),
    ("mission_validate", {"fixture": "coding", "catalogue": {"a.b": {"effect": []}}}),
    ("mission_replay", {"fixture": "coding", "recorded": {"x": None}}),
    ("mission_replay", {"fixture": "coding", "inputs": {"unknown": [[[None]]]}}),
    ("ahi_validate_locally", {"proposal": proposal(), "controls": [{"case": {"x": []}}]}),
    ("ahi_validate_locally", {"proposal": {**proposal(), "source_case_ids": [["c"]]}}),
    ("ahi_validate_locally", {"proposal": {**proposal(), "touched_paths": [None]}}),
    ("ahi_validate_locally", {"proposal": proposal(), "guard": [{"field": "x", "op": "in", "value": {}}]}),
    ("echa_example", {"artifact_sha256": "x" * 65}),
    ("echa_verify_ledger", {"ledger_jsonl": "x" * 2_000_001}),
], ids=["example", "head", "claim-ids", "certificate", "mission", "catalogue", "recorded", "inputs",
        "controls", "source-cases", "paths", "guard", "long-digest", "long-ledger"])
def test_nested_and_long_inputs_keep_the_research_envelope(listed, door, op, params):
    refusal(invoke(door, op, params), op, "G6_E_RESEARCH_INPUT_INVALID")


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_all_seven_ops_match_discovery_and_hold_draft(listed, door):
    from g6.core import discovery
    from g6.mcp import describe_reply
    from g6.research.component import _RUN
    info = describe_reply("research")
    assert set(info["ops"]) == set(_RUN) == set(discovery.ops("research"))
    row = discovery.find("research claim ledger", names=["research"])[0]
    assert row["runnable"] and row["via"] == "g6_invoke", row
    example = invoke(door, "echa_example", {})
    text = example["result"]["ledger_jsonl"]
    from g6.evidence import Artifact, MissionFacts, issue
    facts = MissionFacts(mission_sha="1"*64, mission_standard_sha="5"*64, standard_sha="5"*64,
                         predicates=("p",), standard_predicates=("p",))
    certificate = issue(facts, Artifact("a"*64, "agent", 1), [], []).as_dict()
    cases = [("echa_example", {}), ("echa_verify_ledger", {"ledger_jsonl": text}),
             ("echa_evaluate_claims", {"ledger_jsonl": text}),
             ("echa_certificate_view", {"certificate": certificate, "artifact_sha256": "a"*64}),
             ("mission_validate", {"fixture": "coding"}), ("mission_replay", {"fixture": "coding"}),
             ("ahi_validate_locally", ahi_params())]
    for op, params in cases:
        reply = invoke(door, op, params)
        labelled(reply, op)
        assert reply["ok"] and reply["completion_state"] == "qualified-draft", reply
    for module in ("g6.research.ahi.flag", "g6.research.mission_bridge.flag"):
        flag = importlib.import_module(module)
        with pytest.raises(flag.ResearchDisabled):
            flag.require_research()


def test_import_does_not_load_research_implementations_or_start_work(monkeypatch):
    # Re-import the complete g6 dependency closure, restoring old identities afterwards.
    import builtins
    real = builtins.__import__
    imports = []
    def observed(name, *args, **kwargs):
        imports.append(name)
        return real(name, *args, **kwargs)
    saved = {name: mod for name, mod in sys.modules.items() if name == "g6" or name.startswith("g6.")}
    try:
        for name in saved:
            del sys.modules[name]
        monkeypatch.setattr(builtins, "__import__", observed)
        package = importlib.import_module("g6.research")
        loaded = {name for name in sys.modules if name.startswith("g6.")}
        assert package.ResearchBlock and package.ResearchInput
        assert not any(name.startswith(("g6.research.ahi", "g6.research.echa", "g6.research.mission_bridge"))
                       for name in loaded)
        assert not any(name.startswith(("torch", "transformers", "tensorflow")) for name in imports)
        assert not Path(os.environ["G6_HOME"]).exists()
    finally:
        for name in list(sys.modules):
            if name == "g6" or name.startswith("g6."):
                del sys.modules[name]
        sys.modules.update(saved)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("depth", [200, 950])
def test_deep_control_keeps_the_research_envelope(listed, door, depth):
    value = 0
    for _ in range(depth):
        value = [value]
    params = ahi_params()
    params["controls"][0]["case"]["nested"] = value
    labelled(invoke(door, "ahi_validate_locally", params), "ahi_validate_locally")


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("params", [{"extra": 1}, {"ledger_jsonl": "\ud800"}])
def test_door_generic_validation_is_preserved(listed, door, params):
    reply = invoke(door, "echa_verify_ledger", params)
    assert reply["warning_card"]["code"] == "G6_E_INPUT_VALIDATION", reply
    reply = invoke(door, "unknown", {})
    assert reply["warning_card"]["code"] == "G6_E_INPUT_VALIDATION", reply


def test_five_codes_reach_selector_and_mcp_repair(listed):
    from g6.core import refusals
    from g6.core.selector import select
    from g6.mcp.repair import block
    from g6.skills import corpus
    cases = [("echa_example", {}, "G6_E_RESEARCH_ONLY", "person"),
             ("ahi_validate_locally", {"proposal": proposal("1")}, "G6_E_RESEARCH_INPUT_INVALID", "input"),
             ("echa_verify_ledger", {"ledger_jsonl": "bad"}, "G6_E_RESEARCH_LEDGER_BROKEN", "person"),
             ("mission_validate", {"fixture": "coding", "catalogue": {}}, "G6_E_RESEARCH_MISSION_FINDINGS", "person"),
             ("ahi_validate_locally", {**ahi_params(), "guard": []}, "G6_E_RESEARCH_NOT_VALIDATED", "person")]
    data = corpus.load()
    for op, params, code, fix_by in cases:
        reply = invoke("mcp", op, params)
        assert reply["warning_card"]["code"] == code, reply
        assert refusals.resolve(code, "research", data["refusals"]).fix_by == fix_by
        if code == "G6_E_RESEARCH_ONLY":
            # A successful draft's warning is not a refusal.
            assert block("g6_invoke", reply) is None
            continue
        repair = block("g6_invoke", reply)
        assert repair["code"] == code and repair["fix_by"] == fix_by, repair
        selected = select("research ledger and candidate guard", phase="diagnose", last_outcome=json.dumps(reply),
                          rerank="lexical")
        assert selected["remedy"]["code"] == code, selected
        assert selected["remedy"]["fix_by"] == fix_by, selected


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_certificate_verified_state_is_held_everywhere(listed, door):
    from g6.evidence import Artifact, MissionFacts, issue
    facts = MissionFacts(mission_sha="1"*64, mission_standard_sha="5"*64, standard_sha="5"*64,
                         predicates=("p",), standard_predicates=("p",))
    certificate = issue(facts, Artifact("a"*64, "agent", 1), [], []).as_dict()
    certificate["state"] = "verified"
    reply = invoke(door, "echa_certificate_view", {"certificate": certificate, "artifact_sha256": "a"*64})
    labelled(reply, "echa_certificate_view")
    assert reply["result"]["view"]["state"] == "qualified-draft", reply
