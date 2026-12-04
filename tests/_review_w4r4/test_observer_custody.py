"""Unexecuted class guards; runner-shaped data, no actual child or model send."""
import hashlib
import sys
import threading
from types import SimpleNamespace

import pytest

from g6.harness import self_view, session_frame
from g6.workforce import receipt_store, repo_tests


SOURCE = "def test_case():\n    assert True\n"
SHA = hashlib.sha256(SOURCE.encode()).hexdigest()
NODE = "test_case.py::test_case"


def raw(*, failed=False):
    return {"verdict": "failed" if failed else "passed", "said": "", "rootdir": "",
        "passed": 0 if failed else 1, "failed": int(failed), "not_passed": 0, "total": 1,
        "deselected": 0, "test_outcomes": {NODE: {"setup": "passed",
            "call": "failed" if failed else "passed", "teardown": "passed"}},
        "collected_ids": [NODE], "omitted_ids": [], "changed": [], "output": "", "seconds": 0.25,
        "python": sys.executable, "interpreter_source": "g6", "command": "pytest",
        "isolation": {"backend": "scripted"}, "failed_ids": [NODE] if failed else [],
        "setup_errors": {}, "degraded": False, "completed": not failed,
        "failure_messages": {NODE: "AssertionError"} if failed else {},
        "source_before": "a" * 64, "receipt": "b" * 64,
        "check_digests": {"test_case.py": SHA}}


def frame():
    events = []

    def write(kind, data):
        events.append(SimpleNamespace(kind=kind, project="a" * 64,
            event_id=hashlib.sha256(str(len(events)).encode()).hexdigest(),
            data={**data, "w_version": 1, "seq": len(events), "session_id": "b" * 64}))

    return SimpleNamespace(_entry_lock=threading.Lock(), _check_run_index=0,
                           boundary=SimpleNamespace(write=write), events=events)


@pytest.mark.parametrize("annotation", [None, {}, {"test_case.py": "c" * 64},
                                        {"test_case.py": None}, {"test_case.py": "bad"}])
def test_present_conflicting_raw_digest_is_never_replaced_by_receipt(tmp_path, monkeypatch, annotation):
    held = frame()
    looked_up = []
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setattr(receipt_store, "lookup_learning", lambda *a, **kw:
        looked_up.append(a) or {"check_digests": {"test_case.py": SHA}})
    report = raw()
    report["check_digests"] = annotation
    with session_frame.use(held):
        session_frame.check_observer(tmp_path, [NODE], side="patch", check_sha256=SHA)(report)
    assert held.events == [] and looked_up == []


def test_control_matching_raw_digest_records_terminal_failure_without_receipt(tmp_path, monkeypatch):
    held = frame()
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    report = raw(failed=True)
    report["receipt"] = ""
    assert repo_tests.read_report(report).valid

    def forbidden(*a, **kw):
        pytest.fail("matching raw evidence must not need a receipt lookup")

    monkeypatch.setattr(receipt_store, "lookup_learning", forbidden)
    with session_frame.use(held):
        session_frame.check_observer(tmp_path, [NODE], side="patch", check_sha256=SHA)(report)
    assert len(held.events) == 1
    assert held.events[0].data["completed"] is True and report["completed"] is False
    assert self_view.self_view(held.events, clock=lambda: 0.0).checks.executed == 1


def test_deferred_notification_cannot_enter_another_frame(tmp_path, monkeypatch):
    first, second = frame(), frame()
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    with session_frame.use(first):
        notify = session_frame.check_observer(tmp_path, [NODE], side="base", check_sha256=SHA)
        with session_frame.use(second):
            notify(raw())
    assert first.events == second.events == []


def test_control_notification_stays_in_captured_frame(tmp_path, monkeypatch):
    first = frame()
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    with session_frame.use(first):
        session_frame.check_observer(tmp_path, [NODE], side="base", kind="retained", check_sha256=SHA)(raw())
    assert len(first.events) == 1
    assert first.events[0].data["side"] == "base" and first.events[0].data["kind"] == "retained"


@pytest.mark.parametrize("annotation", [{}, {"test_case.py": SHA}, {"test_case.py": "bad"}])
def test_digest_annotation_cannot_change_the_run_decision(annotation):
    report = raw(failed=True)
    report.pop("check_digests")
    before = repo_tests.read_report(report)
    after = repo_tests.read_report({**report, "check_digests": annotation})
    assert before.valid and after.valid
    assert (after.verdict, after.outcome, after.withheld, after.body_result(NODE)) == (
        before.verdict, before.outcome, before.withheld, before.body_result(NODE))


def test_control_unannotated_failure_keeps_its_decision():
    report = raw(failed=True)
    report.pop("check_digests")
    reading = repo_tests.read_report(report)
    assert reading.valid and reading.verdict == "failed" and reading.outcome == "failed"
