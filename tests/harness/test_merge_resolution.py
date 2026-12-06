# SPDX-License-Identifier: Apache-2.0
"""The release candidate's investigator details keep the clarity port's attribution."""
import pytest

from g6.coding_agent_gate import gate
from g6.coding_agent_gate.evidence import Evidence
from g6.harness import patch_report


@pytest.mark.parametrize("observed", [False, True])
def test_investigator_reproduction_keeps_receipts_and_attribution(observed):
    assessment = {"outcome": "defect_detected",
        "evidence_status": "observed_by_g6" if observed else "asserted", "completion": {
        "defects_reproduced": {"stated_and_repository_checks": [{
            "provenance": "investigator", "code": "check_failed", "check": "probe.py",
            # PROPOSED LEAD NOTE 2026-12-06: db37c46f shows an investigator finding by its probe's path and omits a
            # record whose probe id or path cannot be shown exactly, so the reproduction names its probe.
            "requirements": ["R1"], "reproduction": {"base": "failed", "patch": "failed",
                "probe": {"id": "probe-1", "path": "probe.py"},
                "receipts": {"base": "base-receipt", "patch": "patch-receipt"}}}]}}}
    report = patch_report.render(assessment)
    assert "Investigator probe failed" in report
    assert "base-receipt" in report and "patch-receipt" in report
    assert ("G6 did not run it" in report) is (not observed)


@pytest.mark.parametrize("observed", [False, True])
def test_lifted_support_keeps_its_basis_and_attribution(observed):
    assessment = {"outcome": "supported_within_scope",
        "evidence_status": "observed_by_g6" if observed else "asserted",
        "requirements": [{"id": "R1", "status": "passed_on_stated_checks",
            "checks": [{"id": "C1"}], "investigation_lift": {"written_with_patch": ["C1"]},
            # PROPOSED LEAD NOTE 2026-12-06: db37c46f omits a lifted record whose probe id or path cannot be shown
            # exactly (an empty id among them), so the record names its probe's id as well as its path.
            "investigation_evidence": [{"probe": {"id": "probe-1", "path": "probe.py"}}]}],
        "completion": {"demonstrated": [{"requirement": "R1", "checks": ["C1"]}]}}
    report = patch_report.render(assessment)
    assert "rests on investigator probe `probe.py`" in report
    assert "stated checks were written with the patch" in report
    assert ("G6 did not run it" in report) is (not observed)
    assert ("Agent-reported support" in report) is (not observed)


def test_asserted_gate_keeps_semantic_mechanisms(monkeypatch):
    mechanisms = [{"mechanism": "fixture"}]
    monkeypatch.setattr(gate, "tier_of", lambda *args: ("medium", ()))
    monkeypatch.setattr(gate.semantic, "mechanisms", lambda: mechanisms)
    decision = gate.verify_answer("calculate", "Changed the calculation", task_contract="return the sum",
        evidence=[Evidence("test", "pytest tests/test_sum.py", exit_code=0)])
    assert decision.verdict == "report_consistent"
    assert decision.to_dict()["mechanisms"] == mechanisms
    assert decision.to_dict()["evidence_status"] == "asserted"
