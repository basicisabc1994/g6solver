"""Repair 1: MCP credit survives neither content edits nor demotion replay; data caps precede echo."""
from dataclasses import replace
import json
import os

import pytest

from g6.core.ledger import ChainLedger, canonical
from g6.invariants import check_envelope
from g6.metaharness.surface import Surface
from tests.metaharness import _rig as rig
from tests._review_wimprover2 import test_credit as credit_rig
from tests._review_wimprover2.test_malformed import OPS, request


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
    assert reply["warning_card"]["code"] == "G6_E_META_WORKFLOW_INVALID"
    assert reply.get("withheld_count") == 1
    assert marker not in json.dumps(reply)
    assert not root.exists()


def test_ordinary_approval_credit_unchanged_through_mcp(approved):
    reply = request(fresh_surface(approved), "metaharness_propose", {"workflow": "arith"})
    assert_envelope(reply)
    assert reply["strategy_choice"]["credit"]["careful"]["approved"] == 1
    assert reply["strategy_choice"]["credit"]["brief"]["approved"] == 0
