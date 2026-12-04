"""Additional controls for class-wide review and prepared single-line mutations.

These tests are self-contained and do not execute repository code or models.
"""
import hashlib
import shutil
import sys
import threading
from types import SimpleNamespace

import pytest

from g6.harness import premortem_store, session_frame
from g6.workforce import receipt_store, repo_tests as rt


SOURCE = "def test_case():\n    assert True\n"
SHA = hashlib.sha256(SOURCE.encode()).hexdigest()
NODE = "test_case.py::test_case"


def raw(**changes):
    return {"verdict": "passed", "said": "", "rootdir": "", "passed": 1, "failed": 0,
            "not_passed": 0, "total": 1, "deselected": 0,
            "test_outcomes": {NODE: {"setup": "passed", "call": "passed", "teardown": "passed"}},
            "collected_ids": [NODE], "omitted_ids": [], "changed": [], "output": "", "seconds": 0.25,
            "python": sys.executable, "interpreter_source": "g6", "command": "pytest",
            "isolation": {"backend": "synthetic-unit-fixture"}, "failed_ids": [], "setup_errors": {},
            "degraded": False, "receipt": "", "completed": True, **changes}


def test_proposal_store_rejects_another_tasks_payload(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    intent = premortem_store.ProposalIntent(goal="one", success_criteria=["criterion"])
    premortem_store.save(tmp_path, "one", intent)
    old, new = (premortem_store._path(tmp_path, task) for task in ("one", "two"))
    shutil.copyfile(old, new)
    shutil.copyfile(old.with_suffix(".sha256"), new.with_suffix(".sha256"))
    assert premortem_store.load(tmp_path, "two") is None
    assert premortem_store.load(tmp_path, "one").success_criteria == ["criterion"]


@pytest.mark.parametrize("annotation", [{}, {"test_case.py": SHA}, {"test_case.py": "not-a-digest"}])
def test_valid_raw_digest_annotation_does_not_change_a_pytest_decision(annotation):
    baseline = rt.read_report(raw())
    annotated = rt.read_report(raw(check_digests=annotation))
    assert baseline.valid and annotated.valid
    assert (annotated.verdict, annotated.outcome, annotated.withheld, annotated.body_result(NODE)) == (
        baseline.verdict, baseline.outcome, baseline.withheld, baseline.body_result(NODE))


@pytest.mark.parametrize("annotation", [{}, {"test_case.py": "c" * 64},
                                        {"test_case.py": None}, None])
def test_a_matching_receipt_cannot_override_a_present_raw_digest(tmp_path, monkeypatch, annotation):
    writes = []
    frame = SimpleNamespace(_entry_lock=threading.Lock(), _check_run_index=0,
                            boundary=SimpleNamespace(write=lambda *a: writes.append(a)))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setattr(session_frame, "current", lambda: frame)
    looked_up = []

    def receipt(*a, **kw):
        looked_up.append(a)
        return {"check_digests": {"test_case.py": SHA}}

    monkeypatch.setattr(receipt_store, "lookup_learning", receipt)
    notify = session_frame.check_observer(tmp_path, [NODE], side="patch", check_sha256=SHA)
    notify(raw(check_digests=annotation, receipt="d" * 64, source_before="e" * 64))
    assert writes == [] and looked_up == []


def test_control_receipt_is_used_only_when_raw_digest_field_is_absent(tmp_path, monkeypatch):
    writes = []
    frame = SimpleNamespace(_entry_lock=threading.Lock(), _check_run_index=0,
                            boundary=SimpleNamespace(write=lambda *a: writes.append(a)))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setattr(session_frame, "current", lambda: frame)
    monkeypatch.setattr(receipt_store, "lookup_learning", lambda *a, **kw: {
        "check_digests": {"test_case.py": SHA}})
    session_frame.check_observer(tmp_path, [NODE], side="patch", check_sha256=SHA)(
        raw(receipt="d" * 64, source_before="e" * 64))
    assert len(writes) == 1 and writes[0][1]["check_sha256"] == SHA
