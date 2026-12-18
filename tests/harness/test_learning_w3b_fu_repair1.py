# SPDX-License-Identifier: Apache-2.0
"""Retained import failures require ownership evidence from the tree that ran."""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

from g6.harness import outcome_history as h
from g6.harness import verification_search as vs
from g6.workforce import repo_tests
from tests.harness.efu2_cases import FAILED, report


SOURCE = "from calc import added\n\ndef test_added():\n    assert added() == 1\n"


def _collection(root, node, text, *, roots=()):
    suite = ET.Element("testsuite")
    case = ET.SubElement(suite, "testcase", classname="", name=node.partition("::")[0])
    ET.SubElement(case, "error", message="collection failure").text = text
    junit = root / "fixture-junit.xml"
    ET.ElementTree(suite).write(junit, encoding="utf-8")
    counts = repo_tests._counts(junit, root, (root, root / "src", *(root / r for r in roots)))
    assert counts is not None
    verdict = repo_tests._judge(2, counts, "", [])
    return _report(node, text, verdict=verdict)


def _report(node, text, *, verdict="collection_error", **extra):
    return {**report(FAILED), "verdict": verdict, "test_outcomes": {}, "collected_ids": [],
            "failed_ids": [], "completed": False,
            "failure_messages": {node.partition("::")[0]: text}, **extra}


def _search(monkeypatch, root, reports, *, roots=()):
    value = {"classification": "counterexample", "finding": "R", "modules": ["calc.py"],
             "check": {"file": "test_added.py", "source": SOURCE, "test": "test_added",
                       "sha256": hashlib.sha256(SOURCE.encode()).hexdigest()}}
    monkeypatch.setattr(h, "learning_reason", lambda **kw: "")
    monkeypatch.setattr(h, "read", lambda root: h.History(rows=(value,)))
    changed = SimpleNamespace(repo=root, files=["calc.py"], base_commit="b" * 40)
    checks, origins, skipped = h.retained_checks(changed, "R")
    assert len(checks) == 1 and not skipped
    placed = vs.placements(root, checks)
    node = vs._node(checks[0], placed[checks[0].id])
    calls = []

    def run(*args, at_base, **kwargs):
        calls.append(at_base)
        return reports(node, at_base)

    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "_loaded_elsewhere", lambda *args: "")
    done = vs.search(changed, checks, placed, deadline=vs._clock() + 60,
                     artifact="d" * 64, origins=origins, roots=roots)
    assert calls == [True, False]
    return done


def _check_error(done, *reasons):
    [activity] = done.activities
    assert (activity["result"], len(done.outcomes)) == ("check_error", 1), activity
    assert not done.defects
    for reason in reasons:
        assert reason in activity["detail"], activity


@pytest.mark.parametrize("quoted", [False, True], ids=["identifier", "quoted-identifier"])
def test_external_short_importerror_keeps_environment_result(monkeypatch, tmp_path, quoted):
    external = tmp_path / "site-packages" / "third_party" / "__init__.py"
    external.parent.mkdir(parents=True)
    external.write_text("# external package\n", encoding="utf-8")
    name = "'added'" if quoted else "added"
    text = f'{external.as_posix()}:1: in <module>\nE   ImportError: cannot import name {name}'
    done = _search(monkeypatch, tmp_path, lambda node, side: _collection(tmp_path, node, text))
    _check_error(done, "cannot import name")


def test_real_installed_package_importerror_on_each_tree(monkeypatch, tmp_path):
    dependency = tmp_path / "site-packages" / "third_party"
    dependency.mkdir(parents=True)
    (dependency / "__init__.py").write_text("raise ImportError('cannot import name added')\n", encoding="utf-8")
    trees = {}
    for at_base, name in ((True, "base"), (False, "patch")):
        tree = tmp_path / name
        tree.mkdir()
        (tree / "calc.py").write_text("import third_party\n", encoding="utf-8")
        test_file = tree / "test_added.py"
        test_file.write_text(SOURCE, encoding="utf-8")
        junit = tree / "real-junit.xml"
        environment = {**os.environ, "PYTHONPATH": os.pathsep.join((str(tree), str(dependency.parent),
                                                                  os.environ["PYTHONPATH"]))}
        process = subprocess.run([sys.executable, "-X", "utf8", "-m", "pytest", str(test_file),
                                  "-q", "--tb=short", "--junitxml=" + str(junit),
                                  "--basetemp", str(tree / "pytest-temp")],
                                 cwd=tree, env=environment, capture_output=True, text=True, timeout=30)
        assert process.returncode in (2, 4), process.stdout + process.stderr
        counts = repo_tests._counts(junit, tree, (tree,))
        verdict = repo_tests._judge(process.returncode, counts, process.stdout, [])
        assert verdict == "collection_error", (counts, process.stdout)
        [error] = list(ET.parse(junit).getroot().iter("error"))
        assert "third_party" in error.text and "ImportError: cannot import name added" in error.text
        trees[at_base] = (verdict, error.text)
    done = _search(monkeypatch, tmp_path,
                   lambda node, side: _report(node, trees[side][1], verdict=trees[side][0]))
    _check_error(done, "cannot import name added")


@pytest.mark.parametrize("location", ["root-file", "src-file", "namespace", "import-root"])
@pytest.mark.parametrize("runner_verdict", [False, True], ids=["legacy-report", "runner-resolution"])
def test_missing_dotted_dependency_is_not_owned_by_a_name_collision(monkeypatch, tmp_path, location,
                                                                   runner_verdict):
    relative = {"root-file": "external_dependency.py", "src-file": "src/external_dependency.py",
                "namespace": "src/external_dependency/local.py",
                "import-root": "lib/external_dependency/__init__.py"}[location]
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("raise AssertionError('resolution must not execute package code')\n", encoding="utf-8")
    roots = ("lib",) if location == "import-root" else ()
    text = "ModuleNotFoundError: No module named 'external_dependency.optional'"

    def reports(node, side):
        if runner_verdict:
            return _collection(tmp_path, node, text, roots=roots)
        return _report(node, text, missing_modules=["external_dependency.optional"])

    done = _search(monkeypatch, tmp_path, reports, roots=roots)
    _check_error(done, "external_dependency.optional")


@pytest.mark.parametrize("environment_side", [True, False], ids=["base", "patch"])
def test_patch_module_cannot_supply_base_import_ownership(monkeypatch, tmp_path, environment_side):
    empty, present = tmp_path / "empty", tmp_path / "present"
    empty.mkdir()
    present.mkdir()
    (present / "calc.py").write_text("# existing API only\n", encoding="utf-8")
    if environment_side:
        (tmp_path / "calc.py").write_text("# patch adds this module\n", encoding="utf-8")
    missing = "ModuleNotFoundError: No module named 'calc'"
    broken = "ImportError: cannot import name 'added' from 'calc'"

    def reports(node, side):
        return (_collection(empty, node, missing) if side == environment_side else
                _collection(present, node, broken))

    done = _search(monkeypatch, tmp_path, reports)
    _check_error(done, missing, broken)


@pytest.mark.parametrize("relative,module_name", [
    ("calc.py", "calc"), ("src/calc.py", "calc"), ("lib/calc.py", "calc"),
    ("src/calc/__init__.py", "calc"), ("src/calc/optional.py", "calc.optional"),
])
def test_repository_spec_on_each_run_tree_stays_stale(monkeypatch, tmp_path, relative, module_name):
    trees = {}
    for side, name in ((True, "base"), (False, "patch")):
        tree = tmp_path / name
        module = tree / relative
        module.parent.mkdir(parents=True)
        module.write_text("raise AssertionError('do not execute while resolving')\n", encoding="utf-8")
        trees[side] = tree
    text = f"ImportError: cannot import name 'added' from '{module_name}'"
    done = _search(monkeypatch, tmp_path,
                   lambda node, side: _collection(trees[side], node, text, roots=("lib",)), roots=("lib",))
    # LEAD NOTE 2026-12-09 (w3b fu2 r1, ruling 2): roots-only XML has no parent-bound capture: check_error, not stale.
    assert done.activities[0]["result"] != "stale", done.activities
    _check_error(done)


@pytest.mark.parametrize("folder", ["site-packages", "stdlib"])
def test_external_spec_origin_beats_colliding_repository_module(monkeypatch, tmp_path, folder):
    tree = tmp_path / "repository"
    tree.mkdir()
    (tree / "calc.py").write_text("# same name, different module\n", encoding="utf-8")
    external = tmp_path / folder / "calc.py"
    external.parent.mkdir()
    external.write_text("# dependency\n", encoding="utf-8")
    text = f"ImportError: cannot import name 'added' from 'calc' ({external.as_posix()})"
    done = _search(monkeypatch, tree, lambda node, side: _collection(tree, node, text))
    _check_error(done, "cannot import name 'added'")


def test_bare_short_importerror_has_no_ownership_authority(monkeypatch, tmp_path):
    (tmp_path / "calc.py").write_text("# name alone is not evidence\n", encoding="utf-8")
    done = _search(monkeypatch, tmp_path,
                   lambda node, side: _report(node, "ImportError: cannot import name added"))
    _check_error(done, "cannot import name added")


def test_unknown_import_origin_cannot_be_replaced_with_a_repository_namesake(monkeypatch, tmp_path):
    (tmp_path / "calc.py").write_text("# a name cannot replace the missing origin\n", encoding="utf-8")
    text = "ImportError: cannot import name 'added' from 'calc' (unknown location)"
    done = _search(monkeypatch, tmp_path, lambda node, side: _collection(tmp_path, node, text))
    _check_error(done, "unknown location")
