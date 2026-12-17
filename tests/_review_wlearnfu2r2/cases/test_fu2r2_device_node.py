"""Review wlearn-fu2 2, (a): a device stem passes the closed node grammar and reaches pytest at two doors.

truth._test_selection_error accepts ``nul::t`` (``nul`` is a component of the grammar's alphabet). On Windows the
device NUL exists in every folder, so ``(repo / "nul").exists()`` is true and repo_tests.inside's containment passes.
bench._tests refuses the same node through bench._inside's device rule, but with G6_E_WORKFORCE_PROBE_CONTENT_CHANGED,
not G6_E_INPUT_VALIDATION; truth.run_isolated (patch_checks' door) and repo_tests._run (run_tests_in_place and
collection) hand it to the runner. The rule the lane's completion step 1 states: every refusal of a selection keeps
G6_E_INPUT_VALIDATION and happens before any write or runner, at every door.

Production code from the revision under review; only the runner boundary is replaced by a recorder (no test runs).
"""
from types import SimpleNamespace
import os
import subprocess

import pytest

from g6.workforce import bench, calls, repo_tests, truth

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows device names")
NODES = ["nul::test_accepts", "NUL::test_accepts"]


class Reached(Exception):
    pass


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "workforce"
    monkeypatch.setitem(bench._BOUND_ROOTS, "fixture", root)
    repo = root / bench.REPOS / "fixture" / "project"
    (repo / "tests").mkdir(parents=True)
    (repo / "policy.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "tests" / "test_policy.py").write_text("def test_accepts():\n    assert True\n", encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=Review", "-c", "user.email=review@example.invalid", "commit", "-qm", "base"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
    return repo


def _fence(monkeypatch):
    reached = []

    def never(*args, **kwargs):
        reached.append(args[:1])
        raise Reached

    # the child boundary only (as tests/harness/test_wire_learn_fu2_repair1.py stands it in): no backend is needed to
    # see whether the gate lets the node through
    plan = SimpleNamespace(backend=None, why="review", allowed_by="", release=lambda: "")
    monkeypatch.setattr(truth, "_confined", lambda *args: plan)
    monkeypatch.setattr(truth, "confine_record", lambda plan: {})
    monkeypatch.setattr(truth, "confine_refused", lambda plan: "")
    monkeypatch.setattr(truth, "_run_owned", never)
    monkeypatch.setattr(repo_tests, "_bounded", never)
    return reached


@pytest.mark.parametrize("node", NODES)
def test_truth_door_refuses_a_device_node_before_the_runner(project, monkeypatch, node):
    reached = _fence(monkeypatch)
    try:
        ran = truth.run_isolated(node, project)
    except Reached:
        ran = "reached"
    assert not reached, (f"truth.run_isolated handed the device node {node!r} to the runner "
                         f"(grammar said {truth._test_selection_error(node)!r}; exists="
                         f"{(project / node.partition('::')[0]).exists()})")
    assert ran is False and str(truth.LAST_RUN.get("refused", "")).startswith("G6_E_INPUT_VALIDATION"), truth.LAST_RUN


@pytest.mark.parametrize("node", NODES)
def test_in_place_door_refuses_a_device_node_with_input_validation(project, monkeypatch, node):
    reached = _fence(monkeypatch)
    try:
        repo_tests._run(project, [node], roots=(), timeout_s=1, network=False)
        outcome = "returned"
    except repo_tests.RepoRefused as exc:
        outcome = f"{exc.code}: {exc}"
    except Reached:
        outcome = "reached"
    except Exception as exc:  # noqa: BLE001 - what stopped it is the evidence
        outcome = f"{type(exc).__name__}: {exc}"
    assert not reached and outcome.startswith("G6_E_INPUT_VALIDATION"), (
        f"repo_tests._run with {node!r}: {outcome[:300]} (runner reached: {bool(reached)})")


@pytest.mark.parametrize("node", NODES)
def test_bench_door_refuses_a_device_node_with_input_validation(project, monkeypatch, node):
    reached = _fence(monkeypatch)
    got = calls._registry_invoke("workforce", "run_tests",
                                 {"repo": "project", "tests": [node], "files": {"policy.py": "VALUE = 2\n"}},
                                 venture="fixture")
    assert not reached
    assert got.get("ok") is False and str(got.get("error", "")).startswith("G6_E_INPUT_VALIDATION"), got


def test_ordinary_node_control_reaches_the_runner(project, monkeypatch):
    reached = _fence(monkeypatch)
    try:
        truth.run_isolated("tests/test_policy.py::test_accepts", project)
    except Reached:
        pass
    assert reached, truth.LAST_RUN
