"""Review wlearn-fu 3, (d)/(e): spellings the bench's own patch and node gates used to refuse.

914ae7a0 replaced bench._inside's backslash folding, drive-letter refusal and Windows alias key with an exact POSIX
check. bench._files then judges "is this a test file / runner configuration?" on the exact POSIX spelling, while
bench._write (Path.resolve) and the test runner still use Windows path semantics. These nodes call the bench's own
door (bench.run, op run_tests) on a real repository under the venture's workspace. Only the test runner
(truth.run_isolated) is stood in: it records the scratch copy it was handed, as it is on disk, and stops the call.
Nothing of the repository is executed.
"""
from pathlib import Path
import os

import pytest

from g6.workforce import bench

VENTURE = "v1"
POLICY = b"def accepts(x):\n    return x >= 3\n"
TEST = b"from policy import accepts\n\n\ndef test_accepts():\n    assert accepts(3)\n"
HOOK = "def pytest_runtest_call(item):\n    raise SystemExit('planted conftest ran')\n"


class Reached(Exception):
    pass


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path / "wf"
    monkeypatch.setenv(bench.ENV_DB_DIR, str(root))
    monkeypatch.setitem(bench._BOUND_ROOTS, VENTURE, root)
    project = root / bench.REPOS / VENTURE / "project"
    (project / "tests").mkdir(parents=True)
    (project / "policy.py").write_bytes(POLICY)
    (project / "tests" / "test_policy.py").write_bytes(TEST)
    return project


@pytest.fixture
def runner(monkeypatch):
    seen = []

    def run_isolated(nodeid, copy, timeout=None):
        copy = Path(copy)
        seen.append({"nodeid": nodeid, "copy": copy,
                     "tree": sorted(p.relative_to(copy).as_posix() for p in copy.rglob("*") if p.is_file())})
        raise Reached

    monkeypatch.setattr(bench.truth, "run_isolated", run_isolated)
    return seen


def _call(params, seen):
    try:
        reply = bench.run("run_tests", params, venture=VENTURE)
    except Reached:
        return None
    assert not seen
    return reply


# The patch names a start-up file pytest loads for every test, in a spelling the gate does not recognise.
PLANTED = [
    pytest.param("x\\..\\conftest.py", "conftest.py", id="backslash-dotdot-root-conftest"),
    pytest.param("tests\\conftest.py", "tests/conftest.py", id="backslash-tests-conftest"),
    pytest.param("conftest.py.", "conftest.py", id="trailing-dot-root-conftest"),
    pytest.param("conftest.py ", "conftest.py", id="trailing-space-root-conftest"),
]


@pytest.mark.parametrize(("spelled", "lands"), PLANTED)
def test_a_patch_cannot_plant_a_conftest_in_the_copy_the_runner_executes(repo, runner, spelled, lands):
    if os.name != "nt":
        pytest.skip("these spellings name a different file only under Windows path semantics")
    assert not (repo / lands).exists()
    reply = _call({"repo": "project", "tests": ["tests/test_policy.py::test_accepts"],
                   "files": {"policy.py": POLICY.decode(), spelled: HOOK}}, runner)
    if reply is not None:
        assert reply.get("ok") is not True, reply
        return
    planted = runner[0]["tree"]
    assert lands not in planted, (
        f"the bench accepted the patch path {spelled!r} and the runner was handed a copy holding {lands!r} "
        f"(a pytest start-up file the original repository does not have): {planted}")


NODES = [
    pytest.param("..\\outside\\test_out.py::test_out", id="backslash-dotdot"),
    pytest.param("C:/outside/test_out.py::test_out", id="drive-letter"),
]


@pytest.mark.parametrize("nodeid", NODES)
def test_a_named_test_node_stays_inside_the_repository_copy(repo, runner, nodeid):
    if os.name != "nt":
        pytest.skip("these spellings leave the copy only under Windows path semantics")
    reply = _call({"repo": "project", "tests": [nodeid]}, runner)
    if reply is not None:
        assert reply.get("ok") is not True, reply
        return
    copy = runner[0]["copy"].resolve()
    target = (copy / nodeid.split("::")[0]).resolve()
    assert copy in target.parents, (
        f"the bench handed the runner the node {nodeid!r}, whose file {target} is outside the copy {copy}")
