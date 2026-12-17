"""Adversarial MCP tests; only the runner is synthetic, as in the lane's harness."""
import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")

spec = importlib.util.spec_from_file_location("wire_helpers", Path(__file__).parents[1] / "harness/test_wire_learn_2.py")
if spec.origin and Path(spec.origin).exists():
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
else:
    helper = None


@pytest.fixture
def door(tmp_path, monkeypatch):
    from g6.algorithm_design import autonomous
    try:
        from g6.algorithm_design import step
    except ImportError:
        pytest.skip("autonomous_step was introduced after the base revision")
    assert Path(autonomous.__file__).resolve().is_relative_to(Path.cwd() / "src")
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", helper.ALLOW)
    monkeypatch.setattr(step, "RUNNER", helper.Bench)
    helper.Bench.runs = []
    return helper, tmp_path / "repo", step


@pytest.mark.parametrize("rewrite", [
    "def double(x):\n  return x+x+2  # same candidate\n",
    "def double(value):\n    return value + value + 2\n",
], ids=["reformatted", "renamed_parameter"])
def test_repeated_candidate_is_refused_before_another_run(door, rewrite):
    h, repo, step = door
    first = h._invoke("algorithm_design", "autonomous_step", h._step(repo, h.STILL_BROKEN))
    assert first["warning_card"]["code"] == "G6_E_ALGO_COUNTEREXAMPLE", first
    assert len(h.Bench.runs) == 2
    again = h._invoke("algorithm_design", "autonomous_step", h._step(repo, rewrite))
    assert again["warning_card"]["code"] == "G6_E_ALGO_CANDIDATE_REPEATED", (again, h.Bench.runs)
    assert len(h.Bench.runs) == 2


def test_exact_repeat_explanation_change_and_limit_are_refused(door):
    h, repo, step = door
    first = h._invoke("algorithm_design", "autonomous_step", h._step(repo, h.STILL_BROKEN))
    assert first["warning_card"]["code"] == "G6_E_ALGO_COUNTEREXAMPLE"
    same = h._step(repo, h.STILL_BROKEN)
    same["candidate"]["explanation"] = "a new name for the very same candidate"
    repeated = h._invoke("algorithm_design", "autonomous_step", same)
    assert repeated["warning_card"]["code"] == "G6_E_ALGO_CANDIDATE_REPEATED"
    passed = h._invoke("algorithm_design", "autonomous_step", h._step(repo, h.FIXED))
    assert passed["completion_state"] == "qualified-draft"
    assert passed["result"]["installed"] is False
    past = h._invoke("algorithm_design", "autonomous_step", h._step(repo, h.OTHER))
    assert past["warning_card"]["code"] == "G6_E_ALGO_REPAIR_LIMIT"
    assert h.Bench.runs == ["baseline", "candidate", "baseline", "candidate"]
    assert not repo.exists()


def test_candidate_that_ran_before_runner_error_still_consumes_an_attempt(door, monkeypatch):
    h, repo, step = door
    class ObservationLost(h.Bench):
        def run(self, source, *, expected_path, tests, timeout_s):
            # Execute the same synthetic function as the lane's runner seam, then lose its observation.
            # A production runner can fail after execution in RepoTestsRunner._observed (e.g. frozen-source drift).
            h.Bench.runs.append("candidate")
            self._ran(source)
            raise ValueError("protected repository content drifted during execution")
    monkeypatch.setattr(step, "RUNNER", ObservationLost)
    replies = [h._invoke("algorithm_design", "autonomous_step",
                         h._step(repo, h.STILL_BROKEN, max_attempts=1)) for _ in range(3)]
    assert replies[0]["result"]["reason"] == "candidate_runner_refused", replies[0]
    assert h.Bench.runs.count("candidate") <= 1, (
        f"max_attempts=1, same candidate executed {h.Bench.runs.count('candidate')} times; "
        f"codes={[r['warning_card']['code'] for r in replies]}; "
        f"attempts={[r['result']['stop']['attempts_used'] for r in replies]}")


def test_door_denies_without_allowance(door, monkeypatch):
    h, repo, step = door
    monkeypatch.delenv("G6_MCP_SENSITIVE")
    got = h._invoke("algorithm_design", "autonomous_step", h._step(repo, h.FIXED))
    assert got["completion_state"] == "blocked-escalated"
    assert "G6_E_SENSITIVE_COMPONENT_DENIED" in str(got)
    assert h.Bench.runs == []


def test_allowance_refuses_changed_fingerprint(door):
    from g6.operator.queue import QueueError
    _, _, step = door
    with pytest.raises(QueueError, match="APPROVAL_MISMATCH"):
        step.Allowance("mission-one").run_approver("allowance", step.APPROVER, binding="mission-two")


def test_isolation_refusal_keeps_require_isolation_true(door, tmp_path, monkeypatch):
    import subprocess
    from g6.workforce import repo_tests
    h, repo, step = door
    monkeypatch.setattr(step, "RUNNER", step.ConfinedRunner)
    (repo / "app").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "app/__init__.py").write_text("")
    (repo / "app/logic.py").write_text(h.BROKEN)
    (repo / "tests/test_logic.py").write_text(h.TEST)
    subprocess.run(["git", "init", "-q", str(repo)], check=True, capture_output=True)
    # Repository identity is immaterial here; the sandbox's safe-git check rejects this fixture.
    # Pin the path only. Keep production source/test freezing, approval and run arguments.
    monkeypatch.setattr(repo_tests, "checked_repo", lambda path: Path(path))
    calls = []
    def refused(*args, **kwargs):
        calls.append(kwargs)
        raise repo_tests.RepoRefused("G6_E_ISOLATION_UNAVAILABLE", "synthetic unavailable boundary")
    monkeypatch.setattr(repo_tests, "run", refused)
    got = h._invoke("algorithm_design", "autonomous_step", h._step(repo, h.FIXED))
    assert got["warning_card"]["code"] == "G6_E_ISOLATION_UNAVAILABLE", got
    assert len(calls) == 1 and calls[0]["require_isolation"] is True
    assert calls[0]["network"] is False and "mutant" not in calls[0]


def test_both_production_runner_methods_require_a_boundary(door, monkeypatch):
    from g6.algorithm_design.autonomous import RepoTestsRunner
    from g6.workforce import repo_tests
    from types import SimpleNamespace
    h, repo, step = door
    # Exercise both production adapters without starting a child. Source/test freeze is checked separately above.
    runner = RepoTestsRunner.__new__(RepoTestsRunner)
    runner.repo, runner.target, runner._source_key = repo, "app/logic.py", "app/logic.py"
    runner.mission = SimpleNamespace(files={"app/logic.py": h.BROKEN})
    runner._frozen = lambda tests: None
    runner._observed = lambda raw, source: raw
    calls = []
    monkeypatch.setattr(repo_tests, "run", lambda *args, **kwargs: calls.append(kwargs) or {})
    runner.baseline(tests=(h.TEST_ID,), timeout_s=2)
    runner.run(h.FIXED, expected_path="app/logic.py", tests=(h.TEST_ID,), timeout_s=2)
    assert len(calls) == 2
    assert all(call["require_isolation"] is True and call["network"] is False for call in calls)
    assert calls[0]["receipt"] is True and "mutant" not in calls[0]
    assert calls[1]["mutant"] == ("app/logic.py", h.FIXED) and "receipt" not in calls[1]


def test_real_boundary_available():
    import sys
    from g6.core import confine
    name, why = confine.backend(sys.executable)
    if name is None:
        pytest.skip("real confinement blocked: " + why)
    assert name


@pytest.mark.parametrize("dry_run", [True, False, "false", 0, 1])
def test_cycle_cannot_start_reserve_or_write_ticket(door, monkeypatch, dry_run):
    from g6.self_maintenance import controller
    from g6.self_maintenance.kernel import BudgetBook
    h, _, _ = door
    def forbidden(*args, **kwargs):
        pytest.fail("dry cycle reached a budget reservation or live engineer")
    monkeypatch.setattr(BudgetBook, "reserve", forbidden)
    monkeypatch.setattr(controller, "run_existing_agent", forbidden)
    monkeypatch.setattr(controller, "_run_existing_agent_live", forbidden)
    real_cycle = controller.run_one_cycle
    def cycle(*args, **kwargs):
        assert not kwargs.get("approval") and kwargs.get("queue") is None
        before = kwargs["book"].ledger.entries()
        report = real_cycle(*args, **kwargs)
        assert kwargs["book"].ledger.entries() == before
        return report
    monkeypatch.setattr(controller, "run_one_cycle", cycle)
    got = h._invoke("self_maintenance", "cycle", {**h.CYCLE, "dry_run": dry_run})
    assert got["completion_state"] in ("qualified-draft", "blocked-escalated")
    assert got["result"]["engineer_started"] is False
    if got["result"]["dry_run"]:
        assert got["result"]["budget"]["used"]["calls"] == 0
    else:
        assert got["warning_card"]["code"] == "G6_E_SELF_MAINTENANCE_NEEDS_CONTAINER"


def test_run_existing_agent_still_refuses(door):
    from g6.self_maintenance.controller import run_existing_agent
    from g6.self_maintenance.codes import SelfMaintenanceRefused, LIVE_AGENT_OFF
    with pytest.raises(SelfMaintenanceRefused) as caught:
        run_existing_agent(provider="codex", workspace="", goal="fixture", allowed_paths=(),
                           deadline_s=1, dry_run=True)
    assert caught.value.code == LIVE_AGENT_OFF

