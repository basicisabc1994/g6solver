# Review 4 of draft PR #32 (e377c030): review 3's shared fixture (itself review 2's ``kit``), copied unchanged
# (importlib mode cannot import a sibling), plus one autouse fixture: a temporary G6_HOME and both host programs
# pointed at a path that does not exist, for every test here. No host program is started; no confinement is claimed by
# these stand-ins.
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.workforce import repo_tests

ISSUE = "add returns the sum of integers. For example add(2, 3) is 5."
NO_HOST = r"C:\nonexistent\g6-no-host.exe"


@pytest.fixture(autouse=True)
def _private_home_and_no_host(tmp_path, monkeypatch):
    home = tmp_path / "g6_home"
    home.mkdir()
    monkeypatch.setenv("G6_HOME", str(home))
    monkeypatch.setenv("G6_CLAUDE", NO_HOST)
    monkeypatch.setenv("G6_CODEX", NO_HOST)
    monkeypatch.delenv("G6_ALLOW_UNCONFINED", raising=False)


def probe(ident="symptom", kind="symptom", **more):
    return {"id": ident, "kind": kind, "path": f"tests/test_{ident}.py",
            "quotes": [] if kind == "kept" else ["add returns the sum of integers."],
            "target": "calc:add", "rationale": "Exercise the stated arithmetic rule.", **more}


def write_round(records, sources=None, manifest=None, files=None):
    """One round: each record's file (or ``files``: path -> text, written as given) and probes.json."""
    def write(request):
        for record in records if files is None else []:
            path = request.workspace / record["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text((sources or {}).get(record["id"], "def test_probe():\n    assert True\n"),
                            encoding="utf-8", newline="\n")
        for rel, text in (files or {}).items():
            path = request.workspace / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
        (request.workspace / "probes.json").write_text(json.dumps(records if manifest is None else manifest),
                                                       encoding="utf-8", newline="\n")
    return write


def runner_report(node, result):
    """A passed or failed report of the shape ``repo_tests._run`` writes, for the one test ``node``."""
    passed, failed = ([node], []) if result == "passed" else ([], [node])
    outcomes = {**{n: {"setup": "passed", "call": "passed", "teardown": "passed"} for n in passed},
                **{n: {"setup": "passed", "call": "failed", "teardown": "passed"} for n in failed}}
    return {"verdict": result, "said": "", "passed": len(passed), "failed": len(failed), "not_passed": 0,
            "total": 1, "deselected": 0, "test_outcomes": outcomes, "collected_ids": sorted(outcomes),
            "omitted_ids": [], "changed": [], "output": "",
            "probe_observations": repo_tests.probe_observations(""), "seconds": 0.25, "python": sys.executable,
            "interpreter_source": "g6", "command": "pytest",
            "isolation": {"backend": "synthetic-unit-fixture", "why": ""}, "failed_ids": list(failed),
            "setup_errors": {}, "degraded": False, "receipt": "", "rootdir": "", "loaded_outside": {},
            "loaded_complete": True,
            **({"failure_messages": {n: "AssertionError" for n in failed}} if failed else {})}


def default_run(placed, at_base):
    result = "passed" if placed.endswith("test_kept.py") else ("failed" if at_base else "passed")
    return runner_report(placed + "::test_probe", result)


@pytest.fixture
def kit(tmp_path, monkeypatch):
    from g6.harness import investigator as mod
    from g6.harness import verification_search

    root = tmp_path / "user"
    (root / "tests").mkdir(parents=True)
    (root / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (root / "tests/test_existing.py").write_text("# existing\n", encoding="utf-8")
    change = repo_tests.Change(root, "HEAD", "base", "head", ("calc.py",), {}, {}, ("calc.py",), ())
    state = SimpleNamespace(mod=mod, change=change, root=root, runs=[], copies=[], run=default_run, fixed=None,
                            base_files={"calc.py": "def add(a, b):\n    return a - b\n"}, ISSUE=ISSUE,
                            probe=probe, write_round=write_round, tmp_path=tmp_path, runner_report=runner_report)

    @contextmanager
    def copy(repo, *, deadline, **kw):
        if state.fixed is not None and not state.copies:
            folder = Path(state.fixed)
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / "repo"
            shutil.copytree(repo, target)
            state.copies.append(target)
            try:
                yield target
            finally:
                shutil.rmtree(folder, ignore_errors=True)
            return
        with tempfile.TemporaryDirectory(dir=tmp_path) as folder:
            target = Path(folder) / "repo"
            shutil.copytree(repo, target)
            state.copies.append(target)
            yield target

    @contextmanager
    def revision(change, copy, deadline, **kw):
        for rel, text in state.base_files.items():
            (copy / rel).write_text(text, encoding="utf-8")
        yield

    def run(change, placed, source, node, *, at_base, timeout_s, **kw):
        state.runs.append((placed, at_base, source, timeout_s))
        return state.run(placed, at_base)

    monkeypatch.setattr(repo_tests, "repository_copy", copy)
    monkeypatch.setattr(repo_tests, "_base_revision", revision)
    monkeypatch.setattr(verification_search, "_run_check", run)
    monkeypatch.setattr(repo_tests, "diff_text", lambda change: "-return a-b\n+return a+b")
    monkeypatch.setattr(repo_tests, "diff_read", lambda change: repo_tests.DiffRead(
        "-return a-b\n+return a+b",
        (repo_tests.FileRead("calc.py", "return a+b\n", base="0" * 40, old=b"return a-b\n"),)))

    def investigate(rounds, *, issue=ISSUE, factory=None, **budget):
        session = mod.ScriptedSession(rounds)
        factory = factory or mod.SessionFactory({"codex": lambda: session})
        report = mod.investigate(state.change, issue, session_factory=factory, budget=mod.InvestigationBudget(**budget))
        return report, session

    state.investigate = investigate
    return state
