"""Review wlearn-fu 4, (a): a test node spelled as a pytest option passes the bench's node gate.

bench._tests checks only the part of a node before "::" with bench._inside, and truth.run_isolated only checks that
this part exists in the copy. The node is then the first argument of pytest.main (truth._ISOLATED_BOOT,
``pytest.main(sys.argv[3:])``), with no "--" before it. A node whose file part starts with "-o" is therefore an ini
override, which the later "-c <empty config>" does not undo. The patch itself creates the file the existence check
looks for.

These nodes call the bench's own door (calls._registry_invoke -> bench.run, op run_tests) on a real repository under
the venture's workspace. Only the isolated runner is stood in: at the moment the bench hands it the node and the copy,
it asks pytest itself, in collect-only mode and with the argv truth.run_isolated builds (minus the record plugin and
confinement), what that argv collects. Collect-only imports this fixture's own test modules; it runs no test.
"""
from pathlib import Path
import os
import subprocess
import sys
import uuid

import pytest

from g6.workforce import bench, calls

VENTURE = "fixture"
NODE = "tests/test_policy.py::test_accepts"
KEEP = ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP")


class Reached(Exception):
    pass


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "workforce"
    monkeypatch.setitem(bench._BOUND_ROOTS, VENTURE, root)
    repo = root / bench.REPOS / VENTURE / "project"
    (repo / "tests").mkdir(parents=True)
    (repo / "policy.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "tests" / "test_policy.py").write_text("def test_accepts():\n    assert True\n", encoding="utf-8")
    return repo


def _collected(copy: Path, nodeid: str) -> str:
    """pytest's own answer for truth.run_isolated's argv (same order, same options), collection only."""
    config_dir = Path(os.environ["TEMP"]) / ("cfg" + uuid.uuid4().hex[:6])
    config_dir.mkdir()
    config = config_dir / "pytest.ini"
    config.write_text("[pytest]\n", encoding="utf-8")
    env = {k: os.environ[k] for k in KEEP if k in os.environ}
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONDONTWRITEBYTECODE="1")
    copy = copy.resolve()
    command = [sys.executable, "-I", "-m", "pytest", nodeid, "-q", "-p", "no:cacheprovider", "--capture=sys",
               "--rootdir", str(copy), f"--confcutdir={copy}", "-c", str(config), "--import-mode=prepend",
               "--collect-only"]
    done = subprocess.run(command, cwd=copy, env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120)
    return done.stdout + done.stderr


def _door(monkeypatch, node, files):
    seen = []

    def run_isolated(nodeid, copy, timeout=None):
        seen.append({"nodeid": nodeid, "collected": _collected(Path(copy), nodeid)})
        raise Reached

    monkeypatch.setattr(bench.truth, "run_isolated", run_isolated)
    try:
        reply = calls._registry_invoke("workforce", "run_tests", {"repo": "project", "tests": [node], "files": files},
                                       venture=VENTURE)
    except Reached:
        return seen[0]
    assert reply.get("ok") is not True, reply
    return None  # refused by the gate: what this node checks holds


def test_a_node_cannot_point_the_runner_at_tests_outside_the_copy(project, monkeypatch):
    outside = Path(os.environ["TEMP"]) / ("out" + uuid.uuid4().hex[:6])
    outside.mkdir()
    (outside / "test_outside_fu4.py").write_text("def test_outside_marker_fu4():\n    pass\n", encoding="utf-8")
    # The drive-relative spelling of the outside folder: no drive, no backslash, no "..", no trailing dot or space.
    # testpaths entries are globbed, so a folder named tests/ (this review's own run folder lies under one) is spelled
    # "[t]ests" and the patch path the gate classifies holds no "tests/" component.
    spelled = "/" + "/".join("[" + p[0] + "]" + p[1:] if p.lower() in ("test", "tests") else p
                             for p in outside.relative_to(outside.anchor).parts)
    part = f"-otestpaths={spelled} q"
    reached = _door(monkeypatch, part + "::z", {"policy.py": "VALUE = 2\n", part: ""})
    if reached is None:
        return
    assert "test_outside_marker_fu4" not in reached["collected"], (
        f"the bench handed the runner the node {reached['nodeid']!r}; pytest reads it as an ini override and collects "
        f"a test outside the copy:\n{reached['collected'][-1500:]}")


def test_a_node_cannot_make_the_runner_collect_only_a_file_the_patch_planted(project, monkeypatch):
    part = "-opython_files=helper_fu4.py q"
    files = {"policy.py": "VALUE = 2\n", part: "", "helper_fu4.py": "def test_planted_fu4():\n    pass\n"}
    reached = _door(monkeypatch, part + "::z", files)
    if reached is None:
        return
    assert "test_planted_fu4" not in reached["collected"], (
        f"the bench accepted helper_fu4.py (not a test file by its gate) and the node {reached['nodeid']!r}; "
        f"pytest then collects the patch's planted test in place of the repository's:\n"
        f"{reached['collected'][-1500:]}")
