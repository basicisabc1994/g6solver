"""Malformed research inputs retain the existing validation refusal contract."""
import json

import pytest

from g6.core.adaptation_gate import AdaptationProposal
from g6.core.ledger import ChainLedger
from g6.research.echa import Ledger


def test_unhashable_retained_standard_is_an_audit_finding(tmp_path):
    ledger = ChainLedger()
    ledger.append("standard", "s", {"standard_sha256": []})
    ledger.append("claim", "c", {})
    path = tmp_path / "malformed.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in ledger.entries()), encoding="utf-8")
    assert Ledger.audit(path)


def test_cost_that_overflows_a_float_is_invalid():
    with pytest.raises(ValueError, match="cost_cap must be a finite positive number"):
        AdaptationProposal(
            proposal_id="p", proposer="agent", source_case_ids=("case",), target_component="guards",
            intended_change="flag drops", predicted_benefit="flag drops", falsifiers=("miss",),
            test_plan="controls", candidate_hash="a" * 64, baseline_hash="b" * 64,
            transfer_hypothesis="other schemas", cost_cap=10 ** 400, rollback="remove rule")
