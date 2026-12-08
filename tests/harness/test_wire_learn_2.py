# SPDX-License-Identifier: Apache-2.0
"""0.5.0 wiring, items 2 and 3 (owner direction 2026-12-09: no functionality present but not accessible; lead rulings
of the same day), from the user's door: ``g6_invoke`` over the MCP server in process.

Item 2: the design mission's step (``algorithm_design.autonomous_step``). The calling agent writes the candidate and
G6 runs the mission's own confined test, check and repair ladder on it (``autonomous.run_agent``): a pass, a
counterexample with what the next repair should address, or a refusal, with the stop state. The op is sensitive: it is
refused without the person's allowance, and a run no boundary confines is refused before it starts.

Item 3: the maintenance controller's dry run (``self_maintenance.cycle``): the next cycle planned (ticket, budget,
pacing and the approval it would need), with no engineer started; a live cycle refuses, needing the mission container.

The ladder test stands in for the confined runner (its runs computed in process); one test runs the step for real in
an AppContainer (``confined_python``), and skips where none can confine a run. No model is called.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
from pathlib import Path

import pytest

fastmcp = pytest.importorskip("fastmcp")
from fastmcp import Client  # noqa: E402

from g6.invariants import check_envelope  # noqa: E402
from g6.mcp import build_server  # noqa: E402

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")

ALLOW = "algorithm_design.autonomous_step"
BROKEN = "def double(x):\n    return x + x + 1\n"
STILL_BROKEN = "def double(x):\n    return x + x + 2\n"
FIXED = "def double(x):\n    return x + x\n"
OTHER = "def double(x):\n    return 2 * x\n"
TEST = "from app.logic import double\n\n\ndef test_double():\n    assert double(2) == 4\n"
TEST_ID = "tests/test_logic.py::test_double"


def _data(reply) -> dict:
    return reply.data if isinstance(reply.data, dict) else reply.structured_content


def _call(tool: str, **arguments) -> dict:
    async def flow():
        async with Client(build_server()) as client:
            return _data(await client.call_tool(tool, arguments))

    return asyncio.run(flow())


def _invoke(component: str, op: str, params: dict) -> dict:
    return _call("g6_invoke", component=component, op=op, params_json=json.dumps(params))


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=g6 test", "-c", "user.email=test@example.invalid", "-c",
                    "commit.gpgsign=false", "-c", "core.autocrlf=false", *args], cwd=repo, check=True,
                   capture_output=True)


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "app").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "app" / "__init__.py").write_bytes(b"")
    (repo / "app" / "logic.py").write_bytes(BROKEN.encode())
    (repo / "tests" / "test_logic.py").write_bytes(TEST.encode())
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    return repo


def _step(repo: Path, candidate: str, **more) -> dict:
    """The step's parameters: the problem, the frozen intent and scope, and the calling agent's candidate."""
    return {"repo": str(repo), "files": {"app/__init__.py": "", "app/logic.py": BROKEN}, "package": "app",
            "target_path": "app/logic.py", "tests": [TEST_ID],
            "requirements": [{"id": "r1", "text": "double(x) is 2x", "authority": "stated", "source": "person"}],
            "obligations": [{"id": "o1", "requirement_id": "r1", "expectation": "tests/test_logic.py passes",
                             "oracle_source": "person", "normative": True}],
            "environment_digest": "env1", "representations": ["sequence"], "target": "membership",
            "device": {"ram_bytes": 1_000_000, "max_operations": 1_000_000}, "dimensions": {"n": 50},
            "mode": "swe", "max_attempts": 2, "timeout_per_run_s": 120,
            "candidate": {"source": candidate, "algorithm_id": "swe_refactor", "explanation": "the agent's repair"},
            **more}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("G6_ALLOW_UNCONFINED", raising=False)
    return tmp_path / "home"


# -- item 2: algorithm_design.autonomous_step --------------------------------------------------------------------------


def test_the_step_is_sensitive_and_refused_without_the_persons_allowance(home, tmp_path, monkeypatch):
    from g6.workforce import repo_tests

    monkeypatch.delenv("G6_MCP_SENSITIVE", raising=False)
    ran = []
    monkeypatch.setattr(repo_tests, "run", lambda *a, **k: ran.append(k))
    described = _call("g6_describe", component="algorithm_design")
    assert "autonomous_step" in described["ops"] and described["sensitive_ops"] == ["autonomous_step"], described
    reply = _invoke("algorithm_design", "autonomous_step", _step(tmp_path / "repo", FIXED))
    assert reply["completion_state"] == "blocked-escalated", reply
    assert "G6_E_SENSITIVE_COMPONENT_DENIED" in json.dumps(reply) and ran == []


def test_a_step_no_boundary_can_confine_is_refused_before_anything_runs(home, tmp_path, monkeypatch):
    from g6.workforce import repo_tests

    monkeypatch.setenv("G6_MCP_SENSITIVE", ALLOW)
    repo = _repo(tmp_path)
    asked = []

    def unconfinable(repo, tests, **kwargs):     # repo_tests' own refusal when no backend confines the run
        asked.append(kwargs)
        raise repo_tests.RepoRefused("G6_E_ISOLATION_UNAVAILABLE", "no backend can confine this run here")

    monkeypatch.setattr(repo_tests, "run", unconfinable)
    reply = _invoke("algorithm_design", "autonomous_step", _step(repo, FIXED))
    assert check_envelope(reply) == [] and reply["completion_state"] == "blocked-escalated", reply
    assert reply["warning_card"]["code"] == "G6_E_ISOLATION_UNAVAILABLE", reply["warning_card"]
    result = reply["result"]
    assert result["outcome"] == "refused" and result["stop"]["state"] == "stopped"
    assert [k.get("require_isolation") for k in asked] == [True] and "mutant" not in asked[0]   # the baseline only
    assert "G6_ALLOW_UNCONFINED" not in os.environ


class Bench:
    """The confined runner stood in for: the frozen test computed in process on the candidate's text."""

    runs: list[str] = []

    def __init__(self, mission, *, queue) -> None:
        from g6.algorithm_design.autonomous import TestObservation, _sha

        self.mission, self.observation, self.sha = mission, TestObservation, _sha
        self.approved_by = queue.run_approver(mission.approval.venture_id, mission.approval.action_id,
                                              binding=mission.fingerprint)

    def _ran(self, source: str):
        found: dict = {}
        exec(compile(source, "app/logic.py", "exec"), found)  # noqa: S102 - fixture text written above
        passed = found["double"](2) == 4
        return self.observation("passed" if passed else "failed", True, True, "appcontainer", "env", "checker",
                                self.sha(source), () if passed else (TEST_ID,),
                                "" if passed else f"assert {found['double'](2)} == 4", True)

    def baseline(self, *, tests, timeout_s):
        Bench.runs.append("baseline")
        return self._ran(self.mission.files["app/logic.py"])

    def run(self, source, *, expected_path, tests, timeout_s):
        Bench.runs.append("candidate")
        return self._ran(source)


def test_the_step_runs_the_callers_candidate_up_the_repair_ladder(home, tmp_path, monkeypatch):
    from g6.algorithm_design import step

    monkeypatch.setenv("G6_MCP_SENSITIVE", ALLOW)
    monkeypatch.setattr(step, "RUNNER", Bench)
    Bench.runs = []
    repo = tmp_path / "repo"

    first = _invoke("algorithm_design", "autonomous_step", _step(repo, STILL_BROKEN))
    assert check_envelope(first) == [] and first["completion_state"] == "blocked-escalated", first
    assert first["warning_card"]["code"] == "G6_E_ALGO_COUNTEREXAMPLE"
    said = first["result"]
    assert said["outcome"] == "counterexample" and said["approved_by"] == step.APPROVER
    assert said["next_repair"]["failed_tests"] == [TEST_ID] and "assert 6 == 4" in said["next_repair"]["failure_excerpt"]
    assert said["stop"] == {"state": "continue", "reason": said["reason"], "attempts_used": 1, "max_attempts": 2,
                            "remaining_attempts": 1}
    assert Bench.runs == ["baseline", "candidate"]

    again = _invoke("algorithm_design", "autonomous_step", _step(repo, STILL_BROKEN))
    assert again["warning_card"]["code"] == "G6_E_ALGO_CANDIDATE_REPEATED" and Bench.runs == ["baseline", "candidate"]

    passed = _invoke("algorithm_design", "autonomous_step", _step(repo, FIXED))
    assert check_envelope(passed) == [] and passed["completion_state"] == "qualified-draft", passed
    assert passed["warning_card"]["code"] == "G6_E_ALGO_CANDIDATE_PASSED"
    assert passed["result"]["outcome"] == "pass" and passed["result"]["next_repair"] is None
    assert passed["result"]["stop"]["state"] == "stopped" and passed["result"]["stop"]["attempts_used"] == 2

    spent = _invoke("algorithm_design", "autonomous_step", _step(repo, OTHER))
    assert spent["completion_state"] == "blocked-escalated" and spent["warning_card"]["code"] == "G6_E_ALGO_REPAIR_LIMIT"
    assert Bench.runs == ["baseline", "candidate", "baseline", "candidate"]           # neither refusal ran anything
    assert (repo / "app" / "logic.py").exists() is False                              # G6 wrote no code anywhere


def test_the_step_runs_for_real_in_a_confined_boundary(home, tmp_path, monkeypatch, confined_python):
    from g6.core import confine
    from g6.workforce import repo_tests

    name, why = confine.backend(confined_python)
    if name is None:
        pytest.skip(f"the Windows backend cannot run here: {why}")
    monkeypatch.setattr(repo_tests, "interpreter", lambda repo: confined_python)
    monkeypatch.setenv("G6_MCP_SENSITIVE", ALLOW)
    # The baseline runs in place, so the container must read the repository: a person's one-time grant on their own
    # machine (without it the step is refused, G6_E_ISOLATION_UNAVAILABLE). Here the repository is in a folder G6 made
    # (confine.run_folder), which G6 itself lets a run's container reach; nothing else's access changes.
    with confine.run_folder(prefix="g6_wire_learn_", dir=tmp_path) as folder:
        repo = _repo(Path(folder))
        failed = _invoke("algorithm_design", "autonomous_step", _step(repo, STILL_BROKEN))
        assert check_envelope(failed) == [] and failed["warning_card"]["code"] == "G6_E_ALGO_COUNTEREXAMPLE", failed
        assert any("test_double" in t for t in failed["result"]["next_repair"]["failed_tests"])
        passed = _invoke("algorithm_design", "autonomous_step", _step(repo, FIXED))
        assert passed["completion_state"] == "qualified-draft", passed
        assert passed["warning_card"]["code"] == "G6_E_ALGO_CANDIDATE_PASSED"
        seen = passed["result"]["observations"]
        assert seen[0]["backend"] and seen[0]["isolated"] and not seen[0]["network"] and passed["result"]["receipts"]
        assert (repo / "app" / "logic.py").read_bytes() == BROKEN.encode()            # the candidate was never installed


# -- item 3: self_maintenance.cycle, a dry run ---------------------------------------------------------------------------

STAGES = [{"name": "review", "attempted": 20, "succeeded": 10, "capacity_per_day": 5, "independently_observed": True},
          {"name": "coding", "attempted": 20, "succeeded": 19, "capacity_per_day": 20, "independently_observed": True}]
TICKET = {"id": "issue-1", "title": "Fix a user-visible error", "evidence": "failing regression fixture",
          "files": ["src/g6/code/swe_diagnostics/read.py"], "tests": ["tests/code/test_swe_diagnostics.py"],
          "estimated_tokens": 6000}
CYCLE = {"stages": STAGES, "tickets": [TICKET], "ticket_stages": {"issue-1": "review"}, "day": "2026-10-29"}


def test_the_maintenance_dry_run_plans_the_next_cycle_and_starts_no_engineer(home, monkeypatch):
    from g6.self_maintenance import controller
    from g6.self_maintenance.kernel import MaintenanceTicket

    started, cycles = [], []
    monkeypatch.setattr("g6.agents.agent_codex.CodexRuntime", lambda *a, **k: started.append("codex"))
    monkeypatch.setattr("g6.agents.agent_claude.ClaudeCodeRuntime", lambda *a, **k: started.append("claude"))
    real = controller.run_one_cycle
    monkeypatch.setattr(controller, "run_one_cycle", lambda *a, **k: cycles.append(k) or real(*a, **k))

    reply = _invoke("self_maintenance", "cycle", CYCLE)
    assert check_envelope(reply) == [] and reply["completion_state"] == "qualified-draft", reply
    assert reply["warning_card"]["code"] == "G6_E_SELF_MAINTENANCE_CYCLE"
    plan = reply["result"]
    assert (plan["dry_run"], plan["engineer_started"], plan["selected"], plan["provider"]) == (True, False, "issue-1",
                                                                                              "codex")
    ticket = MaintenanceTicket(**{**TICKET, "files": tuple(TICKET["files"]), "tests": tuple(TICKET["tests"])})
    assert plan["approval"]["binding"] == controller.cycle_binding(ticket, "codex", "2026-10-29")
    assert plan["budget"]["would_reserve_tokens"] == 6000 and plan["budget"]["used"]["calls"] == 0
    assert plan["budget"]["limits"]["day_tokens"] == 100_000
    assert plan["pacing"] == {"deadline_s": 600, "calls_left_today": 8, "attempts_left_for_ticket": 2}
    assert plan["live"]["code"] == "G6_E_SELF_MAINTENANCE_NEEDS_CONTAINER"
    assert len(cycles) == 1 and started == []


def test_a_live_maintenance_cycle_refuses_needing_the_mission_container(home, monkeypatch):
    from g6.self_maintenance.codes import LIVE_AGENT_OFF, SelfMaintenanceRefused
    from g6.self_maintenance.controller import run_existing_agent

    reply = _invoke("self_maintenance", "cycle", {**CYCLE, "dry_run": False})
    assert check_envelope(reply) == [] and reply["completion_state"] == "blocked-escalated", reply
    assert reply["warning_card"]["code"] == "G6_E_SELF_MAINTENANCE_NEEDS_CONTAINER"
    assert "mission container" in reply["result"]["next_action"] and reply["result"]["engineer_started"] is False
    with pytest.raises(SelfMaintenanceRefused) as refused:        # the pinned refusal of the live agent path holds
        run_existing_agent(provider="codex", workspace="w", goal="g", allowed_paths=(), deadline_s=1, dry_run=False)
    assert refused.value.code == LIVE_AGENT_OFF
