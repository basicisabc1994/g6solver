# SPDX-License-Identifier: Apache-2.0
"""Request-local readings cannot consume the existing compact reply's budget."""
import copy
import json

import pytest

from g6.harness import discriminate, verification_search as vs
from g6.mcp import review_reply


@pytest.mark.parametrize("pressure", [700, 5_000])
def test_readings_only_use_space_left_by_the_plain_compact_reply(pressure):
    reply = {"assessment": {"report": "report", "outcome": "insufficient_evidence",
                            "reasons": [{"stage": "evidence", "detail": "R" * pressure}],
                            "next_actions": ["A" * pressure], "unknowns": ["U" * pressure]},
             "warning_card": {"code": "G6_E_PATCH_REVIEW", "message": "W" * pressure},
             "evidence": [{"summary": "E" * pressure}], "merge": {"status": "requires_separate_approval"}}
    plain = review_reply.compact(reply, "job", None)
    stated = discriminate.explanations([
        {"id": "a", "said": "A" * 300, "predicts": "unconfirmed_failure"},
        {"id": "b", "said": "B" * 300, "predicts": "not_refuted"}], "change")
    reply["assessment"]["explanations"] = [discriminate.read(
        stated, "not_refuted", check=f"check{i}", requirement="diagnosis", intent="change")
        for i in range(vs.MAX_CHECKS)]
    original = copy.deepcopy(reply)
    shown = review_reply.compact(reply, "job", None)
    assert shown["assessment"].get("explanations"), "Space exists for a shortened reading"
    without = copy.deepcopy(shown)
    del without["assessment"]["explanations"]
    without["full_assessment"]["shortened"] = [
        field for field in without["full_assessment"]["shortened"] if field != "assessment.explanations"]
    assert without == plain
    kept = len(json.dumps(shown["assessment"]["report"], ensure_ascii=False)) + len(json.dumps([]))
    assert len(json.dumps(shown, ensure_ascii=False)) - kept <= review_reply.BUDGET
    assert reply == original


def test_omission_notice_also_fits_without_shortening_evidence(monkeypatch):
    reply = {"assessment": {"report": "r", "reasons": [{"stage": "evidence", "detail": "R" * 200}]},
             "warning_card": {"message": "W" * 200}}
    plain = review_reply.compact(reply, "job", None)
    kept = len(json.dumps("r")) + len(json.dumps([]))
    monkeypatch.setattr(review_reply, "BUDGET", len(json.dumps(plain, ensure_ascii=False)) - kept)
    reply["assessment"]["explanations"] = [{"summary": "S" * 10_000}]
    shown = review_reply.compact(reply, "job", None)
    assert shown["assessment"] == plain["assessment"]
    assert shown["warning_card"] == plain["warning_card"]
    assert "assessment.explanations" in shown["full_assessment"]["shortened"]
    assert len(json.dumps(shown, ensure_ascii=False)) - kept <= review_reply.BUDGET
