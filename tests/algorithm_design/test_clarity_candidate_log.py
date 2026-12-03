# SPDX-License-Identifier: Apache-2.0
"""CL-3: a qualified candidate still has its hash-chained audit row.

The approval and runner are synthetic; the gate and in-memory chain are real.
"""
from dataclasses import replace
from types import SimpleNamespace

from g6.algorithm_design.autonomous import ApprovalRef, run_agent
from g6.core.ledger import ChainLedger
from tests.algorithm_design.test_autonomous import Producer, Runner, _mission


def test_report_consistent_candidate_is_logged_before_return():
    mission = replace(_mission(approved=False), approval=ApprovalRef("venture", "action"))

    def approver(venture, action, *, binding):
        assert (venture, action, binding) == ("venture", "action", mission.fingerprint)
        return "fixture person"

    ledger = ChainLedger()
    report = run_agent(mission, Producer(["def f(x):\n    return x + 2\n"]),
                       Runner(["failed", "passed"]),
                       queue=SimpleNamespace(run_approver=approver), ledger=ledger)
    assert (report.completion_state, report.reason, report.gate_verdict) == (
        "qualified-draft", "report_consistent_pending_observation", "report_consistent")
    candidates = [entry for entry in ledger.entries() if entry["kind"] == "candidate"]
    assert len(candidates) == 1
    assert candidates[0]["id"] == report.run_id + ":success-0"
    assert candidates[0]["body"] == {"patch_digest": report.patch.fingerprint, "gate": "report_consistent"}
    assert ledger.entries()[-1] == candidates[0]
    assert report.audit_head == ledger.head() == candidates[0]["entry_sha256"]
    assert ledger.verify() == ()
