# SPDX-License-Identifier: Apache-2.0
"""Import ownership follows the collecting child's context, including named selections."""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

import pytest

from g6.workforce import repo_tests as rt
from tests.harness.test_learning_w3b_fu_repair1 import SOURCE, _search


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _collect(tree, node, scratch):
    """Exercise the real bootstrap and report readers without claiming native confinement."""
    scratch.mkdir()
    junit, counted = scratch / "junit.xml", scratch / "counted.json"
    variables, loaded = scratch / "env.json", scratch / "loaded.json"
    variables.write_text("{}", encoding="utf-8")
    _write(tree / "pytest.ini", "[pytest]\n")
    _write(tree / node.partition("::")[0], SOURCE)
    # LEAD NOTE 2026-12-09 (w3b fu2 r1, ruling 1): a fresh per-run nonce and a Popen launch, as _run does,
    # so the capture is read with that nonce and the parent-observed child pid.
    nonce = secrets.token_hex(32)
    boot = rt._BOOT.replace("_g6_nonce = " + repr(rt._IMPORT_NONCE), "_g6_nonce = " + repr(nonce), 1)
    bootstrap = scratch / "bootstrap.py"
    bootstrap.write_text(boot, encoding="utf-8")
    process = subprocess.Popen(
        [sys.executable, "-I", "-B", "-X", "utf8", str(bootstrap),
         json.dumps([str(tree)]), "0", "", "", str(counted), str(variables), str(loaded),
         str(rt.LOADED_LIMIT), node, "-q", "--tb=short", "--junitxml=" + str(junit),
         "--basetemp", str(scratch / "pytest-temp")],
        cwd=tree, env=dict(os.environ), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        stdout, stderr = process.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise
    output = stdout + stderr
    assert process.returncode in (0, 1, 2, 4), output
    counts = rt._counts(junit, tree, (tree,), capture_nonce=nonce, capture_pid=process.pid)
    assert counts is not None, output
    progress = rt._progress(counts, counted)
    inventory, whole = rt._loaded(loaded)
    fields = ("test_outcomes", "collected_ids", "failed_ids", "setup_errors", "omitted_ids",
              "failure_messages", "os_errors", "missing_modules", "not_found_ids", "collection_stopped")
    ran = {key: progress[key] for key in fields}
    # LEAD NOTE 2026-12-09 (w3b fu2 r1, ruling 1): unresolved_imports reaches the report, as in _run.
    ran["unresolved_imports"] = list(counts.get("unresolved_imports") or [])
    ran.update(verdict=rt._judge(process.returncode, progress, output, []), said="", output=output,
               rootdir=rt._root(tree, progress.get("rootdir") or ""), seconds=0.0,
               completed=process.returncode == 0 and progress.get("expected") == progress.get("finished"),
               loaded_outside=inventory, loaded_complete=whole, loaded_inside=rt._loaded_inside(loaded))
    return ran


@pytest.mark.parametrize("mode", ["empty-namespace", "conftest", "test-folder", "namespace"])
def test_child_import_context_beats_repository_namesake(monkeypatch, tmp_path, mode):
    external = tmp_path / "site-packages"
    _write(external / "dependency/__init__.py", "# installed regular package\n")
    trees = {}
    for side, name in ((True, "base"), (False, "patch")):
        tree = tmp_path / name
        trees[side] = tree
        _write(tree / "calc.py", "import dependency.optional\n")
        if mode == "empty-namespace":
            (tree / "dependency/optional").mkdir(parents=True)
        else:
            _write(tree / "dependency/optional.py", "raise AssertionError('namesake executed')\n")
        if mode in ("conftest", "test-folder"):
            _write(tree / "dependency/__init__.py", "# repository namesake\n")
        if mode == "conftest":
            _write(tree / "conftest.py", "import sys\nsys.path.insert(0, " + repr(str(external)) + ")\n")
        elif mode != "test-folder":
            _write(tree / "conftest.py", "import site\nsite.addsitedir(" + repr(str(external)) + ")\n")

    def reports(node, side):
        if mode == "test-folder":
            folder = trees[side] / Path(node.partition("::")[0]).parent
            _write(folder / "dependency/__init__.py", "# preloaded test helper\n")
            _write(folder / "conftest.py", "import dependency\n")
        # Whole-file collection isolates ownership from pytest's named-selection diagnostic (F2 below).
        ran = _collect(trees[side], node.partition("::")[0], tmp_path / ("run-base" if side else "run-patch"))
        assert ran["missing_modules"] == ["dependency.optional"], ran
        assert rt.read_report(ran).valid, ran
        assert ran["verdict"] == "collection_error", ran
        return ran

    done = _search(monkeypatch, trees[False], reports)
    assert (done.activities[0]["result"], len(done.outcomes), done.defects) == ("check_error", 1, [])
    assert "dependency.optional" in done.activities[0]["detail"]
    assert "report is unknown" not in done.activities[0]["detail"]


@pytest.mark.parametrize("base,patch,expected", [
    ("owned", "owned", "stale"), ("resolved", "resolved", "stale"),
    ("owned", "pass", "not_refuted"),
    ("pass", "owned", "counterexample"), ("owned", "assertion", "fails_on_base_too"),
    ("assertion", "owned", "fails_on_base_too"), ("owned", "environment", "check_error"),
    ("environment", "owned", "check_error"),
])
def test_named_import_failure_keeps_its_tree_verdict(monkeypatch, tmp_path, base, patch, expected):
    trees = {}
    for side, name, kind in ((True, "base", base), (False, "patch", patch)):
        trees[side] = tmp_path / name
        _write(trees[side] / "calc.py", {
            "owned": "def existing():\n    return 1\n",
            # No explicit origin in this diagnostic: the captured path must establish ownership.
            "resolved": "raise ImportError(\"cannot import name 'added' from 'calc'\")\n",
            "environment": "import absent_repair2_dependency\n",
            "pass": "def added():\n    return 1\n",
            "assertion": "def added():\n    return 0\n",
        }[kind])

    def reports(node, side):
        assert "::test_added" in node
        ran = _collect(trees[side], node, tmp_path / ("run-base" if side else "run-patch"))
        assert rt.read_report(ran).valid, ran
        if (base if side else patch) in ("owned", "resolved", "environment"):
            assert ran["not_found_ids"] == [], ran
        return ran

    done = _search(monkeypatch, trees[False], reports)
    [activity] = done.activities
    assert (activity["result"], len(done.outcomes), len(done.defects)) == (
        expected, 0 if expected == "stale" else 1, int(expected == "counterexample")), activity
    assert "report is unknown" not in activity.get("detail", "")


@pytest.mark.parametrize("layout", ["regular", "namespace"])
def test_owned_resolution_never_executes_package_code(tmp_path, layout):
    marker = tmp_path / "executed"
    poison = "from pathlib import Path\nPath(" + repr(str(marker)) + ").touch()\n"
    if layout == "regular":
        _write(tmp_path / "owned/__init__.py", poison)
    _write(tmp_path / "owned/child.py", poison)
    assert rt._module_here("owned.child", (tmp_path,))
    assert not marker.exists()
