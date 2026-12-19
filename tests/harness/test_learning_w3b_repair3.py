# SPDX-License-Identifier: Apache-2.0
"""Repair 3 lead rulings: replay errors, nonobject custody and absent legacy modules."""
from __future__ import annotations

import hashlib
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import outcome_history as h
from g6.harness import review_memory as rm
from g6.harness import verification_search as vs
from g6.workforce import receipt_store
from tests.harness.efu2_cases import FAILED, PASSED, report


SOURCE = "from calc import added\n\ndef test_added():\n    assert added() == 1\n"
REPOSITORY = "a" * 64


def _row():
    return {"schema": h.SCHEMA, "repository_id": REPOSITORY, "classification": "defect_detected",
            "finding": "R", "method": "review", "modules": ["calc.py"],
            "node": "test_added.py::test_added", "check": {"file": "test_added.py", "source": SOURCE,
                "test": "test_added", "sha256": hashlib.sha256(SOURCE.encode()).hexdigest()}}


def _receipt_row(monkeypatch, root, value):
    """Authenticate the row with the real reader, including custody shapes its receipts permit."""
    monkeypatch.setenv("G6_HOME", str(root / "home"))
    monkeypatch.setattr(h, "learning_reason", lambda **kw: "")
    monkeypatch.setattr(h, "repository_id", lambda root: REPOSITORY)
    artifact = "d" * 64
    body = {"schema": receipt_store.SCHEMA, "repository_id": REPOSITORY,
            "source_before": artifact, "source_after": artifact,
            "check_digests": {"test_added.py": value["check"]["sha256"]},
            "tests": {"requested": [value["node"]], "collected": [value["node"]]},
            "readings": {value["node"]: {"result": "failed", "collection": False}},
            "test_outcomes": {value["node"]: {"setup": "passed", "call": "failed", "teardown": "passed"}},
            "result": {"verdict": "failed", "completed": False, "degraded": False,
                       "failed_ids": [value["node"]]}}
    value.update(receipt=receipt_store._record(body), artifact_digest=artifact, source_after=artifact)
    h._record(root, value)
    assert h.read(root).rows == (value,)


@pytest.mark.parametrize("failure", ["environment", "untrusted", "untrusted_repository", "repository"])
def test_only_real_noncollection_on_both_trees_is_stale(monkeypatch, tmp_path, failure):
    """Ruling 1: collection flags cannot hide an environment failure or a guarded error."""
    value = _row()
    monkeypatch.setattr(h, "learning_reason", lambda: "")
    monkeypatch.setattr(h, "read", lambda root: h.History(rows=(value,)))
    change = SimpleNamespace(repo=tmp_path, files=["calc.py"], base_commit="b" * 40)
    checks, origins, skipped = h.retained_checks(change, "R")
    assert len(checks) == 1 and not skipped
    placed = vs.placements(tmp_path, checks)
    node = vs._node(checks[0], placed[checks[0].id])
    why = ("ModuleNotFoundError: No module named 'external_dependency'" if failure == "environment" else
           "ImportError: cannot import name added from calc")

    def run(*args, **kwargs):
        return {**report(FAILED), "verdict": "collection_error" if failure in {"environment", "untrusted"}
                else "failed", "test_outcomes": {}, "collected_ids": [], "failed_ids": [], "completed": False,
                "failure_messages": {node.partition("::")[0]: why}}

    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "_loaded_elsewhere", lambda change, ran:
                        "calc loaded outside the tested tree" if failure.startswith("untrusted") else "")
    done = vs.search(change, checks, placed, deadline=vs._clock() + 60, artifact="d" * 64, origins=origins)
    [activity] = done.activities
    assert [run["on"] for run in activity["runs"]] == ["base commit", "patch"]
    if failure == "repository":
        assert activity["result"] == "stale"
        assert done.outcomes == [] and done.defects == []
    else:
        assert activity["result"] == "check_error", activity
        assert len(done.outcomes) == 1 and done.defects == []
        detail = activity.get("detail", "")
        assert ("external_dependency" if failure == "environment" else "outside the tree") in detail


@pytest.mark.parametrize("custody", ["legacy", ["legacy"], 1, None, False, [], ""])
def test_receipt_admitted_nonobject_custody_is_skipped_with_reason(monkeypatch, tmp_path, custody):
    """Ruling 2: malformed custody never grants replay or parent authority and never crashes."""
    value = {**_row(), "custody": custody}
    _receipt_row(monkeypatch, tmp_path, value)
    change = SimpleNamespace(repo=tmp_path, files=["calc.py"], base_commit="b" * 40)
    loaded = h.read(tmp_path)
    assert list(h._lineage(value, {digest(value): value})) == [value]
    assert len(rm.rank(loaded, change)) == 1
    checks, origins, skipped, candidates = h._retrieve(change, "R")
    assert checks == [] and origins == {}, (checks, skipped)
    assert skipped[0]["result"] == "skipped" and "custody" in skipped[0]["reason"]
    assert candidates[0]["admitted"] is False and candidates[0]["reason"] == "invalid"
    # An optional ranking failure must not bypass the same custody rejection.
    monkeypatch.setattr(rm, "rank", lambda *args: 1 / 0)
    checks, origins, skipped = h.retained_checks(change, "R")
    assert checks == [] and origins == {} and "custody" in skipped[0]["reason"]


def test_missing_legacy_exercised_module_is_named_in_activity_reason(monkeypatch, tmp_path):
    """Ruling 3: a legacy row's gone module is named even without symbol custody."""
    value = _row()
    _receipt_row(monkeypatch, tmp_path, value)
    change = SimpleNamespace(repo=tmp_path, files=["unrelated.py"], base_commit="b" * 40)
    checks, origins, skipped = h.retained_checks(change, "R")
    assert len(checks) == 1 and not skipped
    placed = vs.placements(tmp_path, checks)
    node = vs._node(checks[0], placed[checks[0].id])

    def run(*args, at_base, **kwargs):
        phases = PASSED if at_base else FAILED
        return report(phases, completed=at_base, test_outcomes={node: phases}, collected_ids=[node],
                      failed_ids=[] if at_base else [node],
                      failure_messages={} if at_base else {node: "AssertionError: guarded implementation absent"})

    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "_loaded_elsewhere", lambda change, ran: "")
    done = vs.search(change, checks, placed, deadline=vs._clock() + 60, artifact="d" * 64, origins=origins)
    [activity] = done.activities
    assert activity["result"] == "counterexample", activity
    assert "calc.py" in activity.get("reason", ""), activity
    assert len(done.outcomes) == 1 and len(done.defects) == 1
