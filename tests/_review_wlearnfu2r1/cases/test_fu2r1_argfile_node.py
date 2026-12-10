"""Review wlearn-fu2 1, (c): a test node spelled as a pytest argument file (``@name``) passes the FU4-2 gate.

truth._test_selection_error refuses a leading "-" and a glob in the path part; the runner now puts "--" before the
node. But pytest's parser is built with ``fromfile_prefix_chars="@"`` (_pytest/config/argparsing.py), and argparse
expands every ``@name`` argument from the file ``name`` before it looks for "--". On Windows ``a.txt::$DATA`` is the
default stream of ``a.txt``, so the node ``@a.txt::$DATA`` has the "::" the bench wants, a file part ("@a.txt") the
patch plants so the existence check passes, and it makes pytest read its file arguments from the planted ``a.txt``.
repo_tests.shape_problem (the in-place gate) already refuses ``@``; the copy runner's gate does not.

These nodes call the bench's own door (calls._registry_invoke -> bench.run, op run_tests) and the real
truth.run_isolated. Only its child boundary is stood in, as tests/harness/test_wire_learn_fu2_repair1.py does
(_confined / confine_record / confine_refused / _run_owned): at the moment the runner would start the child, pytest
itself is asked, in collect-only mode, what that exact pytest argv collects. No test runs.
"""
from pathlib import Path
from types import SimpleNamespace
import os
import subprocess
import sys
import uuid

import pytest

from g6.workforce import bench, calls, truth

VENTURE = "fixture"
NODE = "@a.txt::$DATA"
KEEP = ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP")

pytestmark = pytest.mark.skipif(os.name != "nt", reason="the ::$DATA stream spelling is Windows-only")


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


def _door(monkeypatch, files):
    seen = []
    plan = SimpleNamespace(backend=None, why="review", allowed_by="", release=lambda: "")
    monkeypatch.setattr(truth, "_confined", lambda *args: plan)
    monkeypatch.setattr(truth, "confine_record", lambda plan: {})
    monkeypatch.setattr(truth, "confine_refused", lambda plan: "")

    def run_owned(cmd, cwd, env, limit, confined):
        args = list(cmd[cmd.index(truth._ISOLATED_BOOT) + 3:])
        at = args.index("--") if "--" in args else len(args)
        args[at:at] = ["--collect-only"]
        child = {k: os.environ[k] for k in KEEP if k in os.environ}
        child.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-I", "-m", "pytest", *args], cwd=cwd, env=child, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=120)
        seen.append({"argv": args, "collected": done.stdout + done.stderr})
        raise Reached

    monkeypatch.setattr(truth, "_run_owned", run_owned)
    try:
        reply = calls._registry_invoke("workforce", "run_tests", {"repo": "project", "tests": [NODE], "files": files},
                                       venture=VENTURE)
    except Reached:
        reply = None
    if not seen:
        assert reply is not None and reply.get("ok") is not True, reply
        return None  # refused before the runner: what this node checks holds
    return seen[0]


def test_an_argument_file_node_cannot_collect_a_test_outside_the_copy(project, monkeypatch):
    outside = Path(os.environ["TEMP"]) / ("out" + uuid.uuid4().hex[:6])
    outside.mkdir()
    (outside / "test_outside_fu2r1.py").write_text("def test_outside_marker_fu2r1():\n    pass\n", encoding="utf-8")
    files = {"policy.py": "VALUE = 2\n", "@a.txt": "", "a.txt": str(outside / "test_outside_fu2r1.py") + "\n"}
    reached = _door(monkeypatch, files)
    if reached is None:
        return
    assert "test_outside_marker_fu2r1" not in reached["collected"], (
        f"the bench handed the runner the node {NODE!r} (argv tail {reached['argv'][-3:]!r}); pytest reads the "
        f"planted a.txt as its argument file and collects a test outside the copy:\n{reached['collected'][-1200:]}")


def test_an_argument_file_node_cannot_swap_in_a_test_the_patch_planted(project, monkeypatch):
    files = {"policy.py": "VALUE = 2\n", "@a.txt": "", "a.txt": "helper_fu2r1.py\n",
             "helper_fu2r1.py": "def test_planted_fu2r1():\n    pass\n"}
    reached = _door(monkeypatch, files)
    if reached is None:
        return
    assert "test_planted_fu2r1" not in reached["collected"], (
        f"the bench accepted helper_fu2r1.py (not a test file by its gate) and the node {NODE!r}; pytest replaces "
        f"the node with the planted argument file's contents and collects the patch's planted test:\n"
        f"{reached['collected'][-1200:]}")
