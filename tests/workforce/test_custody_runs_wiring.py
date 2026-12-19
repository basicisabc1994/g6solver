# SPDX-License-Identifier: Apache-2.0
"""Evidence custody, recorded by ``repo_tests``'s own run: a run in place keeps its observation in its test receipt,
and a copied run at the base commit keeps a custody-only record. Real pytest and git subprocesses on a temp
repository, started through test_receipt_store's stand-in boundary (``fake_boundary``: the plumbing is under test, not
the boundary; ``tests/e2e/test_custody_review.py`` runs the review where a real boundary confines it). Offline."""
from __future__ import annotations

from g6.core.ledger import digest
from g6.evidence.custody import RunReference, resolve
from g6.workforce import custody_runs, receipt_store
from g6.workforce import repo_tests as rt
from tests.workforce import test_receipt_store as receipts
from tests.workforce.test_receipt_store import FIXED, IDS, _write

# test_receipt_store's fixtures: a G6_HOME of the test's own (autouse), the calc repository, the stand-in boundary
home, repo, fake_boundary = receipts.home, receipts.repo, receipts.fake_boundary
ADD, SUB = IDS


def test_a_run_in_place_keeps_its_custody_in_its_test_receipt(repo, fake_boundary):
    _write(repo, "calc.py", FIXED)
    found = rt.run(repo, list(IDS), receipt=True)
    assert found["receipt"] and found["custody_receipt"] == found["receipt"], found
    body, _ = custody_runs.held(found["custody_receipt"], found["source_before"])
    assert {check: one["result"] for check, one in body["checks"].items()} == {ADD: "pass", SUB: "pass"}
    assert body["environment_sha256"] == digest(custody_runs.run_environment(found))
    assert resolve(RunReference(found["custody_receipt"], found["source_before"])) is not None
    # it is still the run's test receipt, for the gates that read one
    assert receipt_store.check(found["receipt"], artifact_digest=found["source_before"])[0] == receipt_store.MATCHED


def test_a_run_at_the_base_commit_keeps_a_custody_only_record_of_what_failed_there(repo, fake_boundary):
    _write(repo, "calc.py", FIXED)
    found = rt.run_at_base(rt.change(repo), list(IDS))
    assert found["custody_receipt"] and not found.get("receipt"), found
    body, _ = custody_runs.held(found["custody_receipt"], found["source_before"])
    assert body["producer"] == "g6.workforce.repo_tests" and body["isolation"]["backend"] == "fake-boundary"
    assert {check: one["result"] for check, one in body["checks"].items()} == {ADD: "fail", SUB: "pass"}
    # a custody-only record is never a test receipt
    assert receipt_store.check(found["custody_receipt"], artifact_digest=found["source_before"]) == (
        receipt_store.UNKNOWN, None)
