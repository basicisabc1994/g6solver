# SPDX-License-Identifier: Apache-2.0
"""Repair 1: nested claims, no-op verdicts, issuance, and durable single-use races."""
from concurrent.futures import ThreadPoolExecutor
import ast
import json
from pathlib import Path
import re
import subprocess
import threading

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_solver_step_labels_are_capped_without_mutating_supplied_values():
    from g6.core.registry import get_registry

    output = {"completion_state": "verified", "nested": [
        {"reliability_label": "verified"}, {"completion_state": "blocked-escalated"},
        {"reliability_label": "unknown"}]}
    reply = get_registry().invoke("solver", "solve", {
        "goal": "What is 2 + 2?", "step_outputs": {"code_construction": output}}).unwrap()
    actual = next(s["output"] for s in reply["steps"] if s["step_name"] == "code_construction")
    assert actual["completion_state"] == "qualified-draft"
    assert actual["label_capped"] is True and "original_completion_state" not in actual  # LEAD NOTE 2026-12-09 (expose-inert review 2, ruling F3)
    assert actual["nested"][0]["reliability_label"] == "qualified-draft"
    assert actual["nested"][0]["label_capped"] is True and "original_reliability_label" not in actual["nested"][0]  # LEAD NOTE 2026-12-09 (expose-inert review 2, ruling F3)
    assert actual["nested"][1]["completion_state"] == "blocked-escalated"
    assert actual["nested"][2]["reliability_label"] == "qualified-draft"
    assert output["completion_state"] == "verified"
    assert output["nested"][0] == {"reliability_label": "verified"}


def test_unsuccessful_tightening_has_full_verdict_and_declared_code(monkeypatch):
    from g6.abstraction import ConcreteDomain, Library, __g6_refusals__
    from g6.abstraction import server

    order = [(7 * i) % 40 for i in range(40)]
    domain = ConcreteDomain.from_rows(
        [{"x": k / 39, "score": -(k / 39 - 0.3) ** 2} for k in order],
        objective="score", maximise=True,
        param_spec={"x": {"kind": "float", "low": 0.0, "high": 1.0}}, name="toy")
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {"toy": domain})
    monkeypatch.delenv(server.STATE_ENV, raising=False)

    def call(name, *args, **kwargs):
        fn = getattr(server, name)
        return json.loads(getattr(fn, "fn", fn)(*args, **kwargs))

    entry = call("evaluate_abstraction", json.dumps({"kind": "quotient", "radius": 0.1, "lipschitz": 0.0}),
                 domain="toy", budget=20)
    reply = call("tighten_abstraction", entry["entry_id"], budget=20)
    assert reply["new_entry"] is None and reply["tightening"]["tightened"] is False
    assert reply["completion_state"] in {"qualified-draft", "blocked-escalated"}
    assert reply["human_review_required"] is True
    assert reply["request_id"] and reply["run_id"]
    assert all(key in reply for key in ("evidence", "verification_report", "claims_ledger", "grounding_quality"))
    assert reply["warning_card"]["code"] == "G6_E_ABSTRACTION_NOT_TIGHTENED"
    assert "G6_E_ABSTRACTION_NOT_TIGHTENED" in __g6_refusals__


def test_issuance_patch_applies_and_removes_retired_detector():
    patch = ROOT / "tests/core/data/bound_hunks_expose.patch"
    subprocess.run(["git", "apply", "--check", str(patch)], cwd=ROOT, check=True, capture_output=True)
    target = "src/g6/epistemic_integrity/epistemic_integrity_block.py"
    sections = patch.read_text(encoding="utf-8").split("diff --git ")
    section = next((s for s in sections if s.startswith(f"a/{target} b/{target}\n")), None)
    assert section is not None, "issuance patch lacks the retired-detector repair"
    original = (ROOT / target).read_text(encoding="utf-8").splitlines(keepends=True)
    result, cursor = [], 0
    for hunk in re.split(r"(?m)^@@ ", section)[1:]:
        header, body = hunk.split("\n", 1)
        start = int(re.match(r"-(\d+)", header).group(1)) - 1
        result.extend(original[cursor:start])
        cursor = start
        for line in body.splitlines(keepends=True):
            if line.startswith((" ", "-")):
                assert original[cursor] == line[1:]
                cursor += 1
            if line.startswith((" ", "+")):
                result.append(line[1:])
    result.extend(original[cursor:])
    tree = ast.parse("".join(result))
    detectors = [kw.value.value for node in ast.walk(tree) if isinstance(node, ast.Call)
                 for kw in node.keywords if kw.arg == "detector" and isinstance(kw.value, ast.Constant)]
    assert "adjudication_at_tests" not in detectors


def _token_setup(monkeypatch, tmp_path):
    from g6.action_gating import native_ops, token_ops
    from g6.action_gating.token_store import ActionGatingStore

    store = ActionGatingStore(str(tmp_path / "ledger.db"))
    monkeypatch.setattr(native_ops, "_STORE", store)
    args = {"checkpoint": str(ROOT)}
    issued = token_ops.token_infer("action_gating", "issue_gate_token", token_ops.GateTokenInput(
        op_name="write_file", args=args)).unwrap()
    assert issued["authorized"] is True, issued
    token = token_ops.GateTokenInput(op_name="write_file", args=args, gate_token=issued["gate_token"],
                                    global_safety_approved=True, audit_available=True)
    return native_ops, token_ops, store, token


def test_eight_token_consumers_get_one_success_and_seven_replay_replies(monkeypatch, tmp_path):
    _, ops, store, token = _token_setup(monkeypatch, tmp_path)
    load = store.load_gate_authorization
    barrier = threading.Barrier(8)

    def simultaneous_load(value):
        record = load(value)
        barrier.wait(timeout=15)
        return record

    monkeypatch.setattr(store, "load_gate_authorization", simultaneous_load)
    with ThreadPoolExecutor(max_workers=8) as pool:
        replies = list(pool.map(lambda _: ops.token_infer("action_gating", "consume_gate_token", token).unwrap(),
                                range(8)))
    assert sum(r["completion_state"] == "qualified-draft" for r in replies) == 1, replies
    refusals = [r for r in replies if r["completion_state"] == "blocked-escalated"]
    assert len(refusals) == 7
    assert all(r["warning_card"]["code"] == "G6_E_GATE_TOKEN_INVALID" for r in refusals), refusals
    assert all("consumed" in r["error"]["message"] for r in refusals)


def test_busy_token_ledger_waits_for_lock_then_consumes(monkeypatch, tmp_path):
    _, ops, store, token = _token_setup(monkeypatch, tmp_path)
    started = threading.Event()

    def consume():
        started.set()
        return ops.token_infer("action_gating", "consume_gate_token", token).unwrap()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with store._lock:
            future = pool.submit(consume)
            assert started.wait(timeout=5)
            assert not future.done()
        assert future.result(timeout=15)["completion_state"] == "qualified-draft"


def test_ledger_lock_timeout_is_busy_and_leaves_token_usable(monkeypatch, tmp_path):
    from g6.action_gating import token_store

    _, ops, store, token = _token_setup(monkeypatch, tmp_path)
    monkeypatch.setattr(token_store, "LOCK_WAIT_SECONDS", 0.05)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with store._lock:
            reply = pool.submit(ops.token_infer, "action_gating", "consume_gate_token", token).result(timeout=5).unwrap()
    assert reply["warning_card"]["code"] == "G6_E_GATE_TOKEN_LEDGER_BUSY"
    assert reply["completion_state"] == "blocked-escalated"
    assert ops.token_infer("action_gating", "consume_gate_token", token).unwrap()["completion_state"] == "qualified-draft"


def test_sqlite_writer_contention_waits_then_consumes(monkeypatch, tmp_path):
    import sqlite3

    _, ops, store, token = _token_setup(monkeypatch, tmp_path)
    writer = sqlite3.connect(store._db_path)
    writer.execute("BEGIN IMMEDIATE")
    entered = threading.Event()
    consume = store.consume_gate_token

    def consuming(value):
        entered.set()
        return consume(value)

    monkeypatch.setattr(store, "consume_gate_token", consuming)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(ops.token_infer, "action_gating", "consume_gate_token", token)
            assert entered.wait(timeout=5)
            writer.rollback()
            assert future.result(timeout=15).unwrap()["completion_state"] == "qualified-draft"
    finally:
        writer.close()


@pytest.mark.parametrize("op", ["issue_gate_token", "consume_gate_token"])
def test_unreachable_token_ledger_is_an_unavailable_reply(monkeypatch, tmp_path, op):
    from g6.action_gating import native_ops, token_ops

    blocked = tmp_path / "regular-file"
    blocked.write_text("cannot contain a ledger", encoding="utf-8")
    monkeypatch.setenv("ACTION_GATING_STORE_PATH", str(blocked / "ledger.db"))
    monkeypatch.setattr(native_ops, "_STORE", None)
    reply = token_ops.token_infer("action_gating", op, token_ops.GateTokenInput(
        op_name="write_file", args={"checkpoint": str(ROOT)}, gate_token="unreachable",
        global_safety_approved=True, audit_available=True)).unwrap()
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["warning_card"]["code"] == "G6_E_DURABLE_POLICY_AUDIT_UNAVAILABLE"
    assert reply["request_id"] and reply["run_id"]
