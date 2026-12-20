"""MCP reproductions. Only the execution adapter is synthetic; no models or host agents."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import pytest

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")
spec = importlib.util.spec_from_file_location("wire_helpers_r2", Path(__file__).parents[1] / "harness/test_wire_learn_2.py")
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)


@pytest.fixture
def door(tmp_path, monkeypatch):
    from g6.algorithm_design import autonomous, step
    assert Path(autonomous.__file__).resolve().is_relative_to(Path.cwd() / "src")
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", h.ALLOW)
    monkeypatch.setattr(step, "RUNNER", h.Bench)
    h.Bench.runs = []
    return tmp_path / "repo", step


def invoke(repo, source, **more):
    return h._invoke("algorithm_design", "autonomous_step", h._step(repo, source, **more))


def test_nested_keyword_parameter_alpha_repeat_is_refused(door):
    repo, _ = door
    first = "def double(x):\n    def inner(*, amount): return amount + 2\n    return inner(amount=x+x)\n"
    renamed = "def double(value):\n    def inner(*, total): return total + 2\n    return inner(total=value+value)\n"
    assert invoke(repo, first)["warning_card"]["code"] == "G6_E_ALGO_COUNTEREXAMPLE"
    got = invoke(repo, renamed)
    assert got["warning_card"]["code"] == "G6_E_ALGO_CANDIDATE_REPEATED", (got, h.Bench.runs)
    assert h.Bench.runs == ["baseline", "candidate"]


def test_lambda_walrus_inside_comprehension_does_not_rename_globals(door):
    repo, _ = door
    first = "def double(x):\n    callbacks = [(lambda: (max := 0)) for item in [x]]\n    return max([x, 3]) + 2\n"
    changed = first.replace("max", "min")
    values = []
    for source in (first, changed):
        ns = {}
        exec(compile(source, "fixture.py", "exec"), ns)
        values.append(ns["double"](2))
    assert values == [5, 4]  # the global call changed; these are distinct candidates
    assert invoke(repo, first)["warning_card"]["code"] == "G6_E_ALGO_COUNTEREXAMPLE"
    got = invoke(repo, changed)
    assert got["warning_card"]["code"] == "G6_E_ALGO_CANDIDATE_PASSED", (values, got, h.Bench.runs)


def test_candidate_isolation_refusal_does_not_spend_an_unstarted_attempt(door, monkeypatch):
    from g6.workforce import repo_tests
    repo, step = door

    class BoundaryRefused(h.Bench):
        unconfined = ""

        def run(self, source, **kwargs):
            def unavailable():
                raise repo_tests.RepoRefused("G6_E_ISOLATION_UNAVAILABLE", "fixture boundary disappeared before launch")
            return step.ConfinedRunner._noted(self, unavailable)

    monkeypatch.setattr(step, "RUNNER", BoundaryRefused)
    got = invoke(repo, h.STILL_BROKEN, max_attempts=1)
    assert got["warning_card"]["code"] == "G6_E_ISOLATION_UNAVAILABLE", got
    assert h.Bench.runs == ["baseline"]
    monkeypatch.setattr(step, "RUNNER", h.Bench)  # the boundary is available on the next call
    retried = invoke(repo, h.FIXED, max_attempts=1)
    assert got["result"]["stop"]["attempts_used"] == 0, (got, retried)
    assert retried["warning_card"]["code"] == "G6_E_ALGO_CANDIDATE_PASSED", retried


def test_isolation_refusal_reply_redacts_home_path(door, monkeypatch):
    from g6.workforce import repo_tests
    repo, step = door

    class BoundaryRefused(h.Bench):
        unconfined = ""

        def run(self, source, **kwargs):
            def unavailable():
                raise repo_tests.RepoRefused("G6_E_ISOLATION_UNAVAILABLE",
                                            "boundary cannot read " + "\\".join(("C:", "Users", "review-private", "project")))
            return step.ConfinedRunner._noted(self, unavailable)

    monkeypatch.setattr(step, "RUNNER", BoundaryRefused)
    got = invoke(repo, h.STILL_BROKEN)
    assert got["warning_card"]["code"] == "G6_E_ISOLATION_UNAVAILABLE", got
    assert "review-private" not in json.dumps(got), got


@pytest.mark.parametrize("first,second", [
    ("def double(x=1): return x+x+2", "def double(x=2): return x+x+2"),
    ("def double(x): return x.real+x.real+2", "def double(x): return x.imag+x.imag+2"),
    ("def double(x): return abs(x)+3", "def double(x): return round(x)+3"),
], ids=["defaults", "attributes", "global_names"])
def test_distinct_candidate_details_are_preserved(door, first, second):
    repo, _ = door
    assert invoke(repo, first)["warning_card"]["code"] == "G6_E_ALGO_COUNTEREXAMPLE"
    got = invoke(repo, second)
    assert got["warning_card"]["code"] != "G6_E_ALGO_CANDIDATE_REPEATED", got
    assert h.Bench.runs == ["baseline", "candidate", "baseline", "candidate"]


def test_unparseable_raw_fallback_and_no_execution(door):
    from g6.algorithm_design.autonomous import PatchProposal
    repo, _ = door
    a = PatchProposal("app/logic.py", "def broken(\x00", "swe_refactor")
    b = PatchProposal(a.path, a.source + " ", a.algorithm_id)
    assert a.fingerprint != b.fingerprint
    got = invoke(repo, a.source)
    assert got["completion_state"] == "blocked-escalated", got
    assert h.Bench.runs == ["baseline"]


def test_crashed_started_candidate_still_enforces_the_limit(tmp_path):
    log = tmp_path / "executed.log"
    args = [sys.executable, str(Path(__file__).with_name("step_worker.py")), str(tmp_path / "home"),
            str(tmp_path / "repo"), "crash", str(log)]
    first = subprocess.run(args, capture_output=True, text=True, timeout=30)
    assert first.returncode == 74, (first.stdout, first.stderr)
    args[-2] = "normal"
    second = subprocess.run(args, capture_output=True, text=True, timeout=30)
    assert second.returncode == 0, (second.stdout, second.stderr)
    got = json.loads(second.stdout)
    assert got["code"] == "G6_E_ALGO_REPAIR_LIMIT", got
    assert got["body"]["stop"]["attempts_used"] == 1
    assert log.read_text().splitlines() == ["executed"]
