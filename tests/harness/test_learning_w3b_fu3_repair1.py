# SPDX-License-Identifier: Apache-2.0
"""Structured failure facts, frozen at first raise, decide import ownership.

The integration matrix exercises the real child and both report paths. The small
hook probes also run without pytest's sandbox-limited temporary-directory fixture.
"""
from __future__ import annotations

import ast
import importlib.machinery
import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap
from types import SimpleNamespace
from xml.etree import ElementTree as ET
import zipimport

import pytest

from g6.harness import patch_review, verification_search as vs
from g6.workforce import repo_tests as rt
from tests.harness import test_producer_report_paths as producers
from tests.harness.test_learning_w3b_fu2_repair3 import ABSENT, NODE, _launch, _write


def _counter():
    definition = next(node for node in ast.parse(rt._BOOT).body
                      if isinstance(node, ast.ClassDef) and node.name == "_Counted")
    namespace = dict(sys=sys, os=os, json=json, importlib=importlib, zipimport=zipimport)
    exec(compile(ast.Module(body=[definition], type_ignores=[]), "<production-hook>", "exec"), namespace)
    return namespace["_Counted"]()


def _record(counter, error):
    counter.trace_imports(None, "exception", (type(error), error, None))


def _interact(counter, error):
    counter.pytest_exception_interact(None, SimpleNamespace(excinfo=SimpleNamespace(value=error)),
                                    SimpleNamespace(nodeid=NODE))
    return counter.import_context[NODE]


def test_handled_optional_import_is_not_the_failure():
    counter = _counter()
    try:
        try:
            raise ModuleNotFoundError("accelerator", name=ABSENT)
        except ImportError as optional:
            _record(counter, optional)
            raise ModuleNotFoundError("fallback", name="helpers")
    except ImportError as failure:
        _record(counter, failure)
        context = _interact(counter, failure)
    assert context["failure"]["name"] == "helpers"
    assert "message" not in context["failure"]
    assert counter.missing_modules == {"helpers"}


def test_unnamed_failure_cannot_borrow_a_handled_optional_import():
    counter = _counter()
    try:
        try:
            raise ModuleNotFoundError("optional", name=ABSENT)
        except ImportError as optional:
            _record(counter, optional)
            raise ImportError("unclassifiable fallback") from None
    except ImportError as failure:
        _record(counter, failure)
        context = _interact(counter, failure)
    assert context["failure"].get("name") is None
    facts = {}
    rt._blame(ET.Element("failure"), Path.cwd(), (Path.cwd(),), collection=False,
              context=context, facts=facts)
    assert facts.get("reason") == "check_error"


@pytest.mark.parametrize("text", ["ImportError: plugin entry point could not be loaded",
                                 "ImportError: cannot import name 'VALUE' from 'helpers'",
                                 "import capture custody: unavailable"])
def test_printed_import_or_custody_text_is_not_a_fact(text):
    counter = _counter()
    print(text)
    context = _interact(counter, AssertionError(text))
    assert context["failure"]["kind"] == "AssertionError"
    assert not context.get("failures")
    assert not counter.missing_modules
    facts = {}
    assert rt._blame(ET.Element("failure", message=text), Path.cwd(), (Path.cwd(),),
                     collection=False, context=context, facts=facts) == "inside"
    assert facts == {"importing": False}


def test_first_capture_survives_attribute_mutation_and_cleanup():
    counter = _counter()
    failure = ModuleNotFoundError("first", name=ABSENT)
    _record(counter, failure)
    failure.name = "helpers"
    _record(counter, failure)
    wrapper = RuntimeError("cleanup")
    wrapper.__cause__ = failure
    first = _interact(counter, wrapper)
    assert first["failure"]["name"] == ABSENT
    assert first["raised_kind"] == "RuntimeError"
    cleanup = ModuleNotFoundError("later", name="helpers")
    _record(counter, cleanup)
    assert _interact(counter, cleanup)["failure"]["name"] == ABSENT


def test_explicit_named_wrapper_keeps_first_import_root():
    counter = _counter()
    original = ModuleNotFoundError("first", name=ABSENT)
    _record(counter, original)
    wrapper = ImportError("wrapper", name="helpers", path=str(Path.cwd() / "helpers.py"))
    wrapper.__cause__ = original
    _record(counter, wrapper)
    assert _interact(counter, wrapper)["failure"]["name"] == ABSENT


@pytest.mark.parametrize("collection", [False, True])
def test_text_without_structured_custody_fails_closed(collection):
    facts = {}
    rt._blame(ET.Element("error", message="ImportError: cannot import name 'VALUE' from 'helpers'"),
              Path.cwd(), (Path.cwd(),), collection=collection, facts=facts)
    assert facts.get("reason") == "check_error"


@pytest.mark.parametrize("collection", [False, True])
@pytest.mark.parametrize("removed", [False, True])
def test_parent_diff_is_required_when_available(collection, removed):
    missing = {"result": "failed", "verdict": "collection_error" if collection else "failed",
               "collection": collection, "detail": "structured missing helpers", "reason": "environment",
               "unresolved_imports": ["helpers"], "import_path": ["."], "python_sources": [],
               "absent_changed_paths": ["helpers.py"] if removed else []}
    other = {"result": "passed", "verdict": "passed", "detail": "passed",
             "loaded_inside": {"helpers": "helpers.py"}}
    result = vs.classify("preserve", missing, other)
    assert result["result"] == (vs.COUNTEREXAMPLE if removed else vs.CHECK_ERROR)
    if not removed:
        assert result.get("reason") == "check_error"


def test_group_roots_of_mixed_ownership_fail_closed():
    missing = {"result": "failed", "verdict": "failed", "detail": "group", "reason": "environment",
               "unresolved_imports": ["helpers", ABSENT], "import_path": ["."]}
    other = {"result": "failed", "verdict": "collection_error", "detail": "environment",
             "reason": "environment", "loaded_inside": {"helpers": "helpers.py"}}
    result = vs.classify("preserve", missing, other)
    assert (result["result"], result.get("reason")) == (vs.CHECK_ERROR, "check_error")


def test_group_walk_keeps_each_named_root():
    counter = _counter()
    errors = [ModuleNotFoundError("owned", name="helpers"), ModuleNotFoundError("external", name=ABSENT)]
    for error in errors:
        _record(counter, error)
    context = _interact(counter, ExceptionGroup("group", [ValueError("ordinary"), *errors]))
    assert {root["failure"]["name"] for root in context["failures"]} == {"helpers", ABSENT}
    assert context["raised_kind"] == "ExceptionGroup"


def test_structured_owned_collection_stays_stale(tmp_path, monkeypatch):
    from g6.harness import outcome_history

    tree = tmp_path / "tree"
    _write(tree / "helpers.py", "VALUE = 1\n")
    source = "from helpers import missing\n\ndef test_added():\n    pass\n"
    _write(tree / "test_added.py", source)
    reports = {}
    for side in (True, False):
        _, _, reports[side] = _launch(tree, tmp_path / str(side))
    monkeypatch.setattr(vs, "_run_check", lambda *a, at_base, **kw: reports[at_base])
    monkeypatch.setattr(vs, "_loaded_elsewhere", lambda *a: "")
    monkeypatch.setattr(outcome_history, "learning_reason", lambda **kw: "")
    one = vs.ProposedCheck(id="structured", requirement_id="R", intent="preserve", file="test_added.py",
                           source=source, test="test_added")
    origin = vs.Origin(label="retained", retained_check=one, retained_digest=vs.digest(one.model_dump()))
    change = rt.Change(tree, "HEAD", "b" * 40, "c" * 40, (), {}, {}, (), ())
    done = vs.search(change, [one], {one.id: "test_added.py"}, deadline=vs._clock() + 60,
                     artifact="d" * 64, origins={one.id: origin})
    assert done.activities[0]["result"] == "stale", done
    assert not done.outcomes and not done.defects


@pytest.fixture
def process(tmp_path, monkeypatch):
    return producers.process.__wrapped__(tmp_path, monkeypatch)


CASES = {
    "deleted": ({"helpers.py": "VALUE = 1\n"}, {}, "import helpers as impl\n", vs.COUNTEREXAMPLE, None),
    "renamed": ({"helpers.py": "VALUE = 1\n"}, {"renamed.py": "VALUE = 1\n"},
                "import helpers as impl\n", vs.COUNTEREXAMPLE, None),
    "package": ({"pkg/__init__.py": "VALUE = 1\n", "pkg/keep.py": "X = 1\n"},
                {"pkg/keep.py": "X = 1\n"}, "from pkg import VALUE\nimport pkg as impl\n",
                vs.COUNTEREXAMPLE, None),
    "namespace": ({"pkg/mod.py": "VALUE = 1\n", "pkg/keep.py": "X = 1\n"},
                  {"pkg/keep.py": "X = 1\n"}, "import pkg.mod as impl\n", vs.COUNTEREXAMPLE, None),
    "environment": ({}, {}, f"import {ABSENT} as impl\n", vs.CHECK_ERROR, "environment"),
    "installed": ({}, {}, "from pytest import g6_fu3_missing_name as impl\n", vs.CHECK_ERROR, "environment"),
    "untouched": ({"helpers.py": "VALUE = 1\n"}, {"helpers.py": "VALUE = 1\n"},
                  "from helpers import missing as impl\n", vs.FAILS_ON_BASE_TOO, None),
    "unclassifiable": ({}, {}, "raise ImportError('unnamed')\n", vs.CHECK_ERROR, "check_error"),
    "nonimport": ({}, {}, "raise ValueError('ordinary failure')\n", vs.FAILS_ON_BASE_TOO, None),
    "fallback": ({"helpers.py": "VALUE = 1\n"}, {},
                 f"try:\n    import {ABSENT} as impl\nexcept ImportError:\n    import helpers as impl\n",
                 vs.COUNTEREXAMPLE, None),
    "group_deleted": ({"helpers.py": "VALUE = 1\n"}, {},
                      "try:\n    import helpers as impl\nexcept ImportError as error:\n"
                      "    raise ExceptionGroup('group', [ValueError('ordinary'), error])\n",
                      vs.COUNTEREXAMPLE, None),
}
for _label, _text in (
    ("quoted_import", "ImportError: plugin entry point could not be loaded"),
    ("quoted_name", "ImportError: cannot import name 'VALUE' from 'helpers'"),
    ("quoted_custody", "import capture custody: unavailable"),
):
    CASES[_label] = ({"helpers.py": "VALUE = 1\n"}, {"helpers.py": "VALUE = 2\n"},
                     f"import helpers as impl\nprint({_text!r})\nassert impl.VALUE == 1, {_text!r}\n",
                     vs.COUNTEREXAMPLE, None)


@pytest.mark.parametrize("phase", ["collection", "body"])
@pytest.mark.parametrize("kind", CASES)
def test_parent_classification_and_report_parity(process, monkeypatch, tmp_path, kind, phase):
    repo, scratch = process
    base, patch, statement, want, reason = CASES[kind]

    def launch(cmd, **kwargs):
        with kwargs["log"].open("wb") as output:
            child = subprocess.Popen(cmd, cwd=kwargs["cwd"], env=kwargs["env"],
                                     stdout=output, stderr=subprocess.STDOUT)
            kwargs["launched"]["pid"] = child.pid
            try:
                return child.wait(timeout=60)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                raise

    monkeypatch.setattr(rt, "_bounded", launch)
    readings = {"direct": {}, "producer": {}}
    source = (statement + "\ndef test_added():\n    assert impl.VALUE == 1\n" if phase == "collection" else
              "def test_added():\n" + textwrap.indent(statement + "assert impl.VALUE == 1\n", "    "))
    for side, files in (("base", base), ("patch", patch)):
        for name in base.keys() | patch.keys():
            (repo / name).unlink(missing_ok=True)
        for name, text in files.items():
            _write(repo / name, text)
        _write(repo / "test_added.py", source)
        direct, _, raw = _launch(repo, tmp_path / ("direct-" + side))
        assert rt.read_report(raw).valid, raw
        produced = rt._run(repo, [NODE], roots=(), timeout_s=60, network=False, copied=True,
                           python=sys.executable, scratch_dir=scratch)
        assert rt.read_report(produced).valid, produced
        found = vs.reading(patch_review._confined(produced), NODE)
        assert (found["result"], found.get("reason")) == (direct["result"], direct.get("reason"))
        readings["direct"][side], readings["producer"][side] = direct, found
        if kind in ("untouched", "nonimport"):
            assert vs._repository_noncollection(found) == (phase == "collection")
        if phase == "collection" and (side == "patch" or kind in ("untouched", "nonimport")):
            assert produced["test_outcomes"] == {}, produced
            assert produced["failure_messages"] and produced["loaded_complete"] is True, produced
    for pair in readings.values():
        # The OS-boundary fixture also doubles Git. Supply its exact base-tree
        # listing at that read boundary; the production delta still checks the
        # real patch filesystem and the diff's source names (not Change.before).
        change = rt.Change(repo, "HEAD", "b" * 40, "c" * 40, tuple(base.keys() | patch.keys()), {}, {}, (), ())
        with monkeypatch.context() as git_read:
            git_read.setattr(rt, "_git", lambda *a, **kw: b"\0".join(name.encode() for name in base))
            removed, added = vs._import_path_delta(change)
        pair["patch"]["absent_changed_paths"] = removed
        pair["base"]["absent_changed_paths"] = added
        result = vs.classify("preserve", pair["patch"], pair["base"])
        assert (result["result"], result.get("reason")) == (want, reason), result
        if want == vs.COUNTEREXAMPLE:
            assert vs.classify("preserve", pair["base"], pair["patch"])["result"] == vs.NOT_REFUTED
