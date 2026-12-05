"""Candidate: Stop budget crosses into investigate's monotonic origin unchanged."""
from contextlib import contextmanager
from types import SimpleNamespace

from g6.core import keys
from g6.harness import completion_defaults as defaults, completion_loop as loop, investigator as inv


def exercise(tmp_path, monkeypatch, offset):
    requests = []
    monkeypatch.setattr(keys, "read", lambda: {})
    monkeypatch.setattr(loop, "_clock", lambda: 100.0)
    monkeypatch.setattr(inv.time, "monotonic", lambda: offset + 100.0)
    monkeypatch.setattr(loop.repo_tests, "snapshot", lambda *a: {"calc.py": "same"})
    monkeypatch.setattr(inv, "_prepare", lambda *a: ("add returns the sum", "diff"))
    monkeypatch.setattr(inv, "_context", lambda *a: ({}, [], {}))
    monkeypatch.setattr(inv, "_inventory", lambda *a: {})
    monkeypatch.setattr(inv, "_admit", lambda *a: ([], False))

    @contextmanager
    def workspace(*args):
        yield tmp_path

    monkeypatch.setattr(inv, "_workspace", workspace)
    session = inv.ScriptedSession([lambda request: requests.append((request.seconds, request.deadline))])
    factory = inv.SessionFactory({"codex": lambda: session})
    monkeypatch.setattr(defaults, "investigator_factory", lambda *a: factory)
    token = loop._STOP_INVESTIGATION.set({"loop_ends": 130.0})
    try:
        with defaults.client_scope("anthropic:claude_code", str(tmp_path), "add returns the sum"):
            slot = loop._ensure_investigation(SimpleNamespace(repo=tmp_path), "add returns the sum", caller=object())
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    return requests, slot["report"]


def test_investigator_converts_entry_ceiling_to_monotonic(tmp_path, monkeypatch):
    requests, report = exercise(tmp_path, monkeypatch, 10_000.0)
    assert requests == [(30.0, 10_130.0)] and report.rounds == 1, (requests, report.stop_reason)


def test_control_investigator_with_common_clock_origin(tmp_path, monkeypatch):
    requests, report = exercise(tmp_path, monkeypatch, 0.0)
    assert requests == [(30.0, 130.0)] and report.rounds == 1
