"""Candidate only: an inert session observer must preserve old-test replay.

The real run_before comparison is exercised; only copies and _run are scripted.
No executable repository code is run by this test.
"""
import sys
from contextlib import nullcontext
from types import SimpleNamespace

from g6.harness import session_frame
from g6.workforce import repo_tests as rt


NODE = "test_case.py::test_case"
SOURCE = "def test_case():\n    assert True\n"


def raw(receipt):
    return {"verdict": "passed", "said": "", "rootdir": "", "passed": 1, "failed": 0,
            "not_passed": 0, "total": 1, "deselected": 0,
            "test_outcomes": {NODE: {"setup": "passed", "call": "passed", "teardown": "passed"}},
            "collected_ids": [NODE], "omitted_ids": [], "changed": [], "output": "", "seconds": 0.25,
            "python": sys.executable, "interpreter_source": "g6", "command": "pytest",
            "isolation": {"backend": "synthetic-unit-fixture"}, "failed_ids": [], "setup_errors": {},
            "degraded": False, "receipt": "d" * 64 if receipt else "", "completed": True}


def replay(tmp_path, monkeypatch, *, observer):
    calls = []
    monkeypatch.setattr(rt.time, "monotonic", lambda: 1.0)
    monkeypatch.setattr(rt, "repository_copy", lambda *a, **kw: nullcontext(tmp_path))
    monkeypatch.setattr(rt, "_base_revision", lambda *a, **kw: nullcontext())
    monkeypatch.setattr(rt, "interpreter", lambda *a: sys.executable)

    def run(root, ids, **kwargs):
        calls.append(kwargs.get("receipt", False))
        return raw(kwargs.get("receipt", False))

    monkeypatch.setattr(rt, "_run", run)
    change = SimpleNamespace(repo=tmp_path, before={"test_case.py": SOURCE}, renamed={},
                             base_commit="a" * 40, sources=None)
    result = rt.run_before(change, timeout_s=30, observer=observer)
    assert len(calls) == 2 and rt.read_report(result["test_case.py"]).valid
    return result, calls


def test_no_frame_observer_does_not_enable_receipts(tmp_path, monkeypatch):
    monkeypatch.setattr(session_frame, "current", lambda: None)
    expected, before = replay(tmp_path, monkeypatch, observer=None)
    actual, after = replay(tmp_path, monkeypatch, observer=session_frame.check_observer)
    assert before == [False, False]
    assert actual == expected and after == before, "an inert observer enabled receipts and changed replay output"


def test_control_replay_without_observer_keeps_receipts_off(tmp_path, monkeypatch):
    actual, calls = replay(tmp_path, monkeypatch, observer=None)
    assert calls == [False, False] and actual["test_case.py"]["receipt"] == ""
