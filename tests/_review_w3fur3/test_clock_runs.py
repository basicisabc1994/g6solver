"""Candidate: a loop-clock ceiling reaches the monotonic confined runner unchanged.

The real run_set -> _run_check handoff is exercised on both sides. No child runs.
"""
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace

import pytest
from g6.harness import completion_loop as loop, verification_search as vs


def exercise(tmp_path, monkeypatch, offset):
    now, copies, executions = [100.0], [], []
    monkeypatch.setattr(loop, "_clock", lambda: now[0])
    monkeypatch.setattr(vs.time, "monotonic", lambda: offset + now[0])
    one = SimpleNamespace(id="rule", source="def test_rule():\n    assert True\n")
    path = "tests/test_rule.py"
    monkeypatch.setattr(loop, "_checks", lambda *a: ([one], {"rule": path}, []))
    monkeypatch.setattr(loop, "_read", lambda change, runs: runs)

    @contextmanager
    def copy(*args, **kwargs):
        copies.append(kwargs["deadline"])
        yield tmp_path

    monkeypatch.setattr(vs.repo_tests, "repository_copy", copy)
    monkeypatch.setattr(vs.repo_tests, "_base_revision", lambda *a, **k: nullcontext())
    monkeypatch.setattr(vs.repo_tests, "interpreter", lambda *a: "offline")

    def execute(*args, **kwargs):
        executions.append(kwargs["deadline"])
        return {"verdict": "not_run", "said": "offline fixture reached runner"}

    monkeypatch.setattr(vs.repo_tests, "_run", execute)
    monkeypatch.setattr(vs.repo_tests, "run_at_base", lambda *a, **k: pytest.fail("relative-only base shortcut"))
    change = SimpleNamespace(repo=tmp_path, base_commit="base")
    for side in (True, False):
        loop.run_set(change, tmp_path, at_base=side, deadline=130.0)
    return copies, executions


def test_run_set_converts_ceiling_for_each_confined_side(tmp_path, monkeypatch):
    copies, executions = exercise(tmp_path, monkeypatch, 10_000.0)
    assert copies == executions == [10_130.0, 10_130.0], (copies, executions)


def test_control_run_set_with_common_clock_origin(tmp_path, monkeypatch):
    copies, executions = exercise(tmp_path, monkeypatch, 0.0)
    assert copies == executions == [130.0, 130.0]
