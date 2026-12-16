from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextvars import Context
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess

import pytest


@pytest.fixture(autouse=True)
def safety(monkeypatch, tmp_path):
    # Keep every file in this review's basetemp and prevent accidental external effects.
    import g6
    assert Path(g6.__file__).resolve().is_relative_to(Path.cwd() / "src"), g6.__file__
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.delenv("G6_ECHA_RESEARCH", raising=False)
    monkeypatch.delenv("G6_MISSION_BRIDGE", raising=False)
    def forbidden(*args, **kwargs):
        raise AssertionError("review safety: network/process/model call attempted")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(subprocess.Popen, "__init__", forbidden)
    from g6.core import host_models
    monkeypatch.setattr(host_models, "find_program", lambda *a, **k: None)
    from g6.core import llm
    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())


@pytest.fixture
def listed(monkeypatch):
    if importlib.util.find_spec("g6.research.component") is None:
        pytest.skip("component does not exist at this revision; adapter test not applicable")
    from g6.core import registry
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    from g6.mcp import catalogue
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})


def invoke(op, params=None, door="python"):
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params or {}))
    import g6
    return g6.invoke("research", op, params or {})


def proposal():
    return dict(proposal_id="p", proposer="agent-a", source_case_ids=["c"], target_component="guards",
                intended_change="flag drop", predicted_benefit="flag drops", falsifiers=["miss"],
                test_plan="controls", candidate_hash="a" * 64, baseline_hash="b" * 64,
                transfer_hypothesis="other schemas", cost_cap=1, rollback="remove rule")


def ahi_params():
    return {"proposal": proposal(), "controls": [
        {"name": "bad", "kind": "negative", "case": {"drop": True}, "authored_by": "evaluator"},
        {"name": "good", "kind": "positive", "case": {"drop": False}, "authored_by": "evaluator"}],
        "guard": [{"field": "drop", "op": "equals", "value": True}]}


def assert_refusal(reply, code):
    assert reply["completion_state"] == "blocked-escalated", reply
    assert not reply["ok"], reply
    assert reply["warning_card"]["code"] == code, reply


def test_find_routes_to_the_door_describe_can_run(listed):
    from g6.core import discovery
    from g6.mcp import describe_reply
    assert len(describe_reply("research")["ops"]) == 7
    assert invoke("echa_example")["ok"]
    row = discovery.find("research claim ledger", names=["research"])[0]
    assert row["runnable"] is True and row["via"] == "g6_invoke", row


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_deep_ledger_returns_research_refusal(listed, door):
    text = "[" * 1500 + "0" + "]" * 1500
    reply = invoke("echa_verify_ledger", {"ledger_jsonl": text}, door)
    assert_refusal(reply, "G6_E_RESEARCH_LEDGER_BROKEN")


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_surrogate_ledger_returns_refusal_and_cleans_scratch(listed, door):
    reply = invoke("echa_verify_ledger", {"ledger_jsonl": "\ud800"}, door)
    assert_refusal(reply, "G6_E_INPUT_VALIDATION")
    assert not list(Path(os.environ["G6_HOME"]).rglob("*.jsonl"))


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_oversized_cost_returns_input_refusal(listed, door):
    params = ahi_params()
    params["proposal"]["cost_cap"] = 10 ** 400
    reply = invoke("ahi_validate_locally", params, door)
    assert_refusal(reply, "G6_E_RESEARCH_INPUT_INVALID")


def malformed_standard_ledger():
    from g6.core.ledger import ChainLedger
    ledger = ChainLedger()
    ledger.append("standard", "s", {"standard_sha256": []})
    ledger.append("claim", "c", {})
    return "".join(json.dumps(row) + "\n" for row in ledger.entries())


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims"])
def test_malformed_standard_is_a_research_refusal(listed, door, op):
    reply = invoke(op, {"ledger_jsonl": malformed_standard_ledger()}, door)
    assert_refusal(reply, "G6_E_RESEARCH_LEDGER_BROKEN")


def test_underlying_ledger_handles_malformed_standard(tmp_path):
    # Applies before the component existed; distinguish an inherited reader bug.
    from g6.research.echa import Ledger
    path = tmp_path / "malformed.jsonl"
    path.write_text(malformed_standard_ledger(), encoding="utf-8")
    assert Ledger.audit(path)


def test_underlying_proposal_rejects_oversized_cost():
    # Applies before the component existed; an invalid cost should be a ValueError.
    from g6.research.ahi import AdaptationProposal
    with pytest.raises(ValueError):
        AdaptationProposal(**{**proposal(), "cost_cap": 10 ** 400})


def test_refusal_codes_layers_and_seven_ops(listed):
    from g6.core import refusals, discovery
    from g6.research import component
    assert set(discovery.ops("research")) == set(component._RUN) == set(component._OPS)
    cases = [("echa_example", {}, "G6_E_RESEARCH_ONLY", "person"),
             ("echa_verify_ledger", {}, "G6_E_RESEARCH_INPUT_INVALID", "input"),
             ("echa_verify_ledger", {"ledger_jsonl": "bad"}, "G6_E_RESEARCH_LEDGER_BROKEN", "person"),
             ("mission_validate", {"fixture": "coding", "catalogue": {}}, "G6_E_RESEARCH_MISSION_FINDINGS", "person"),
             ("ahi_validate_locally", {**ahi_params(), "guard": []}, "G6_E_RESEARCH_NOT_VALIDATED", "person")]
    for op, params, code, who in cases:
        reply = invoke(op, params)
        assert reply["warning_card"]["code"] == code
        declaration = refusals.layer(code)
        assert declaration.owner == "layer:research" and declaration.fix_by == who
    assert not invoke("ahi_decide_promotion")["ok"]


def test_flags_reset_on_exception_nested_calls_and_threads(listed, monkeypatch):
    from g6.research import component
    from g6.research.ahi import flag as ahi
    from g6.research.mission_bridge import flag as bridge
    def disabled():
        for flag in (ahi, bridge):
            assert not flag.research_enabled()
            with pytest.raises(flag.ResearchDisabled):
                flag.require_research()
    disabled()
    real = component._RUN["echa_example"]
    def nested(data):
        ahi.require_research()
        bridge.require_research()
        assert invoke("mission_validate", {"fixture": "coding"})["ok"]
        assert_refusal(invoke("mission_validate", {"mission": {"mission_id": "bad"}}),
                       "G6_E_RESEARCH_INPUT_INVALID")
        ahi.require_research()
        bridge.require_research()
        Context().run(disabled)
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(disabled).result()
        raise RuntimeError("synthetic evaluator failure")
    monkeypatch.setitem(component._RUN, "echa_example", nested)
    with pytest.raises(RuntimeError, match="synthetic evaluator failure"):
        invoke("echa_example")
    disabled()
    monkeypatch.setitem(component._RUN, "echa_example", real)
    assert invoke("echa_example")["ok"]
    disabled()


def test_direct_imports_remain_disabled():
    from g6.research.ahi import flag as ahi
    from g6.research.mission_bridge import flag as bridge
    for flag in (ahi, bridge):
        assert not flag.research_enabled()
        with pytest.raises(flag.ResearchDisabled):
            flag.require_research()


def test_existing_environment_opt_in_is_preserved(listed, monkeypatch):
    from g6.research.ahi import flag as ahi
    from g6.research.mission_bridge import flag as bridge
    monkeypatch.setenv(ahi.FLAG, "yes")
    monkeypatch.setenv(bridge.FLAG, "true")
    assert invoke("mission_validate", {"fixture": "coding"})["ok"]
    assert invoke("ahi_validate_locally", ahi_params())["ok"]
    assert os.environ[ahi.FLAG] == "yes" and os.environ[bridge.FLAG] == "true"
    ahi.require_research()
    bridge.require_research()


def test_scratch_clean_after_success_refusal_and_error(listed, monkeypatch):
    from g6.research.echa import Ledger
    home = Path(os.environ["G6_HOME"])
    example = invoke("echa_example")["result"]["ledger_jsonl"]
    assert invoke("echa_verify_ledger", {"ledger_jsonl": example})["ok"]
    assert_refusal(invoke("echa_evaluate_claims", {"ledger_jsonl": "bad"}), "G6_E_RESEARCH_LEDGER_BROKEN")
    def broken(*a, **k):
        raise RuntimeError("injected audit error")
    monkeypatch.setattr(Ledger, "audit", broken)
    with pytest.raises(RuntimeError, match="injected audit error"):
        invoke("echa_verify_ledger", {"ledger_jsonl": example})
    assert not list(home.rglob("*.jsonl"))


def junction(target, link):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def test_static_scratch_link_is_not_followed(listed, tmp_path):
    home = Path(os.environ["G6_HOME"])
    outside = tmp_path / "outside-home"
    outside.mkdir()
    (home / "research").mkdir(parents=True)
    junction(outside, home / "research/scratch")
    # LEAD NOTE 2026-12-09 (research-comp r1, ruling F2): the refused static link is now a research refusal
    # envelope with a stable code, not a raised PathRefused; the not-followed check below is unchanged.
    reply = invoke("echa_verify_ledger", {"ledger_jsonl": "bad"})
    assert reply["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID", reply
    assert not list(outside.iterdir())


def test_scratch_link_swap_does_not_write_outside_home(listed, monkeypatch, tmp_path):
    # Deterministic filesystem race: directory is replaced after state_path's check,
    # just before open creates the file. All destinations stay inside this review.
    # LEAD NOTE 2026-12-17 (Repair 4): target _ledger_file's current creation call;
    # tempfile.mkstemp was replaced. Keep the link swap and outside-write check.
    from g6.research import component
    home = Path(os.environ["G6_HOME"])
    outside = tmp_path / "outside-home"
    outside.mkdir()
    assert not outside.is_relative_to(home)
    real = open
    wrote_outside = []
    def swapped(path, *args, **kwargs):
        folder = Path(path).parent
        folder.rmdir()
        junction(outside, folder)
        stream = real(path, *args, **kwargs)
        wrote_outside.extend(outside.iterdir())
        return stream
    monkeypatch.setattr(component, "open", swapped, raising=False)
    reply = invoke("echa_verify_ledger", {"ledger_jsonl": "bad"})
    assert_refusal(reply, "G6_E_RESEARCH_LEDGER_BROKEN")
    assert not wrote_outside, f"scratch created outside G6_HOME: {wrote_outside}"


def test_static_link_returns_labelled_refusal(listed, tmp_path):
    home = Path(os.environ["G6_HOME"])
    outside = tmp_path / "outside-home"
    outside.mkdir()
    (home / "research").mkdir(parents=True)
    junction(outside, home / "research/scratch")
    reply = invoke("echa_verify_ledger", {"ledger_jsonl": "bad"})
    assert reply["completion_state"] == "blocked-escalated" and not reply["ok"]
    assert reply["result"]["label"] == "research"


def test_caller_named_path_is_not_read(listed, tmp_path):
    path = tmp_path / "ledger.jsonl"
    path.write_text(invoke("echa_example")["result"]["ledger_jsonl"], encoding="utf-8")
    assert_refusal(invoke("echa_verify_ledger", {"ledger_jsonl": str(path)}), "G6_E_RESEARCH_LEDGER_BROKEN")
    assert_refusal(invoke("echa_verify_ledger", {"path": str(path)}), "G6_E_INPUT_VALIDATION")


def test_replay_is_data_only_and_checked_door_holds_verified(listed):
    params = {"fixture": "coding"}
    reply = invoke("mission_replay", params)
    assert reply["ok"] and reply["completion_state"] == "qualified-draft"
    assert reply["result"]["trace"]["ran_operations"] == 0
    for op, params in [("echa_example", {}), ("mission_validate", {"fixture": "coding"}),
                       ("ahi_validate_locally", ahi_params())]:
        assert invoke(op, params)["completion_state"] == "qualified-draft"
