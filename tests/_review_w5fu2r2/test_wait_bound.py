"""R2: an intervening corrections request adds a third lock wait to the tool."""
import hashlib
import json
import threading
import time

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord
from g6.mcp import workflow
from g6.workforce.receipt_store import _locked


def setup(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    project = workflow._project(str(repo))
    record = ProjectRecord(project)
    task = hashlib.sha256(b"r2-lock-task").hexdigest()
    record.start_run(task, "loop_session", "origin", baseline_sha256="a" * 64)
    (record.root / policy.CORRECTIONS).write_text(json.dumps({
        "schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": []}), encoding="utf-8")
    return str(repo), project, record


def run_held(tmp_path, monkeypatch, intervening):
    repo, project, record = setup(tmp_path)
    entered = threading.Event()
    real_expire = lifecycle.expire
    outcomes, other_errors = [], []

    def expire(p):
        entered.set()
        return real_expire(p)

    monkeypatch.setattr(lifecycle, "expire", expire)

    def tool():
        start = time.monotonic()
        outcomes.append((workflow.correct(repo), time.monotonic() - start))

    def other():
        try:
            lifecycle.apply_corrections(project)
        except OSError as exc:
            other_errors.append(type(exc).__name__)

    with _locked(record.root / policy.RECEIPTS):
        worker = threading.Thread(target=tool)
        worker.start()
        assert entered.wait(5)
        competitor = None
        if intervening:
            # A second real corrections request takes C while the tool is still in expiry's R wait.
            time.sleep(4)
            competitor = threading.Thread(target=other)
            competitor.start()
        worker.join(30)
        if competitor:
            competitor.join(10)
    worker.join(10)
    if competitor:
        competitor.join(10)
    assert not worker.is_alive() and (competitor is None or not competitor.is_alive())
    assert outcomes[0][0]["result"] == {"status": "incomplete"}
    assert other_errors == (["TimeoutError"] if intervening else [])
    return outcomes[0][1]


def test_r2_1_correct_tool_obeys_the_documented_twice_timeout_bound(home, tmp_path, monkeypatch):
    took = run_held(tmp_path, monkeypatch, intervening=True)
    # LEAD NOTE 2026-12-02 (ruling R2-1): the waits are distinct locks (expiry's receipt lock, then corrections, then
    # receipts) and stay; the policy now states up to three times the lock's timeout for g6_workflow_correct.
    assert took < 3 * 5 * 1.25, f"g6_workflow_correct waited {took:.2f}s; documented bound is 3 x 5s"
    from pathlib import Path
    policy_text = " ".join((Path(__file__).resolve().parents[2] / "docs" / "product_global_specs"
                            / "workflow_storage_policy.md").read_text(encoding="utf-8").split())
    assert "up to three times the lock's timeout for g6_workflow_correct" in policy_text


def test_r2_1_control_without_an_intervening_corrections_wait(home, tmp_path, monkeypatch):
    took = run_held(tmp_path, monkeypatch, intervening=False)
    assert 9.5 <= took < 12.5
