"""Repair 1: MCP credit survives neither content edits nor demotion replay; data caps precede echo."""
from dataclasses import MISSING, fields, is_dataclass, replace
import asyncio
import json
import os

import pytest

from g6.core.ledger import ChainLedger, canonical
from g6.invariants import check_envelope
from g6.metaharness.surface import Surface
from tests.metaharness import _rig as rig
from tests._review_wimprover2 import test_credit as credit_rig
from tests._review_wimprover2.test_malformed import OPS, request, server_for


approved = credit_rig.approved


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch, no_real_host_program):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "host-state"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", "metaharness")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setenv("FASTMCP_CHECK_FOR_UPDATES", "off")
    monkeypatch.setenv("FASTMCP_ENV_FILE", os.devnull)
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.delenv("G6_METAHARNESS", raising=False)


class CallableList(list):
    def __call__(self):
        raise AssertionError("data must never be called")


def assert_envelope(reply):
    assert {"completion_state", "warning_card", "evidence", "request_id", "run_id"} <= reply.keys()
    assert check_envelope(reply) == []


def fresh_surface(approved):
    surface, wf, careful, brief, _, _ = approved
    return Surface({"arith": {"workflow": wf, "workspace": surface.harness("arith").workspace,
                              "strategies": [careful, brief], "clock": rig.Clock()}})


@pytest.mark.parametrize("field,value", [("strategy", "brief"), ("proposer", "someone else"),
                                         ("diff", {"summary": "rewritten"}), ("failures_seen", 999),
                                         ("extra_summary", "added after approval"),
                                         ("_id", "edited metadata"), ("_kind", "edited metadata")])
@pytest.mark.parametrize("kind", ["proposal", "candidate"])
def test_edited_whole_proposal_summary_has_no_credit_through_mcp(approved, field, value, kind):
    surface = approved[0]
    mh = surface.harness("arith")
    path = mh.workspace / "ledger.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    path.unlink()
    chain = ChainLedger(path)
    for row in rows:
        if row["kind"] == kind and row["body"].get("strategy") == "careful":
            row["body"][field] = value
        chain.append(row["kind"], row["id"], row["body"])
    reply = request(fresh_surface(approved), "metaharness_propose", {"workflow": "arith"})
    assert_envelope(reply)
    assert sum(v["approved"] for v in reply["strategy_choice"]["credit"].values()) == 0


def test_replayed_pre_demotion_store_has_no_credit_through_mcp(approved):
    from g6.metaharness import monitor

    surface, wf, _, _, _, _ = approved
    mh = surface.harness("arith")
    path = mh.workspace / "store.jsonl"
    before = path.read_bytes()
    for index in range(monitor.pairs_to_detect(1.0, wf.policy.demote_alpha) + 1):
        mh.ledger.append("run", f"repair-audit-{index}", {
            "workflow_digest": wf.digest(), "profile_digest": mh.store.versions()[1]["profile_digest"],
            "purpose": "audit", "completion_state": "qualified-draft", "head_version": 1, "difference": 1.0})
    assert mh.monitor()["warning_card"]["code"] == "G6_E_META_DRIFT_DEMOTED"
    path.write_bytes(before)
    reply = request(fresh_surface(approved), "metaharness_propose", {"workflow": "arith"})
    assert_envelope(reply)
    assert reply["strategy_choice"]["credit"]["careful"]["approved"] == 0


@pytest.mark.parametrize("damage", ["missing", "unreadable", "truncated", "tail-cut", "missing-checkpoint"])
def test_uncertain_demotion_ledger_has_no_credit_through_mcp(approved, damage):
    from g6.metaharness.api import confirmations_path

    surface = approved[0]
    workspace = surface.harness("arith").workspace
    confirmation = confirmations_path(workspace)
    path = confirmation.parent.parent / "credit" / (confirmation.stem + ".jsonl")
    assert path.is_file(), "approval must establish a separate host credit ledger"
    if damage == "missing":
        path.unlink()
    elif damage == "unreadable":
        path.write_bytes(b"\xff")
    elif damage == "tail-cut":
        path.write_bytes(b"".join(path.read_bytes().splitlines(keepends=True)[:-1]))
    elif damage == "missing-checkpoint":
        path.with_suffix(".head.json").unlink()
    else:
        path.write_bytes(b"")
    reply = request(fresh_surface(approved), "metaharness_propose", {"workflow": "arith"})
    assert_envelope(reply)
    assert reply["strategy_choice"]["credit"]["careful"]["approved"] == 0
    if damage == "missing":
        assert not path.exists(), "a credit read/proposal must not recreate missing revocation history"


@pytest.mark.parametrize("tool,extra", OPS, ids=[op[0] for op in OPS])
@pytest.mark.parametrize("payload", ["floats", "callable", "key", "strategy-name", "strategy-data", "space"])
def test_invalid_data_withheld_before_echo_on_every_mcp_op(tmp_path, tool, extra, payload):
    wf, _ = rig.build(7)
    marker = "WITHHELD_REPAIR1_"
    floats = [1.2345678901234567e+100] * 50_000
    assert len(canonical(floats).encode("utf-8")) > 1_048_576
    entry = {"workflow": wf, "workspace": tmp_path / "ws"}
    name = "arith"
    if payload in ("floats", "callable"):
        value = floats if payload == "floats" else CallableList([marker * 90_000])
        case = replace(wf.suite.held_out[0], expected=value)
        entry["workflow"] = replace(wf, suite=replace(wf.suite, held_out=(case, *wf.suite.held_out[1:])))
    elif payload == "key":
        name = marker * 90_000
    elif payload == "strategy-name":
        entry["strategies"] = [credit_rig.Fixed(marker * 90_000, "Be brief.")]
    elif payload == "strategy-data":
        entry["strategies"] = [credit_rig.Fixed("careful", CallableList([marker * 90_000]))]
    else:
        entry["space"] = {"prompt": floats}
    reply = request(Surface({name: entry}, workflow_root=tmp_path / "workflows"),
                    tool, {"workflow": "arith", **extra})
    assert_envelope(reply)
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["warning_card"]["code"] == "G6_E_META_WORKFLOW_INVALID"
    assert reply.get("withheld_count") == 1
    assert marker not in json.dumps(reply)
    assert "1.2345678901234567" not in json.dumps(reply)
    assert "declared:" not in json.dumps(reply)


@pytest.mark.parametrize("value", [CallableList(["small"]), b"bytes", {"not-json"}, object()])
def test_non_json_data_is_refused_even_under_cap_through_mcp(tmp_path, value):
    wf, _ = rig.build(7)
    case = replace(wf.suite.held_out[0], expected=value)
    wf = replace(wf, suite=replace(wf.suite, held_out=(case, *wf.suite.held_out[1:])))
    reply = request(Surface({"arith": {"workflow": wf, "workspace": tmp_path / "ws"}}),
                    "metaharness_inspect", {"workflow": "arith"})
    assert_envelope(reply)
    assert reply["warning_card"]["code"] == "G6_E_META_WORKFLOW_INVALID"


def test_under_cap_payload_remains_usable_through_mcp(tmp_path):
    wf, _ = rig.build(7)
    # Above the old six-times-character estimate, below the canonical-byte cap.
    case = replace(wf.suite.held_out[0], expected="ordinary " * 24_000)
    wf = replace(wf, suite=replace(wf.suite, held_out=(case, *wf.suite.held_out[1:])))
    surface = Surface({"arith": {"workflow": wf, "workspace": tmp_path / "ws"}})
    reply = request(surface, "metaharness_inspect", {"workflow": "arith"})
    assert_envelope(reply)
    assert reply["warning_card"]["code"] == "G6_E_META_INSPECT"
    assert reply["versions"] == []


def test_over_cap_start_is_withheld_before_creation_through_mcp(tmp_path):
    marker = "WITHHELD_REPAIR1_"
    root = tmp_path / "workflows"
    specification = {"name": "arith", "task": "Compute {input}",
                     "cases": [{"input": "one", "expected": "1"}, {"input": "two", "expected": "2"}],
                     "baseline_code": {"main.py": marker * 90_000}}
    reply = request(Surface(workflow_root=root), "metaharness_start",
                    {"specification_json": json.dumps(specification)})
    assert_envelope(reply)
    # LEAD NOTE 2026-12-09 (wimp-fu-b repair 2, own tests): repair 2's canonical-bytes boundary refusal is the
    # ruled reply (it replaces withheld_count): blocked, stable code top-level and on the card, measured over the
    # cap, no content, no evidence, and nothing created.
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["code"] == reply["warning_card"]["code"] == "G6_E_META_WORKFLOW_INVALID"
    assert reply["measured_bytes"] > reply["cap_bytes"] == 1_048_576
    assert marker not in canonical(reply)
    assert reply["evidence"] == []
    assert not root.exists()


def test_ordinary_approval_credit_unchanged_through_mcp(approved):
    reply = request(fresh_surface(approved), "metaharness_propose", {"workflow": "arith"})
    assert_envelope(reply)
    assert reply["strategy_choice"]["credit"]["careful"]["approved"] == 1
    assert reply["strategy_choice"]["credit"]["brief"]["approved"] == 0


MALFORMED_STRATEGIES = [[None], ["invalid"], {"careful": {}}, 42]


def malformed_surface(tmp_path, strategies):
    wf, _ = rig.build(7)
    return Surface({"arith": {"workflow": wf, "workspace": tmp_path / "ws", "strategies": strategies}},
                   workflow_root=tmp_path / "workflows")


@pytest.mark.parametrize("strategies", MALFORMED_STRATEGIES)
def test_malformed_strategies_preserve_the_harness_handle(tmp_path, strategies):
    from g6.metaharness.api import MetaHarness

    surface = malformed_surface(tmp_path, strategies)
    assert isinstance(surface.harness("arith"), MetaHarness)


@pytest.mark.parametrize("strategies", MALFORMED_STRATEGIES)
@pytest.mark.parametrize("operation", ["confirm", "propose", "inspect", "run"])
def test_malformed_strategies_are_refused_on_the_harness_operation(tmp_path, strategies, operation):
    mh = malformed_surface(tmp_path, strategies).harness("arith")
    if operation == "confirm":
        reply = mh.confirm("Ada")
    elif operation == "propose":
        reply = mh.propose(credit_rig.Fixed("careful", "CAREFUL"))
    elif operation == "run":
        reply = mh.run("What is 1+1?")
    else:
        reply = mh.inspect()
    assert_envelope(reply)
    assert reply["warning_card"]["code"] == "G6_E_META_WORKFLOW_INVALID"
    assert not (tmp_path / "ws").exists(), "refused operations must not initialize a workspace"


@pytest.mark.parametrize("strategies", MALFORMED_STRATEGIES)
@pytest.mark.parametrize("tool,extra", OPS, ids=[op[0] for op in OPS])
@pytest.mark.usefixtures("declared_mcp_grants")
def test_malformed_strategies_are_refused_on_every_mcp_operation(tmp_path, strategies, tool, extra):
    surface = malformed_surface(tmp_path, strategies)
    arguments = {"workflow": "arith", **extra}
    if tool == "metaharness_confirm":
        from fastmcp import Client

        # Exercise confirmation of the actual workflow, through the client's digest check.
        arguments["workflow_digest"] = surface._config["arith"]["workflow"].digest()
        async def answer(message, response_type, params, context):
            return response_type(value="Ada")

        async def flow():
            async with Client(server_for(surface), elicitation_handler=answer) as client:
                result = await client.call_tool(tool, arguments, raise_on_error=False)
                assert not result.is_error
                return result.data if isinstance(result.data, dict) else result.structured_content

        reply = asyncio.run(flow())
    else:
        reply = request(surface, tool, arguments)
    assert_envelope(reply)
    assert reply["warning_card"]["code"] == "G6_E_META_WORKFLOW_INVALID"


def test_workspace_less_entry_keeps_the_default_workspace(tmp_path):
    from g6.core.storage import state_path
    from g6.metaharness.api import MetaHarness

    wf, _ = rig.build(7)
    surface = Surface({"arith": {"workflow": wf}}, workflow_root=tmp_path / "workflows")
    mh = surface.harness("arith")
    assert isinstance(mh, MetaHarness)
    assert mh.workspace == state_path("metaharness", "arith").resolve()
    reply = surface.confirm("arith", wf.digest(), answer="Ada")
    assert_envelope(reply)
    assert reply["warning_card"]["code"] == "G6_E_META_CONFIRMED"
    reply = surface.propose("arith", session="correction", profile={"prompt": "CAREFUL"})
    assert_envelope(reply)
    assert reply["warning_card"]["code"] == "G6_E_META_PROPOSED"


def test_workspace_less_missing_model_keeps_its_code_and_remedy(tmp_path):
    from g6.core.llm import NoModel
    from g6.metaharness import FailureTraceStrategy
    from tests.metaharness._merge_rig import harness

    mh, _ = harness(tmp_path / "measures", missing=True)
    surface = Surface({"measures": {"workflow": mh.workflow, "strategy": FailureTraceStrategy(NoModel())}},
                      workflow_root=tmp_path / "workflows")
    surface._harnesses["measures"] = mh
    reply = surface.propose("measures", session="correction")
    assert_envelope(reply)
    assert reply["code"] == reply["warning_card"]["code"] == "G6_E_NO_MODEL"
    remedy = "set G6_LLM_PROVIDER or pass an LLMCaller"
    assert remedy in reply["message"]
    assert remedy in reply["next_action"]
    assert len(mh.store.versions()) == 1


# Frozen from schema.py at 8fbc8bd1: optional means a constructor default/default factory,
# not merely a nullable annotation. The entry's only required field was workflow.
BASE_OPTIONAL_FIELDS = {
    "Objective": "tolerance bound unit reference provenance confirmed weight",
    "EvidencePolicy": ("min_cases min_discordant alpha max_evaluations call_tolerance max_eval_model_calls "
                       "demote_alpha looks false_accept_margin staged_evaluation cost_margin"),
    "SuiteCase": "meta",
    "Suite": "provenance selection",
    "Capability": "loss_scale confirmed_by description",
    "Model": "max_calls_per_run paid adapter_loader usage",
    "PipelineStep": "authority effect mandatory args",
    "PatchEvidence": "safety_violations injection_resilience_not_worse evaluator_confidence checked_by",
    "Workflow": ("objectives policy optional_checks steps audit_floor version capabilities held_out_vault "
                 "pipeline_steps code_root accept_risky examples feedback promotion_policy patch_evaluator"),
    "Budgets": "max_model_calls max_wall_clock_s max_output_chars",
    "Profile": ("routing budgets prompt skill_text hints context_budget_chars extra_checks pipeline retries "
                "prompt_layout distillates code adapter exemplars"),
    "Proposal": "strategy claim source_run_ids diff parent_digests",
}
BASE_REQUIRED_FIELDS = {
    "Objective": "name direction",
    "EvidencePolicy": "",
    "SuiteCase": "case_id input expected",
    "Suite": "dev held_out",
    "Capability": "name effect",
    "Model": "caller",
    "PipelineStep": "name component op run",
    "PatchEvidence": "base_digest candidate_digest",
    "Workflow": "name task checks oracle suite models",
    "Budgets": "",
    "Profile": "",
    "Proposal": "base_digest candidate proposer",
}


def test_base_optional_field_inventory_stays_optional_through_registry_validation():
    from g6.core.llm import NoModel
    from g6.metaharness import FailureTraceStrategy, schema

    for name, optional in BASE_OPTIONAL_FIELDS.items():
        cls = getattr(schema, name)
        if is_dataclass(cls):
            actual = {f.name for f in fields(cls) if f.default is not MISSING or f.default_factory is not MISSING}
            all_fields = {f.name for f in fields(cls)}
        else:
            actual = {name for name, f in cls.model_fields.items() if not f.is_required()}
            all_fields = set(cls.model_fields)
        assert actual == set(optional.split()), name
        assert all_fields - actual == set(BASE_REQUIRED_FIELDS[name].split()), name
    # Exercise omission, including all runtime slots' defaults, at the new validation boundary.
    minimal = schema.Workflow(
        "minimal", "Compute {input}", (rig.NUMBER,), rig.oracle,
        schema.Suite((schema.SuiteCase("d", "1+1", "2"),), (schema.SuiteCase("h", "2+2", "4"),)),
        {"local": schema.Model(NoModel())})
    assert schema.workflow_configuration_problem({"minimal": {"workflow": minimal}}) is None
    assert schema.workflow_configuration_problem({"minimal": {
        "workflow": minimal, "strategy": FailureTraceStrategy(NoModel())}}) is None


@pytest.mark.parametrize("explicit_workspace", [False, True])
def test_omitted_routing_keeps_confirmed_routes_through_decision(tmp_path, explicit_workspace):
    from g6.core.storage import state_path
    from g6.metaharness import Profile

    wf, _ = rig.build(7)
    wf = replace(wf, models={**wf.models, "alternate": wf.models["local"]})
    entry = {"workflow": wf}
    if explicit_workspace:
        entry["workspace"] = tmp_path / "ws"

    def fresh():
        return Surface({"arith": entry}, workflow_root=tmp_path / "workflows")

    surface = fresh()
    mh = surface.harness("arith")
    workspace = tmp_path / "ws" if explicit_workspace else state_path("metaharness", "arith")
    assert mh.workspace == workspace.resolve()
    initial = Profile(routing={"answer": "alternate"}, retries=1)
    assert mh.confirm("Ada", initial=initial)["code"] == "G6_E_META_CONFIRMED"
    supplied = {"prompt": "CAREFUL"}
    proposed = surface.propose("arith", session="correction-step2", profile=supplied)
    assert_envelope(proposed)
    assert proposed["code"] == "G6_E_META_PROPOSED", proposed
    candidate = proposed["proposal"]["candidate"]
    assert candidate["routing"] == {"answer": "alternate"}
    assert candidate["retries"] == 0, "only omitted routing inherits from the active profile"
    assert supplied == {"prompt": "CAREFUL"}
    proposal_digest = proposed["proposal_digest"]
    evaluated = fresh().evaluate("arith", proposal_digest)
    assert_envelope(evaluated)
    assert evaluated["code"] == "G6_E_META_EVALUATED", evaluated
    decided = fresh().decide("arith", evaluated["report_digest"], proposal_digest)
    assert_envelope(decided)
    assert decided["decision"]["proposal_digest"] == proposal_digest


@pytest.mark.parametrize("routing", [{}, {"answer": "undeclared"}])
def test_explicit_invalid_routing_is_not_defaulted(tmp_path, routing):
    wf, _ = rig.build(7)
    surface = Surface({"arith": {"workflow": wf}}, workflow_root=tmp_path / "workflows")
    assert surface.confirm("arith", wf.digest(), answer="Ada")["code"] == "G6_E_META_CONFIRMED"
    reply = surface.propose("arith", session="correction-step2", profile={"prompt": "CAREFUL", "routing": routing})
    assert_envelope(reply)
    assert reply["code"] == "G6_E_META_SCHEMA"
