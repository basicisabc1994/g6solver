"""Regression witnesses for Review 1; these intentionally fail on the reviewed tip."""
import ast
import builtins
import json
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core import component_process
from g6.harness import model_free_probes as mf, patch_review
from g6.harness import verification_search as vs, verification_templates as vt
from g6.workforce import repo_tests
from tests.harness.test_patch_review import Recorded, repo, result  # noqa: F401

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


@pytest.mark.parametrize("setting", [pytest.param(None, marks=pytest.mark.xfail(strict=True, reason="LEAD NOTE (2026-12-05): f86bd287 turned bounded model-free probes on by default; only an explicit 'off' (or review off, or templates disabled) holds them, so an unset or invalid setting now probes")), "off", pytest.param("invalid", marks=pytest.mark.xfail(strict=True, reason="LEAD NOTE (2026-12-05): f86bd287 turned bounded model-free probes on by default; only an explicit 'off' (or review off, or templates disabled) holds them, so an unset or invalid setting now probes"))])
def test_off_review_does_not_enter_probe_stage(repo, monkeypatch, setting):
    if setting is None:
        monkeypatch.delenv("G6_W1_MODEL_FREE_PROBES", raising=False)
    else:
        monkeypatch.setenv("G6_W1_MODEL_FREE_PROBES", setting)
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    Recorded(monkeypatch, default=result(["test_calc.py::test_add", "test_calc.py::test_negative"]))
    calls = []
    original = mf.stage

    def capture(*args, **kwargs):
        calls.append(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(mf, "stage", capture)
    got = patch_review.review_patch(repo, task="sum", requirements=[])
    assert got["ok"]
    assert "probe_notes" not in got["assessment"]["completion"]  # passing surface control
    assert calls == [], "off review still entered the probe stage and constructed its arguments"


@pytest.mark.xfail(strict=True, reason="LEAD NOTE (2026-12-05): f86bd287 turned bounded model-free probes on by default; only an explicit 'off' (or review off, or templates disabled) holds them, so an unset or invalid setting now probes")
def test_off_stage_itself_short_circuits(monkeypatch):
    monkeypatch.delenv("G6_W1_MODEL_FREE_PROBES", raising=False)
    monkeypatch.setattr(mf, "candidates", lambda *a: pytest.fail("off candidates read"))
    assert mf.stage(Path.cwd(), object(), config={}, deadline=0, artifact="", before={}) is None


def test_off_completion_does_not_import_probe_module(monkeypatch):
    monkeypatch.delenv("G6_W1_MODEL_FREE_PROBES", raising=False)
    imports = []
    original = builtins.__import__

    def capture(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "g6.harness" and "model_free_probes" in fromlist:
            imports.append(name)
        return original(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", capture)
    got = vs.completion([], [], [], [], [], None, artifact="e" * 64, base_commit="a" * 40)
    assert "probe_notes" not in got
    assert imports == [], "ordinary completion imports the off-stage module"


def test_cold_off_completion_does_not_read_probe_source(monkeypatch):
    monkeypatch.delenv("G6_W1_MODEL_FREE_PROBES", raising=False)
    program = '''
import json, sys
from g6.harness import verification_search as vs
opened = []
def audit(event, args):
    if event == "open" and isinstance(args[0], str) and "model_free_probes" in args[0]:
        opened.append(args[0])
sys.addaudithook(audit)
before = "g6.harness.model_free_probes" in sys.modules
got = vs.completion([], [], [], [], [], None, artifact="e"*64, base_commit="a"*40)
print(json.dumps({"loaded_before": before, "opened": opened, "has_notes": "probe_notes" in got}))
'''
    child = subprocess.run([sys.executable, "-X", "utf8", "-c", program],
                           check=True, capture_output=True, text=True)
    got = json.loads(child.stdout)
    assert got["loaded_before"] is False and got["has_notes"] is False
    assert got["opened"] == [], got["opened"]


@pytest.mark.parametrize("bounded_control", [False, True], ids=["unbounded", "outer-window-control"])
def test_prepare_git_obeys_local_allowance(tmp_path, monkeypatch, bounded_control):
    change = SimpleNamespace(repo=tmp_path, base_commit="a" * 40, files=("m.py",))
    one = vt.TemplateInstance(id="g6-mf-test", template="example.v1", requirement_id="g6-model-free",
                             intent="preserve", provenance="g6_derived",
                             bindings={"function": "m.f", "cases": [{"args": [2], "returns": 4}]})
    windows = []

    def git(*args, **kwargs):
        windows.append(component_process.checkpoint())
        return b""  # normal empty listing; no repository code or subprocess is executed

    monkeypatch.setattr(repo_tests, "_git", git)
    start = time.monotonic()
    args = dict(config={}, deadline=start + 300, artifact="e" * 64, before={}, started=start)
    if bounded_control:
        with component_process.window(60):
            mf.run(tmp_path, change, mf.Derived(instances=[one]), **args)
    else:
        mf.run(tmp_path, change, mf.Derived(instances=[one]), **args)
    assert len(windows) == 2
    assert all(left is not None and 0 < left <= 60 for left in windows), windows


def _base_search():
    root = Path(__file__).resolve().parents[2]
    source = subprocess.check_output(["git", "-C", str(root), "show",
                                      "070c9285:src/g6/harness/verification_search.py"], encoding="utf-8")
    tree = ast.parse(source)
    tree.body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "search"]
    namespace = dict(vars(vs))
    exec(compile(tree, "070c9285:verification_search.py", "exec"), namespace)
    return namespace["search"]


def test_off_reading_error_matches_base(monkeypatch, tmp_path):
    monkeypatch.delenv("G6_W1_MODEL_FREE_PROBES", raising=False)
    change = SimpleNamespace(base_commit="a" * 40)
    check = vs.ProposedCheck(id="p", requirement_id="R", intent="preserve", file="test_p.py",
                             source="def test_p():\n    assert True\n")
    monkeypatch.setattr(vs, "_run_check", lambda *a, **k: {})

    def broken(*a):
        raise RuntimeError("recorded reader failure")

    monkeypatch.setattr(vs, "reading", broken)
    original = _base_search()

    def through_stage(search):
        stopped = []
        got = patch_review._stage(stopped, "verification search", search, change, [check],
                                 {"p": "test_p.py"}, deadline=time.monotonic() + 100, artifact="e" * 64)
        return {"stopped": stopped, "activities": got.activities if got else None}

    expected = through_stage(original)
    actual = through_stage(vs.search)
    assert actual == expected, json.dumps({"base": expected, "tip": actual}, sort_keys=True)
